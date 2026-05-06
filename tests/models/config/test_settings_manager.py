from __future__ import annotations

from pathlib import Path
from typing import Optional

import pytest

from src.models.config.config import (
    ModelConfiguration,
    ModelProfile,
    ProviderConfig,
    SDKProviderKind,
    SettingsManager,
    WireApiKind,
)
from src.models.model_interface import SDKClientKind


def _sample_provider_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="test-provider",
        wire_api=WireApiKind.COMPLETIONS,
        api_key="sk-test-key",
        provider_kind=SDKProviderKind.COPILOT,
        base_url="https://api.example.com/v1",
    )


def _sample_model_configuration() -> ModelConfiguration:
    return ModelConfiguration(
        model_name="test-model",
        provider=_sample_provider_config(),
        client_id=SDKClientKind.COPILOT_CLIENT,
        reasoning_effort="medium",
    )


def _sample_model_profile(
    profile_id: Optional[str] = None,
    main_model: Optional[ModelConfiguration] = None,
    subagent_model: Optional[ModelConfiguration] = None,
) -> ModelProfile:
    return ModelProfile(
        profile_id=profile_id or "test-profile",
        main_model=main_model or _sample_model_configuration(),
        subagent_model=subagent_model or None,
    )


@pytest.mark.asyncio
async def test_load_model_profiles_missing_file_returns_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_file = tmp_path / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_file)

    loaded = SettingsManager.load_model_profiles()

    assert loaded == []


@pytest.mark.asyncio
async def test_ensure_model_profiles_creates_default_auto_copilot_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_file = tmp_path / ".project-config" / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_file)

    profiles = SettingsManager.ensure_model_profiles()

    assert config_file.is_file()
    assert len(profiles) == 1
    profile = profiles[0]
    assert profile.profile_id == "default"
    assert profile.main_model.model_name == "auto"
    assert profile.main_model.provider.provider_id == "default"
    assert profile.main_model.provider.provider_kind == SDKProviderKind.COPILOT
    assert profile.main_model.provider.api_key is None
    assert profile.subagent_model is None


@pytest.mark.asyncio
async def test_save_and_load_model_profiles_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_file = tmp_path / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_file)

    original = _sample_model_profile()

    SettingsManager.save_model_profiles([original])
    assert config_file.is_file(), "Expected model_config.json to be written"

    loaded = SettingsManager.load_model_profiles()

    assert len(loaded) == 1
    restored = loaded[0]

    assert restored.main_model.model_name == original.main_model.model_name
    assert restored.main_model.client_id == original.main_model.client_id
    assert restored.main_model.reasoning_effort == original.main_model.reasoning_effort

    assert restored.main_model.provider.provider_id == original.main_model.provider.provider_id
    assert restored.main_model.provider.wire_api == original.main_model.provider.wire_api
    assert restored.main_model.provider.api_key == original.main_model.provider.api_key
    assert restored.main_model.provider.base_url == original.main_model.provider.base_url

    assert restored.subagent_model is None



@pytest.mark.asyncio
async def test_save_and_load_multiple_profiles(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_file = tmp_path / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_file)

    first_main = _sample_model_configuration()
    second_main = ModelConfiguration(
        model_name="second-model",
        provider=ProviderConfig(
            provider_id="other-provider",
            wire_api=None,
            api_key=None,
            provider_kind=SDKProviderKind.COPILOT,
            base_url="http://localhost:11434",
        ),
        client_id=SDKClientKind.COPILOT_CLIENT,
        reasoning_effort=None,
    )
    subagent = ModelConfiguration(
        model_name="subagent-model",
        provider=ProviderConfig(
            provider_id="subagent-provider",
            wire_api=WireApiKind.RESPONSES,
            api_key="sk-subagent-key",
            provider_kind=SDKProviderKind.OPENAI,
            base_url="https://subagent.example.com/v1",
        ),
        client_id=SDKClientKind.COPILOT_CLIENT,
        reasoning_effort="low",
    )

    first = _sample_model_profile(main_model=first_main)
    second = _sample_model_profile(main_model=second_main, subagent_model=subagent)

    SettingsManager.save_model_profiles([first, second])

    loaded = SettingsManager.load_model_profiles()
    assert len(loaded) == 2

    assert loaded[0].main_model.model_name == "test-model"
    assert loaded[0].subagent_model is None

    assert loaded[1].main_model.model_name == "second-model"
    assert loaded[1].main_model.provider.base_url == "http://localhost:11434"
    assert loaded[1].main_model.reasoning_effort is None

    assert loaded[1].subagent_model is not None
    assert loaded[1].subagent_model.model_name == "subagent-model"
    assert loaded[1].subagent_model.provider.provider_id == "subagent-provider"
    assert loaded[1].subagent_model.provider.wire_api == WireApiKind.RESPONSES
    assert loaded[1].subagent_model.provider.api_key == "sk-subagent-key"
    assert loaded[1].subagent_model.reasoning_effort == "low"
