"""Tests for the TUI preferences persistence layer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.tui.settings import (
    load_legacy_settings,
    load_user_preferences,
    save_user_preferences,
    update_user_preferences,
)


def test_load_user_preferences_handles_missing_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.tui.settings.PREFERENCES_PATH", tmp_path / "missing.json")
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)
    preferences = load_user_preferences()
    assert preferences.selected_provider == "default"
    assert preferences.verification_method == "aeneas"
    assert preferences.benchmark_type == "rust_code"


def test_partial_json_loads_safely(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings_path = tmp_path / "user_preferences.json"
    settings_path.write_text(json.dumps({"selected_provider": "local"}), encoding="utf-8")
    monkeypatch.setattr("src.tui.settings.PREFERENCES_PATH", settings_path)
    preferences = load_user_preferences()
    assert preferences.selected_provider == "local"
    assert preferences.verification_method == "aeneas"


def test_saved_preferences_round_trip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    preferences_path = tmp_path / "user_preferences.json"
    monkeypatch.setattr("src.tui.settings.PREFERENCES_PATH", preferences_path)
    prefs = update_user_preferences(
        selected_provider="local",
        verification_method="hax",
        benchmark_type="predefined_task",
        predefined_task_id="rust/some-task",
        preferences=load_user_preferences(),
    )
    save_user_preferences(prefs, preferences_path)

    reloaded = load_user_preferences()
    assert reloaded.selected_provider == "local"
    assert reloaded.verification_method == "hax"
    assert reloaded.benchmark_type == "predefined_task"
    assert reloaded.predefined_task_id == "rust/some-task"


def test_retry_count_preferences_round_trip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    preferences_path = tmp_path / "user_preferences.json"
    monkeypatch.setattr("src.tui.settings.PREFERENCES_PATH", preferences_path)
    prefs = update_user_preferences(
        max_retries=4,
        preferences=load_user_preferences(),
    )
    save_user_preferences(prefs, preferences_path)

    reloaded = load_user_preferences()
    assert reloaded.max_retries == 4


def test_legacy_yaml_is_still_readable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legacy_path = tmp_path / "config.yaml"
    legacy_path.write_text("sdk: copilot\nmodel: gpt-4o\nreasoning_effort: medium\n", encoding="utf-8")
    monkeypatch.setattr("src.tui.settings.LEGACY_CONFIG_PATH", legacy_path)
    settings = load_legacy_settings()
    assert settings.selected_sdk == "copilot"
    assert settings.get_sdk("copilot").model == "gpt-4o"
    assert settings.get_sdk("copilot").reasoning_effort == "medium"
