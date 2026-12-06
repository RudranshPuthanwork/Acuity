"""Model registry. Model ids are overridable by env var because free-tier names change; run
`acuity models --check` to confirm each id against the provider before a real run."""
from __future__ import annotations

import os

from acuity.models.base import CacheMiss, ProviderUnavailable, QuotaExhausted, ResponseCache, VisionModel
from acuity.models.custom import HFLocal, HTTPEndpoint, PythonAdapter
from acuity.models.mock import MockModel
from acuity.models.providers import GoogleAIStudio, LocalServer, Ollama, OpenAICompatible, OpenRouter

# name: (class, default model id, env override, requests per minute kept under the free limit)
MODELS: dict[str, tuple[type[VisionModel], str, str, float]] = {
    "gemini-flash": (GoogleAIStudio, "gemini-3.8-flash", "ACUITY_GEMINI_FLASH_ID", 8),
    "gemini-flash-lite": (GoogleAIStudio, "gemini-3.5-flash-lite", "ACUITY_GEMINI_LITE_ID", 8),
    "gemma-4": (GoogleAIStudio, "gemma-4-31b-it", "ACUITY_GEMMA_ID", 4),  # image tokens hit its per-minute cap
    "qwen-vl-local": (Ollama, "qwen2.5vl:7b", "ACUITY_OLLAMA_ID", 0),
    "nemotron-or": (OpenRouter, "nvidia/nemotron-3.5-super-vl:free", "ACUITY_OPENROUTER_ID", 15),
    "mock-frontier": (MockModel, "mock-frontier", "", 0),
    "mock-small": (MockModel, "mock-small", "", 0),
}

BLIND_MODEL = {"real": "gemini-flash-lite", "mock": "mock-small"}


# Any other model, without editing code: "<provider>:<model id>", e.g. openai:gpt-5-mini, google:gemini-3.8-pro,
# openrouter:qwen/qwen3-vl:free, ollama:llava:13b, local:<id from LM Studio / vLLM / llama.cpp>.
# Your own model: python:my_model.py (defines predict(image, question)), hf:<id or folder>, http:<url>. Requests per minute: ACUITY_RPM (default 10; 0 = no limit).
PROVIDERS: dict[str, type[VisionModel]] = {"google": GoogleAIStudio, "openrouter": OpenRouter, "ollama": Ollama,
                                           "openai": OpenAICompatible, "local": LocalServer,
                                           "python": PythonAdapter, "hf": HFLocal, "http": HTTPEndpoint}
LOCAL_PROVIDERS = {"ollama", "local", "python", "hf", "http"}  # on your own machine: no rate limit
KEY_HINT = {"google": "GEMINI_API_KEY", "openrouter": "OPENROUTER_API_KEY",
            "ollama": "a running Ollama server (OLLAMA_HOST)",
            "openai": "OPENAI_API_KEY, or ACUITY_OPENAI_BASE_URL pointing at a local server",
            "local": "a running local server (ACUITY_LOCAL_BASE_URL, default http://localhost:1234/v1)",
            "python": "a Python file or module with predict(image, question) -> str",
            "hf": 'transformers installed: pip install "acuity[hf]"',
            "http": "an http:// or https:// endpoint"}


def _resolve(name: str) -> tuple[type[VisionModel], str, float]:
    if name in MODELS:
        cls, default_id, env, rpm = MODELS[name]
        return cls, (os.environ.get(env, default_id) if env else default_id), rpm
    prov, sep, model_id = name.partition(":")
    if sep and prov in PROVIDERS and model_id:
        rpm = float(os.environ.get("ACUITY_RPM", "0" if prov in LOCAL_PROVIDERS else "10"))
        return PROVIDERS[prov], model_id, rpm
    known = ", ".join(MODELS)
    raise SystemExit(f"unknown model {name!r}. Use one of: {known}; or <provider>:<model id> with provider in "
                     f"{', '.join(PROVIDERS)} (for example openai:gpt-5-mini).")


def get(name: str, cache: ResponseCache | None = None) -> VisionModel:
    cls, model_id, rpm = _resolve(name)
    return cls(name, model_id, rpm=rpm, cache=cache)


def is_mock(name: str) -> bool:
    return _resolve(name)[0] is MockModel


def key_hint(name: str) -> str:
    return KEY_HINT.get(_resolve(name)[0].provider, "its API key")


__all__ = ["BLIND_MODEL", "MODELS", "PROVIDERS", "CacheMiss", "ProviderUnavailable", "QuotaExhausted", "ResponseCache", "VisionModel", "get", "is_mock", "key_hint"]
