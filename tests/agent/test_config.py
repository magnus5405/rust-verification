"""
Tests that the agent configuration can be loaded and saved correctly.
"""


import yaml

from src.agent.config import load_config, save_config


class TestConfigFileHelpers:
    """_load_config and _save_config persist model and reasoning effort to YAML."""

    def test_load_config_returns_empty_dict_when_file_does_not_exist(self, tmp_path, monkeypatch):
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", tmp_path / "missing.yaml")
        assert load_config() == {}

    def test_load_config_reads_saved_model_and_reasoning_effort(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.yaml"
        cfg_file.write_text("model: gpt-4\nreasoning_effort: low\n")
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", cfg_file)

        cfg = load_config()
        assert cfg["model"] == "gpt-4"
        assert cfg["reasoning_effort"] == "low"

    def test_save_config_writes_model_name_to_yaml(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.yaml"
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", cfg_file)

        save_config("claude-3-5-sonnet")
        saved = yaml.safe_load(cfg_file.read_text())
        assert saved["model"] == "claude-3-5-sonnet"

    def test_save_config_includes_reasoning_effort_when_provided(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.yaml"
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", cfg_file)

        save_config("gpt-4o", reasoning_effort="medium")
        saved = yaml.safe_load(cfg_file.read_text())
        assert saved["reasoning_effort"] == "medium"

    def test_save_config_omits_reasoning_effort_when_none_is_passed(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.yaml"
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", cfg_file)

        save_config("gpt-4o", reasoning_effort=None)
        saved = yaml.safe_load(cfg_file.read_text())
        assert "reasoning_effort" not in saved

    def test_save_then_load_round_trips_correctly(self, tmp_path, monkeypatch):
        """Persisting config and reading it back must yield the original values."""
        cfg_file = tmp_path / "config.yaml"
        monkeypatch.setattr("src.agent.config.CONFIG_PATH", cfg_file)

        save_config("o3-mini", reasoning_effort="high")
        cfg = load_config()
        assert cfg["model"] == "o3-mini"
        assert cfg["reasoning_effort"] == "high"
