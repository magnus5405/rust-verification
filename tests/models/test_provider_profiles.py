from __future__ import annotations

from src.models.provider_profiles import (
    copilot_provider_config_for_provider,
    normalize_base_url,
    ollama_native_base_url,
    ollama_openai_base_url,
    provider_display_name,
)
from src.tui.models import ResolvedProviderConfig


def test_ollama_url_normalization_adds_openai_v1_path() -> None:
    assert normalize_base_url("100.90.196.94:11434/") == "http://100.90.196.94:11434"
    assert ollama_native_base_url("http://100.90.196.94:11434/v1") == (
        "http://100.90.196.94:11434"
    )
    assert ollama_openai_base_url("http://100.90.196.94:11434") == (
        "http://100.90.196.94:11434/v1"
    )


def test_hosted_copilot_provider_omits_custom_provider_payload() -> None:
    provider = ResolvedProviderConfig(provider_id="copilot", type="copilot")

    assert copilot_provider_config_for_provider(provider) is None


def test_default_profile_display_name_is_not_blank() -> None:
    assert provider_display_name("default", "copilot") == "GitHub Copilot"


def test_ollama_provider_maps_to_openai_compatible_payload() -> None:
    provider = ResolvedProviderConfig(
        provider_id="local-oss",
        type="ollama",
        base_url="http://100.90.196.94:11434",
        model="gpt-oss:20b",
    )

    assert copilot_provider_config_for_provider(provider) == {
        "type": "openai",
        "wire_api": "completions",
        "base_url": "http://100.90.196.94:11434/v1",
    }


def test_anthropic_provider_preserves_api_key_and_base_url() -> None:
    provider = ResolvedProviderConfig(
        provider_id="anthropic",
        type="anthropic",
        api_key="sk-ant",
        base_url="https://api.anthropic.com/v1/",
        wire_api="messages",
    )

    assert copilot_provider_config_for_provider(provider) == {
        "type": "anthropic",
        "wire_api": "messages",
        "base_url": "https://api.anthropic.com/v1",
        "api_key": "sk-ant",
    }
