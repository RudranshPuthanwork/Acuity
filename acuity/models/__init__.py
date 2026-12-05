"""Model registry. Model ids are overridable by env var because free-tier names change; run
`acuity models --check` to confirm each id against the provider before a real run."""
from __future__ import annotations

import os

from acuity.models.base import CacheMiss, ProviderUnavailable, QuotaExhausted, ResponseCache, VisionModel
from acuity.models.mock import MockModel
from acuity.models.providers import GoogleAIStudio, Ollama, OpenRouter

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


def get(name: str, cache: ResponseCache | None = None) -> VisionModel:
    cls, default_id, env, rpm = MODELS[name]
    model_id = os.environ.get(env, default_id) if env else default_id
    return cls(name, model_id, rpm=rpm, cache=cache)


def is_mock(name: str) -> bool:
    return MODELS[name][0] is MockModel


__all__ = ["MODELS", "BLIND_MODEL", "get", "is_mock", "ResponseCache", "CacheMiss", "QuotaExhausted", "ProviderUnavailable", "VisionModel"]
