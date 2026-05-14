"""Helpers for model capability overrides used by Copilot-backed providers."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from enum import Enum
import json
import re
from typing import Any
import urllib.error
import urllib.request

from copilot import ModelCapabilitiesOverride, ModelLimitsOverride

from src.models.provider_profiles import normalize_provider_type, ollama_native_base_url


def _coerce_context_window(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        coerced = int(value)
        return coerced if coerced > 0 else None
    if isinstance(value, str):
        normalized = value.strip().replace("_", "").replace(",", "")
        if normalized.isdigit():
            coerced = int(normalized)
            return coerced if coerced > 0 else None
    return None


def _context_key_matches(key: str) -> bool:
    normalized = re.sub(r"(?<!^)([A-Z])", r"_\1", key).replace(".", "_").lower()
    return normalized in {
        "context_length",
        "context_window",
        "context_window_tokens",
        "max_context_window_tokens",
        "num_ctx",
    } or normalized.endswith("_context_length")


def ollama_context_window_tokens(payload: Any) -> int | None:
    """Return the largest context-window value advertised in an Ollama payload."""

    if is_dataclass(payload) and not isinstance(payload, type):
        payload = asdict(payload)
    elif hasattr(payload, "to_dict") and callable(payload.to_dict):
        payload = payload.to_dict()

    candidates: list[int] = []
    stack: list[Any] = [payload]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for key, value in current.items():
                if isinstance(key, str) and _context_key_matches(key):
                    candidate = _coerce_context_window(value)
                    if candidate is not None:
                        candidates.append(candidate)
                if isinstance(value, dict | list | str):
                    stack.append(value)
            continue
        if isinstance(current, list):
            stack.extend(current)
            continue
        if isinstance(current, str):
            for match in re.finditer(
                r"(?im)^\s*(?:PARAMETER\s+)?(?:num_ctx|context_length)\s+(\d+)\s*$",
                current,
            ):
                candidates.append(int(match.group(1)))
    return max(candidates) if candidates else None


def context_window_tokens_from_payload(payload: Any) -> int | None:
    """Return the largest context-window value found in a capability-like payload."""

    return ollama_context_window_tokens(payload)


def model_capabilities_for_context_window(
    context_window_tokens: int | None,
) -> ModelCapabilitiesOverride | None:
    """Build a Copilot SDK capability override for a known context window."""

    if context_window_tokens is None or context_window_tokens <= 0:
        return None
    return ModelCapabilitiesOverride(
        limits=ModelLimitsOverride(max_context_window_tokens=context_window_tokens)
    )


def model_capabilities_from_ollama_show(
    payload: Any,
) -> ModelCapabilitiesOverride | None:
    """Build a Copilot capability override from an Ollama ``/api/show`` response."""

    return model_capabilities_for_context_window(ollama_context_window_tokens(payload))


def _ollama_show(base_url: str, model_id: str, *, timeout: float) -> dict[str, Any]:
    body = json.dumps({"model": model_id}).encode("utf-8")
    request = urllib.request.Request(
        f"{ollama_native_base_url(base_url or 'http://localhost:11434')}/api/show",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read())
    return payload if isinstance(payload, dict) else {}


def discover_ollama_model_capabilities(
    base_url: str,
    model_id: str,
    *,
    timeout: float = 5.0,
) -> ModelCapabilitiesOverride | None:
    """Fetch Ollama model metadata and return a Copilot capability override."""

    if not model_id:
        return None
    try:
        return model_capabilities_from_ollama_show(
            _ollama_show(base_url, model_id, timeout=timeout)
        )
    except (OSError, urllib.error.URLError, json.JSONDecodeError):
        return None


def discover_model_capabilities_for_provider(
    provider: Any,
    model_id: str,
    *,
    timeout: float = 5.0,
) -> ModelCapabilitiesOverride | None:
    """Discover capability overrides for provider/model pairs when supported."""

    raw_provider_type = getattr(provider, "provider_kind", getattr(provider, "type", ""))
    provider_type = (
        raw_provider_type.value if isinstance(raw_provider_type, Enum) else str(raw_provider_type)
    )
    if normalize_provider_type(provider_type) != "ollama":
        return None

    base_url = getattr(provider, "base_url", "") or "http://localhost:11434"
    return discover_ollama_model_capabilities(base_url, model_id, timeout=timeout)
