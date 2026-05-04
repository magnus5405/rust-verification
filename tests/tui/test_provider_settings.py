from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.tui.settings import flatten_settings, load_settings, resolve_runtime_settings, save_settings
from src.tui.models import ProviderSettings, TuiSettings


def test_legacy_copilot_sdk_settings_mirror_to_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings_path = tmp_path / "agent_settings.json"
    settings_path.write_text(
        json.dumps(
            {
                "selected_sdk": "copilot",
                "sdks": {
                    "copilot": {
                        "model": "gpt-5.3-codex",
                        "api_key": "ghp_saved",
                        "reasoning_effort": "xhigh",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", settings_path)
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)

    resolved = resolve_runtime_settings()

    assert resolved.selected_provider == "default"
    assert resolved.providers["default"].type == "copilot"
    assert resolved.providers["default"].model == "gpt-5.3-codex"
    assert resolved.providers["default"].api_key == "ghp_saved"
    assert resolved.providers["default"].reasoning_effort == "xhigh"


def test_env_can_select_and_fill_ollama_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", tmp_path / "missing.json")
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)
    monkeypatch.setenv("RUST_VERIFICATION_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://100.90.196.94:11434")
    monkeypatch.setenv("OLLAMA_MODEL", "gpt-oss:20b")

    resolved = resolve_runtime_settings()

    assert resolved.selected_provider == "ollama"
    assert resolved.selected_sdk == "copilot"
    assert resolved.providers["ollama"].base_url == "http://100.90.196.94:11434"
    assert resolved.providers["ollama"].model == "gpt-oss:20b"


def test_provider_profiles_json_adds_named_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", tmp_path / "missing.json")
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)
    monkeypatch.setenv("RUST_VERIFICATION_PROVIDER", "local")
    monkeypatch.setenv(
        "RUST_VERIFICATION_PROVIDER_PROFILES_JSON",
        json.dumps(
            {
                "local": {
                    "type": "ollama",
                    "base_url": "http://100.90.196.94:11434",
                    "model": "gpt-oss:20b",
                }
            }
        ),
    )

    flat = flatten_settings()

    assert flat["selected_provider"] == "local"
    assert flat["providers"]["local"]["type"] == "ollama"
    assert flat["providers"]["local"]["model"] == "gpt-oss:20b"


def test_new_provider_settings_save_round_trips(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = TuiSettings()
    settings.selected_provider = "ollama"
    settings.providers["ollama"] = ProviderSettings(
        type="ollama",
        base_url="http://100.90.196.94:11434",
        model="gpt-oss:20b",
        enabled=True,
    )
    settings_path = tmp_path / "agent_settings.json"

    save_settings(settings, settings_path)
    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", settings_path)

    loaded = load_settings()

    assert loaded.selected_provider == "ollama"
    assert loaded.providers["ollama"].type == "ollama"
    assert loaded.providers["ollama"].model == "gpt-oss:20b"


def test_config_registry_lists_only_saved_provider_profiles(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.tui.config.services.sdk_registry import AgentConfigProviderRegistry

    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", tmp_path / "missing.json")
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)

    options = AgentConfigProviderRegistry().list_sdks()
    option_ids = {option.id for option in options}

    assert option_ids == {"default"}
