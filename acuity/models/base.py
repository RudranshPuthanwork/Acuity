"""Model adapter layer: one interface for every provider, a disk cache keyed by content hash, a replay mode,
and a per-provider rate limiter. A cached call is never sent twice, so crashes and reruns cost nothing and
judges can recompute every score offline with ACUITY_REPLAY=1."""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

ANSWER_INSTRUCTIONS = (
    "\n\nRespond with ONLY a JSON object on one line, exactly in this form: {\"answer\": <value>}. "
    "Use a bare number for numeric answers. No explanation."
)


MAX_ATTEMPTS = 12


class ProviderUnavailable(RuntimeError):
    """A provider kept failing (rate limit / overload / timeouts) after all retries."""


class CacheMiss(RuntimeError):
    pass


class QuotaExhausted(RuntimeError):
    """Daily free-tier quota hit: stop the run; rerun tomorrow and the cache skips finished calls."""


class ResponseCache:
    def __init__(self, path: str | Path = "cache/responses.jsonl") -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._data: dict[str, dict[str, Any]] = {}
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self._data[rec["key"]] = rec

    @staticmethod
    def key(model_id: str, provider: str, prompt: str, image_sha: str, settings: dict[str, Any]) -> str:
        blob = json.dumps({"m": model_id, "p": provider, "q": prompt, "i": image_sha, "s": settings}, sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()

    def get(self, key: str) -> str | None:
        rec = self._data.get(key)
        return rec["response"] if rec else None

    def put(self, key: str, rec: dict[str, Any]) -> None:
        rec = {"key": key, **rec}
        with self._lock:
            self._data[key] = rec
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as f:
                f.write(json.dumps(rec, sort_keys=True) + "\n")

    def __len__(self) -> int:
        return len(self._data)


class RateLimiter:
    def __init__(self, rpm: float) -> None:
        self.interval = 60.0 / rpm if rpm > 0 else 0.0
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            if now < self._next:
                time.sleep(self._next - now)
            self._next = max(now, self._next) + self.interval


class VisionModel:
    """Subclasses implement _call(image_png | None, prompt) -> raw text."""

    provider = "base"
    settings: dict[str, Any] = {"temperature": 0}

    def __init__(self, name: str, model_id: str, rpm: float = 10, cache: ResponseCache | None = None) -> None:
        self.name = name
        self.model_id = model_id
        self.limiter = RateLimiter(rpm)
        self.cache = cache
        self.calls_sent = 0
        self.cache_hits = 0

    def available(self) -> bool:
        return True

    def ask(self, image_png: bytes | None, question: str, meta: dict[str, Any] | None = None) -> str:
        prompt = question + ANSWER_INSTRUCTIONS
        image_sha = hashlib.sha256(image_png).hexdigest() if image_png else "none"
        key = ResponseCache.key(self.model_id, self.provider, prompt, image_sha, self.settings)
        if self.cache is not None:
            hit = self.cache.get(key)
            if hit is not None:
                self.cache_hits += 1
                return hit
        if os.environ.get("ACUITY_REPLAY") == "1" and self.provider != "mock":
            raise CacheMiss(f"{self.name}: no cached response for {key[:12]} (replay mode)")
        text = self._call_with_retry(image_png, prompt, meta)
        self.calls_sent += 1
        if self.cache is not None and self.provider != "mock":
            self.cache.put(key, {"model": self.name, "model_id": self.model_id, "provider": self.provider,
                                 "image_sha": image_sha, "prompt_sha": hashlib.sha256(prompt.encode()).hexdigest(),
                                 "response": text, "ts": int(time.time())})
        return text

    def _call_with_retry(self, image_png: bytes | None, prompt: str, meta: dict[str, Any] | None) -> str:
        """Back off on 429/5xx/timeouts for up to ~15 minutes, then give up on this model (the runner skips it;
        a rerun resumes from the cache)."""
        delay, last = 5.0, ""
        for attempt in range(MAX_ATTEMPTS):
            self.limiter.wait()
            try:
                return self._call(image_png, prompt, meta)
            except RateLimited as e:
                if e.daily:
                    raise QuotaExhausted(str(e)) from e
                last = str(e)
            except OSError as e:  # requests' timeouts / dropped connections are OSErrors: transient, retry
                last = f"{type(e).__name__}: {e}"
            time.sleep(delay)
            delay = min(delay * 2, 120)
        raise ProviderUnavailable(f"{self.name}: still failing after {MAX_ATTEMPTS} attempts; last error: {last[:300]}")

    def _call(self, image_png: bytes | None, prompt: str, meta: dict[str, Any] | None) -> str:
        raise NotImplementedError


class RateLimited(RuntimeError):
    def __init__(self, msg: str, daily: bool = False) -> None:
        super().__init__(msg)
        self.daily = daily
