"""Tests for the compatibility config helpers backed by TUI settings."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.models.config import load_config, save_config


class TestConfigFileHelpers:
    """The compatibility helpers should read/write through the shared settings layer."""

    def test_load_config_returns_defaults_when_no_files_exist(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", tmp_path / "missing.json")
        monkeypatch.setattr("src.models.config.config.CONFIG_PATH", tmp_path / "missing.yaml")
        monkeypatch.setattr("src.tui.settings.LEGACY_REPO_CONFIG_PATH", tmp_path / "missing-repo.yaml")
        monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)
        monkeypatch.delenv("COPILOT_MODEL", raising=False)
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        cfg = load_config()
        assert cfg["selected_sdk"] == "copilot"
        assert cfg["verification_method"] == "aeneas"
        assert cfg["copilot_model"] == ""

    def test_load_config_reads_json_settings(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        settings_path = tmp_path / "agent_settings.json"
        settings_path.write_text(
            json.dumps(
                {
                    "selected_sdk": "copilot",
                    "verification_method": "hax",
                    "sdks": {
                        "copilot": {
                            "model": "gpt-4",
                            "reasoning_effort": "low",
                            "api_key": "ghp_saved",
                        },
                    },
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", settings_path)
        monkeypatch.setattr("src.models.config.config.CONFIG_PATH", tmp_path / "missing.yaml")

        cfg = load_config()
        assert cfg["selected_sdk"] == "copilot"
        assert cfg["verification_method"] == "hax"
        assert cfg["copilot_model"] == "gpt-4"
        assert cfg["copilot_reasoning_effort"] == "low"
        assert cfg["copilot_api_key"] == "ghp_saved"

    def test_save_config_writes_json_store(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        settings_path = tmp_path / "agent_settings.json"
        monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", settings_path)
        monkeypatch.setattr("src.models.config.config.CONFIG_PATH", tmp_path / "missing.yaml")

        save_config("claude-3-5-sonnet")
        saved = json.loads(settings_path.read_text(encoding="utf-8"))
        assert saved["selected_sdk"] == "copilot"
        assert saved["sdks"]["copilot"]["model"] == "claude-3-5-sonnet"

    def test_save_config_includes_reasoning_effort_when_provided(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        settings_path = tmp_path / "agent_settings.json"
        monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", settings_path)
        monkeypatch.setattr("src.models.config.config.CONFIG_PATH", tmp_path / "missing.yaml")

        save_config("gpt-4o", reasoning_effort="medium")
        saved = json.loads(settings_path.read_text(encoding="utf-8"))
        assert saved["sdks"]["copilot"]["reasoning_effort"] == "medium"

    def test_save_config_preserves_missing_reasoning_when_none_is_passed(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        settings_path = tmp_path / "agent_settings.json"
        settings_path.write_text(
            json.dumps(
                {
                    "selected_sdk": "copilot",
                    "sdks": {"copilot": {"model": "gpt-4o", "reasoning_effort": "high"}},
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", settings_path)
        monkeypatch.setattr("src.models.config.config.CONFIG_PATH", tmp_path / "missing.yaml")

        save_config("gpt-4o", reasoning_effort=None)
        saved = json.loads(settings_path.read_text(encoding="utf-8"))
        assert saved["sdks"]["copilot"]["reasoning_effort"] == "high"

    def test_save_then_load_round_trips_correctly(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        settings_path = tmp_path / "agent_settings.json"
        monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", settings_path)
        monkeypatch.setattr("src.models.config.config.CONFIG_PATH", tmp_path / "missing.yaml")

        save_config("o3-mini", reasoning_effort="high")
        cfg = load_config()
        assert cfg["copilot_model"] == "o3-mini"
        assert cfg["copilot_reasoning_effort"] == "high"

    def test_load_config_reads_legacy_yaml_when_json_is_absent(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        legacy_path = tmp_path / "config.yaml"
        legacy_path.write_text("sdk: copilot\nmodel: gpt-4o\nreasoning_effort: low\n")
        monkeypatch.setattr("src.tui.settings.SETTINGS_PATH", tmp_path / "missing.json")
        monkeypatch.setattr("src.models.config.config.CONFIG_PATH", legacy_path)

        cfg = load_config()
        assert cfg["selected_sdk"] == "copilot"
        assert cfg["copilot_model"] == "gpt-4o"
        assert cfg["copilot_reasoning_effort"] == "low"
