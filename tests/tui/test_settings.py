"""Tests for the new TUI settings persistence layer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.tui.models import TuiSettings
from src.tui.settings import load_settings, resolve_runtime_settings, save_settings, update_sdk_settings


def test_load_settings_handles_missing_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", tmp_path / "missing.json")
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)
    settings = load_settings()
    assert settings.selected_sdk == "copilot"
    assert settings.verification_method == "aeneas"


def test_partial_json_loads_safely(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings_path = tmp_path / "agent_settings.json"
    settings_path.write_text(json.dumps({"sdks": {"copilot": {"model": "gpt-4.1"}}}), encoding="utf-8")
    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", settings_path)
    settings = load_settings()
    assert settings.get_sdk("copilot").model == "gpt-4.1"
    assert settings.selected_sdk == "copilot"


def test_saved_settings_override_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = TuiSettings()
    settings.get_sdk("copilot").api_key = "ghp_saved"
    settings_path = tmp_path / "agent_settings.json"
    save_settings(settings, settings_path)
    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", settings_path)
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_env")
    resolved = resolve_runtime_settings()
    assert resolved.sdks["copilot"].api_key == "ghp_saved"


def test_env_fills_missing_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", tmp_path / "missing.json")
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_env")
    resolved = resolve_runtime_settings()
    assert resolved.sdks["copilot"].api_key == "ghp_env"


def test_legacy_yaml_is_still_readable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legacy_path = tmp_path / "config.yaml"
    legacy_path.write_text("sdk: copilot\nmodel: gpt-4o\nreasoning_effort: medium\n", encoding="utf-8")
    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", tmp_path / "missing.json")
    monkeypatch.setattr("src.tui.settings.LEGACY_CONFIG_PATH", legacy_path)
    settings = load_settings()
    assert settings.selected_sdk == "copilot"
    assert settings.get_sdk("copilot").model == "gpt-4o"
    assert settings.get_sdk("copilot").reasoning_effort == "medium"


def test_update_sdk_settings_preserves_other_sdk_entries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = TuiSettings()
    settings.get_sdk("custom").model = "custom-1"
    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", tmp_path / "missing.json")
    updated = update_sdk_settings(
        "copilot",
        model="gpt-5",
        reasoning_effort="high",
        api_key="ghp_saved",
        verification_method="hax",
        settings=settings,
    )
    assert updated.get_sdk("copilot").model == "gpt-5"
    assert updated.get_sdk("custom").model == "custom-1"


def test_clear_reasoning_effort_overrides_legacy_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legacy_path = tmp_path / "config.yaml"
    legacy_path.write_text("sdk: copilot\nmodel: gpt-4o\nreasoning_effort: high\n", encoding="utf-8")
    settings_path = tmp_path / "agent_settings.json"
    monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", settings_path)
    monkeypatch.setattr("src.tui.settings.LEGACY_CONFIG_PATH", legacy_path)
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)

    updated = update_sdk_settings(
        "copilot",
        model="gpt-4.1",
        clear_reasoning_effort=True,
        settings=load_settings(),
    )
    save_settings(updated, settings_path)

    reloaded = load_settings()
    resolved = resolve_runtime_settings(reloaded)

    assert reloaded.get_sdk("copilot").reasoning_effort == ""
    assert resolved.sdks["copilot"].reasoning_effort == ""
