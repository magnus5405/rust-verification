"""Model discovery helpers for provider-profile configuration."""
# mypy: ignore-errors
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Awaitable, Callable

from src.models.model_interface import ModelSelectionOption
from src.models.model_capabilities import model_capabilities_from_ollama_show
from src.models.provider_profiles import (
    normalize_base_url,
    normalize_provider_type,
    ollama_native_base_url,
    ollama_openai_base_url,
)
from src.tui.models import ResolvedProviderConfig


def _json_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    timeout: float = 5.0,
) -> dict[str, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read())
    return payload if isinstance(payload, dict) else {}


def _model_option(
    model_id: str,
    name: str | None = None,
    *,
    capabilities: Any | None = None,
) -> ModelSelectionOption:
    return ModelSelectionOption(
        id=model_id,
        name=name or model_id,
        supported_reasoning_efforts=[],
        capabilities=capabilities,
    )


async def discover_provider_models(
    provider: ResolvedProviderConfig,
    *,
    hosted_model_discovery: Callable[[], Awaitable[list[ModelSelectionOption]]],
) -> list[ModelSelectionOption]:
    """Return provider models, filtering custom providers to tool-capable models when possible."""

    provider_type = normalize_provider_type(provider.type)
    if provider_type == "copilot":
        return await hosted_model_discovery()
    if provider_type == "ollama":
        return discover_ollama_models(provider.base_url)
    if provider_type in {"openai", "openai-compatible"}:
        return discover_openai_compatible_models(provider)
    if provider_type == "anthropic":
        return discover_anthropic_models(provider)
    return []


def discover_ollama_models(base_url: str) -> list[ModelSelectionOption]:
    """Discover Ollama models and retain only models advertising tool support."""

    native_base = ollama_native_base_url(base_url or "http://localhost:11434")
    try:
        payload = _json_request(f"{native_base}/api/tags")
    except (OSError, urllib.error.URLError, json.JSONDecodeError):
        return discover_openai_models_from_base(ollama_openai_base_url(native_base))

    raw_models = payload.get("models", [])
    if not isinstance(raw_models, list):
        return []

    options: list[ModelSelectionOption] = []
    for raw_model in raw_models:
        if not isinstance(raw_model, dict):
            continue
        model_id = raw_model.get("model") or raw_model.get("name")
        if not isinstance(model_id, str) or not model_id:
            continue
        try:
            details = _json_request(
                f"{native_base}/api/show",
                method="POST",
                body={"model": model_id},
            )
        except (OSError, urllib.error.URLError, json.JSONDecodeError):
            continue
        advertised_capabilities = details.get("capabilities", [])
        if isinstance(advertised_capabilities, list) and "tools" not in advertised_capabilities:
            continue
        model_capabilities = model_capabilities_from_ollama_show(details)
        name = raw_model.get("name")
        options.append(
            _model_option(
                model_id,
                name if isinstance(name, str) else None,
                capabilities=model_capabilities,
            )
        )
    return options


def discover_openai_models_from_base(
    base_url: str,
    *,
    api_key: str = "",
    bearer_token: str = "",
) -> list[ModelSelectionOption]:
    headers: dict[str, str] = {}
    token = bearer_token or api_key
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        payload = _json_request(f"{normalize_base_url(base_url)}/models", headers=headers)
    except (OSError, urllib.error.URLError, json.JSONDecodeError):
        return []
    data = payload.get("data", [])
    if not isinstance(data, list):
        return []
    options: list[ModelSelectionOption] = []
    for raw_model in data:
        if not isinstance(raw_model, dict):
            continue
        model_id = raw_model.get("id")
        if isinstance(model_id, str) and model_id:
            options.append(_model_option(model_id))
    return options


def discover_openai_compatible_models(
    provider: ResolvedProviderConfig,
) -> list[ModelSelectionOption]:
    base_url = provider.base_url or "https://api.openai.com/v1"
    return discover_openai_models_from_base(
        base_url,
        api_key=provider.api_key,
        bearer_token=provider.bearer_token,
    )


def discover_anthropic_models(provider: ResolvedProviderConfig) -> list[ModelSelectionOption]:
    base_url = normalize_base_url(provider.base_url or "https://api.anthropic.com/v1")
    headers = {
        "x-api-key": provider.api_key,
        "anthropic-version": "2023-06-01",
    }
    if not provider.api_key:
        return []
    try:
        payload = _json_request(f"{base_url}/models", headers=headers)
    except (OSError, urllib.error.URLError, json.JSONDecodeError):
        return []
    data = payload.get("data", [])
    if not isinstance(data, list):
        return []
    options: list[ModelSelectionOption] = []
    for raw_model in data:
        if not isinstance(raw_model, dict):
            continue
        model_id = raw_model.get("id")
        display_name = raw_model.get("display_name")
        if isinstance(model_id, str) and model_id:
            options.append(_model_option(model_id, display_name if isinstance(display_name, str) else None))
    return options
