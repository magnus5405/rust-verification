from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.tui.settings import flatten_settings, resolve_runtime_settings


def test_env_can_select_and_fill_ollama_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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


def test_config_registry_lists_only_saved_provider_profiles(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.models.config.config import SettingsManager
    from src.tui.config.services.sdk_registry import AgentConfigProviderRegistry

    monkeypatch.setattr(
        SettingsManager,
        "MODEL_CONFIG_PATH",
        tmp_path / ".project-config" / "model_config.json",
    )
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)

    options = AgentConfigProviderRegistry().list_sdks()
    option_ids = {option.id for option in options}

    assert option_ids == {"default"}


def test_config_registry_creates_default_auto_profile_when_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.models.config.config import SettingsManager
    from src.tui.config.services.sdk_registry import AgentConfigProviderRegistry

    config_path = tmp_path / ".project-config" / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_path)
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)

    options = AgentConfigProviderRegistry().list_sdks()
    profiles = SettingsManager.load_model_profiles()

    assert [option.id for option in options] == ["default"]
    assert len(profiles) == 1
    assert profiles[0].profile_id == "default"
    assert profiles[0].main_model.model_name == "auto"


def test_config_registry_hides_default_auto_profile_when_other_profiles_exist(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.models.config.config import (
        ModelConfiguration,
        ModelProfile,
        ProviderConfig,
        SDKProviderKind,
        SettingsManager,
        WireApiKind,
    )
    from src.models.model_interface import SDKClientKind
    from src.tui.config.services.sdk_registry import AgentConfigProviderRegistry

    config_path = tmp_path / ".project-config" / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_path)
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)
    local_profile = ModelProfile(
        profile_id="local",
        main_model=ModelConfiguration(
            model_name="gpt-oss:20b",
            provider=ProviderConfig(
                provider_id="local",
                provider_kind=SDKProviderKind.OPENAI_COMPATIBLE,
                wire_api=WireApiKind.COMPLETIONS,
                api_key=None,
                base_url="http://localhost:11434/v1",
            ),
            client_id=SDKClientKind.COPILOT_CLIENT,
        ),
    )
    SettingsManager.save_model_profiles([SettingsManager.default_model_profile(), local_profile])

    options = AgentConfigProviderRegistry().list_sdks()

    assert [(option.id, option.name) for option in options] == [
        ("local", "local")
    ]


def test_config_registry_shows_user_named_copilot_auto_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.models.config.config import (
        ModelConfiguration,
        ModelProfile,
        ProviderConfig,
        SDKProviderKind,
        SettingsManager,
        WireApiKind,
    )
    from src.models.model_interface import SDKClientKind
    from src.tui.config.services.sdk_registry import AgentConfigProviderRegistry

    config_path = tmp_path / ".project-config" / "model_config.json"
    monkeypatch.setattr("src.tui.settings.PREFERENCES_PATH", tmp_path / "missing.json")
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_path)
    monkeypatch.setattr("src.tui.settings._load_dotenv", lambda: None)
    profile = ModelProfile(
        profile_id="Github Copilot Auto",
        main_model=ModelConfiguration(
            model_name="auto",
            provider=ProviderConfig(
                provider_id="Github Copilot Auto",
                provider_kind=SDKProviderKind.COPILOT,
                wire_api=WireApiKind.RESPONSES,
                api_key="saved-token",
                base_url=None,
            ),
            client_id=SDKClientKind.COPILOT_CLIENT,
        ),
    )
    SettingsManager.save_model_profiles([SettingsManager.default_model_profile(), profile])

    options = AgentConfigProviderRegistry().list_sdks()

    assert [(option.id, option.name) for option in options] == [
        ("Github Copilot Auto", "Github Copilot Auto")
    ]


def test_provider_preferences_save_to_model_config_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.models.config.config import SettingsManager, SDKProviderKind
    from src.tui.config.services.settings_persistence import save_provider_preferences

    config_path = tmp_path / ".project-config" / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_path)

    settings = save_provider_preferences(
        "local",
        provider_type="ollama",
        model_id="gpt-oss:20b",
        reasoning_effort=None,
        api_key=None,
        base_url="http://localhost:11434",
        wire_api=None,
        verification_method="aeneas",
    )
    profiles = SettingsManager.load_model_profiles()

    assert config_path.is_file()
    assert settings.selected_provider == "local"
    assert len(profiles) == 1
    assert profiles[0].profile_id == "local"
    assert profiles[0].main_model.model_name == "gpt-oss:20b"
    assert profiles[0].main_model.provider.provider_kind == SDKProviderKind.OLLAMA


def test_provider_preferences_replaces_generated_default_auto_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.models.config.config import SettingsManager
    from src.tui.config.services.settings_persistence import save_provider_preferences

    config_path = tmp_path / ".project-config" / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_path)
    SettingsManager.save_model_profiles([SettingsManager.default_model_profile()])

    save_provider_preferences(
        "local",
        provider_type="ollama",
        model_id="gpt-oss:20b",
        reasoning_effort=None,
        api_key=None,
        base_url="http://localhost:11434",
        wire_api=None,
        verification_method="aeneas",
    )

    assert [profile.profile_id for profile in SettingsManager.load_model_profiles()] == ["local"]


def test_provider_preferences_preserves_user_named_copilot_auto_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.models.config.config import (
        ModelConfiguration,
        ModelProfile,
        ProviderConfig,
        SDKProviderKind,
        SettingsManager,
        WireApiKind,
    )
    from src.models.model_interface import SDKClientKind
    from src.tui.config.services.settings_persistence import save_provider_preferences

    config_path = tmp_path / ".project-config" / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_path)
    SettingsManager.save_model_profiles(
        [
            ModelProfile(
                profile_id="Github Copilot Auto",
                main_model=ModelConfiguration(
                    model_name="auto",
                    provider=ProviderConfig(
                        provider_id="Github Copilot Auto",
                        provider_kind=SDKProviderKind.COPILOT,
                        wire_api=WireApiKind.RESPONSES,
                        api_key="saved-token",
                        base_url=None,
                    ),
                    client_id=SDKClientKind.COPILOT_CLIENT,
                ),
            )
        ]
    )

    save_provider_preferences(
        "local",
        provider_type="ollama",
        model_id="gpt-oss:20b",
        reasoning_effort=None,
        api_key=None,
        base_url="http://localhost:11434",
        wire_api=None,
        verification_method="aeneas",
    )

    assert [profile.profile_id for profile in SettingsManager.load_model_profiles()] == [
        "local",
        "Github Copilot Auto",
    ]


def test_openai_compatible_save_defaults_wire_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.models.config.config import SettingsManager, WireApiKind
    from src.tui.config.services.settings_persistence import save_provider_preferences

    config_path = tmp_path / ".project-config" / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_path)

    save_provider_preferences(
        "compatible",
        provider_type="openai-compatible",
        model_id="tool-model",
        reasoning_effort=None,
        api_key="sk-test",
        base_url="http://localhost:8080/v1",
        wire_api=None,
        verification_method="aeneas",
    )

    profiles = SettingsManager.load_model_profiles()
    assert profiles[0].main_model.provider.wire_api == WireApiKind.COMPLETIONS
