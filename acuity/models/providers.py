"""Concrete providers: Google AI Studio (Gemini + Gemma), OpenRouter (:free models), Ollama (local Qwen-VL)."""
from __future__ import annotations

import base64
import os
from typing import Any

import requests

from acuity.models.base import RateLimited, VisionModel


def _b64(png: bytes) -> str:
    return base64.b64encode(png).decode()


def _check_429(r: requests.Response, who: str) -> None:
    if r.status_code == 429:
        body = r.text.lower()
        daily = "per day" in body or "perday" in body or "daily" in body
        raise RateLimited(f"{who}: 429 {r.text[:200]}", daily=daily)
    if r.status_code in (500, 502, 503, 504):  # "high demand" overloads are transient: back off like a 429
        raise RateLimited(f"{who}: {r.status_code} {r.text[:200]}")
    if r.status_code >= 400:
        raise RuntimeError(f"{who}: HTTP {r.status_code} {r.text[:300]}")


class GoogleAIStudio(VisionModel):
    provider = "google"
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def available(self) -> bool:
        return bool(os.environ.get("GEMINI_API_KEY"))

    def _call(self, image_png: bytes | None, prompt: str, meta: dict[str, Any] | None) -> str:
        parts: list[dict[str, Any]] = []
        if image_png:
            parts.append({"inline_data": {"mime_type": "image/png", "data": _b64(image_png)}})
        parts.append({"text": prompt})
        r = requests.post(
            self.URL.format(model=self.model_id),
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"], "content-type": "application/json"},
            json={"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0}},
            timeout=300,  # gemma-4 reasons in plain text before answering; >120 s seen on counting
        )
        _check_429(r, self.name)
        data = r.json()
        try:
            return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError):
            return ""  # blocked/empty -> scored as unparseable (wrong)


class OpenRouter(VisionModel):
    provider = "openrouter"
    URL = "https://openrouter.ai/api/v1/chat/completions"

    def available(self) -> bool:
        return bool(os.environ.get("OPENROUTER_API_KEY"))

    def _call(self, image_png: bytes | None, prompt: str, meta: dict[str, Any] | None) -> str:
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        if image_png:
            content.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + _b64(image_png)}})
        r = requests.post(
            self.URL,
            headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"},
            json={"model": self.model_id, "temperature": 0, "messages": [{"role": "user", "content": content}]},
            timeout=180,
        )
        _check_429(r, self.name)
        return r.json()["choices"][0]["message"]["content"] or ""


class Ollama(VisionModel):
    provider = "ollama"

    def available(self) -> bool:
        try:
            return requests.get(self._host() + "/api/tags", timeout=2).ok
        except requests.RequestException:
            return False

    @staticmethod
    def _host() -> str:
        return os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")

    def _call(self, image_png: bytes | None, prompt: str, meta: dict[str, Any] | None) -> str:
        msg: dict[str, Any] = {"role": "user", "content": prompt}
        if image_png:
            msg["images"] = [_b64(image_png)]
        r = requests.post(self._host() + "/api/chat",
                          json={"model": self.model_id, "messages": [msg], "stream": False,
                                "options": {"temperature": 0}}, timeout=600)
        _check_429(r, self.name)
        return r.json()["message"]["content"]


class OpenAICompatible(VisionModel):
    """Any server that speaks the OpenAI chat-completions API with image inputs: OpenAI itself, vLLM, LM Studio,
    llama.cpp server, Together, Fireworks, Ollama's /v1 endpoint and others. Point it with
    ACUITY_OPENAI_BASE_URL (default https://api.openai.com/v1) and OPENAI_API_KEY (optional for local servers)."""
    provider = "openai"
    BASE_ENV, DEFAULT_BASE, KEY_ENV = "ACUITY_OPENAI_BASE_URL", "https://api.openai.com/v1", "OPENAI_API_KEY"

    @classmethod
    def _base(cls) -> str:
        return os.environ.get(cls.BASE_ENV, cls.DEFAULT_BASE).rstrip("/")

    def available(self) -> bool:
        local = any(h in self._base() for h in ("localhost", "127.0.0.1", "0.0.0.0", "host.docker.internal"))
        return local or bool(self.KEY_ENV and os.environ.get(self.KEY_ENV))

    def _call(self, image_png: bytes | None, prompt: str, meta: dict[str, Any] | None) -> str:
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        if image_png:
            content.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + _b64(image_png)}})
        headers = {"content-type": "application/json"}
        if self.KEY_ENV and os.environ.get(self.KEY_ENV):
            headers["Authorization"] = f"Bearer {os.environ[self.KEY_ENV]}"
        r = requests.post(self._base() + "/chat/completions", headers=headers,
                          json={"model": self.model_id, "temperature": 0,
                                "messages": [{"role": "user", "content": content}]}, timeout=300)
        _check_429(r, self.name)
        return r.json()["choices"][0]["message"]["content"] or ""


class LocalServer(OpenAICompatible):
    """A model served on this computer through the OpenAI API: LM Studio (default address), vLLM, llama.cpp
    server, Jan, or Ollama's /v1 endpoint. No key. Address: ACUITY_LOCAL_BASE_URL."""
    provider = "local"
    BASE_ENV, DEFAULT_BASE, KEY_ENV = "ACUITY_LOCAL_BASE_URL", "http://localhost:1234/v1", ""

    def available(self) -> bool:
        try:
            return requests.get(self._base() + "/models", timeout=2).ok
        except requests.RequestException:
            return False
