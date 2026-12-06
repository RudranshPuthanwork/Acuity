"""Your own vision model, in three ways, with the same cache, replay and scoring as every other provider.

  python:<file.py or module>   a Python file that defines  predict(image, question) -> str
  hf:<model id or folder>      local weights loaded with transformers (pip install "acuity[hf]")
  http:<url>                   an endpoint that takes {"image": <base64 PNG>, "question": ...} and returns
                               {"answer": ...} (or plain text)

`image` is a PIL.Image (RGB). `question` is the task's question in plain words; answer with just the value
(a number, or one of the options the question lists). Replies are cached by model id, image hash and question,
plus a version: the file's hash for python:, ACUITY_MODEL_VERSION for hf: and http: (set it when the model
changes, so old cached replies are not reused)."""
from __future__ import annotations

import base64
import hashlib
import importlib
import importlib.util
import io
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

from acuity.models.base import ANSWER_INSTRUCTIONS, VisionModel


def _question(prompt: str) -> str:
    return prompt.removesuffix(ANSWER_INSTRUCTIONS)


def _pil(image_png: bytes | None):
    if image_png is None:
        return None
    from PIL import Image
    return Image.open(io.BytesIO(image_png)).convert("RGB")


def _as_text(out: Any) -> str:
    """predict() may return a str, a number, or a dict with "answer"; the scorer reads all of them."""
    if isinstance(out, str):
        return out
    if isinstance(out, dict) and "answer" in out:
        return json.dumps({"answer": out["answer"]})
    return json.dumps({"answer": out})


class _OwnModel(VisionModel):
    """Your own code: one attempt per call, no backoff. A bug or a stopped server should show at once, not after
    fifteen minutes of retries; the error carries the model's own message."""

    def _call_with_retry(self, image_png: bytes | None, prompt: str, meta: dict[str, Any] | None) -> str:
        try:
            return self._call(image_png, prompt, meta)
        except Exception as e:
            raise RuntimeError(f"{self.name}: {type(e).__name__}: {e}") from e


class PythonAdapter(_OwnModel):
    """python:path/to/my_model.py or python:package.module. The module defines predict(image, question)."""
    provider = "python"

    def __init__(self, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        p = Path(self.model_id)
        version = hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.is_file() else os.environ.get(
            "ACUITY_MODEL_VERSION", "")
        self.settings = {"version": version}
        self._predict: Callable[..., Any] | None = None

    def available(self) -> bool:
        try:
            self._load()
            return True
        except Exception:  # noqa: BLE001
            return False

    def _load(self) -> Callable[..., Any]:
        if self._predict is None:
            p = Path(self.model_id)
            if p.suffix == ".py" or p.is_file():
                if not p.is_file():
                    raise FileNotFoundError(f"{p} does not exist")
                spec = importlib.util.spec_from_file_location(f"acuity_user_model_{p.stem}", p)
                assert spec and spec.loader
                mod = importlib.util.module_from_spec(spec)
                sys.path.insert(0, str(p.parent.resolve()))
                spec.loader.exec_module(mod)
            else:
                mod = importlib.import_module(self.model_id)
            fn = getattr(mod, "predict", None)
            if not callable(fn):
                raise AttributeError(f"{self.model_id} has no predict(image, question) function")
            self._predict = fn
        return self._predict

    def _call(self, image_png: bytes | None, prompt: str, meta: dict[str, Any] | None) -> str:
        return _as_text(self._load()(_pil(image_png), _question(prompt)))


class HFLocal(_OwnModel):
    """hf:<Hugging Face model id or local folder>, run with the transformers image-text-to-text pipeline."""
    provider = "hf"
    _pipes: ClassVar[dict[str, Any]] = {}

    def __init__(self, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        self.settings = {"temperature": 0, "version": os.environ.get("ACUITY_MODEL_VERSION", "")}

    def available(self) -> bool:
        return importlib.util.find_spec("transformers") is not None

    def _pipe(self) -> Any:
        if self.model_id not in self._pipes:
            from transformers import pipeline  # optional extra: pip install "acuity[hf]"
            self._pipes[self.model_id] = pipeline("image-text-to-text", model=self.model_id,
                                                  device_map=os.environ.get("ACUITY_HF_DEVICE", "auto"))
        return self._pipes[self.model_id]

    def _call(self, image_png: bytes | None, prompt: str, meta: dict[str, Any] | None) -> str:
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        if image_png:
            content.insert(0, {"type": "image", "image": _pil(image_png)})
        out = self._pipe()(text=[{"role": "user", "content": content}], max_new_tokens=48, do_sample=False,
                           return_full_text=False)
        first = out[0] if isinstance(out, list) else out
        text = first.get("generated_text", "") if isinstance(first, dict) else str(first)
        if isinstance(text, list):  # some versions return the chat with the reply last
            text = text[-1].get("content", "") if text else ""
        return str(text)


class HTTPEndpoint(_OwnModel):
    """http:<url>. POST {"image": base64 PNG or null, "question": str, "prompt": str} -> {"answer": ...} or text.
    Optional header: ACUITY_HTTP_TOKEN is sent as 'Authorization: Bearer <token>'."""
    provider = "http"

    def __init__(self, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        self.settings = {"version": os.environ.get("ACUITY_MODEL_VERSION", "")}

    def available(self) -> bool:
        return self.model_id.startswith(("http://", "https://"))

    def _call(self, image_png: bytes | None, prompt: str, meta: dict[str, Any] | None) -> str:
        import requests
        headers = {"content-type": "application/json"}
        if os.environ.get("ACUITY_HTTP_TOKEN"):
            headers["Authorization"] = f"Bearer {os.environ['ACUITY_HTTP_TOKEN']}"
        body = {"image": base64.b64encode(image_png).decode() if image_png else None,
                "question": _question(prompt), "prompt": prompt}
        r = requests.post(self.model_id, json=body, headers=headers, timeout=600)
        r.raise_for_status()
        try:
            return _as_text(r.json())
        except ValueError:
            return r.text
