"""Provider-profile helpers for Copilot SDK backed sessions."""

from __future__ import annotations

from typing import Any, Optional
from urllib.parse import urlsplit, urlunsplit

from src.models.config.config import ProviderConfig, SDKProviderKind



HOSTED_COPILOT_PROVIDER_TYPES = {"copilot", "github-copilot", ""}
CUSTOM_PROVIDER_TYPES = {"ollama", "openai", "anthropic", "openai-compatible"}


def normalize_provider_type(provider_type: str | None) -> str:
    """Normalize user-facing provider type labels."""

    raw = (provider_type or "copilot").strip().lower()
    if raw in {"github", "github-copilot"}:
        return "copilot"
    if raw in {"openai_compatible", "openai compatible", "compatible"}:
        return "openai-compatible"
    return raw


def normalize_base_url(base_url: str) -> str:
    """Return a stable base URL without a trailing slash."""

    stripped = base_url.strip().rstrip("/")
    if not stripped:
        return ""
    parts = urlsplit(stripped)
    if not parts.scheme:
        stripped = f"http://{stripped}"
        parts = urlsplit(stripped)
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))


def ollama_native_base_url(base_url: str) -> str:
    """Return the native Ollama base URL used for /api/* endpoints."""

    normalized = normalize_base_url(base_url)
    return normalized[:-3] if normalized.endswith("/v1") else normalized


def ollama_openai_base_url(base_url: str) -> str:
    """Return the Ollama OpenAI-compatible /v1 base URL."""

    native = ollama_native_base_url(base_url or "http://localhost:11434")
    return f"{native}/v1"


def copilot_provider_config_for_provider(
    provider: ProviderConfig | None,
) -> Optional[dict[str, Any]]:
    """Convert a stored provider profile to the Copilot SDK provider payload."""

    if provider is None:
        return None

    provider_type: SDKProviderKind = provider.provider_kind


    wire_api = provider.wire_api or "completions"
    payload: dict[str, Any] = {"wire_api": wire_api}
    base_url = provider.base_url
    if base_url is None:
        return None
    if provider_type == SDKProviderKind.OLLAMA:
        payload.update(
            {
                "type": "openai",
                "base_url": ollama_openai_base_url(base_url),
            }
        )
    elif provider_type == SDKProviderKind.ANTHROPIC:
        payload["type"] = "anthropic"
        if provider.base_url:
            payload["base_url"] = normalize_base_url(base_url)
    else:
        payload["type"] = "openai"
        if provider.base_url:
            payload["base_url"] = normalize_base_url(base_url)

    if provider.api_key:
        payload["api_key"] = provider.api_key
    return payload


def provider_display_name(provider_id: SDKProviderKind) -> str:
    """Return a compact label for provider-profile selectors."""

    names = {
        SDKProviderKind.COPILOT: "GitHub Copilot",
        SDKProviderKind.OLLAMA: "Ollama",
        SDKProviderKind.OPENAI: "OpenAI",
        SDKProviderKind.ANTHROPIC: "Anthropic",
        SDKProviderKind.OPENAI_COMPATIBLE: "OpenAI-compatible",
    }
    name: str = names.get(provider_id, provider_id.value)

    return name
