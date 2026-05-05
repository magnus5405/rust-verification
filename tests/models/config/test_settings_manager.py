from __future__ import annotations

from pathlib import Path

import pytest

from src.benchmark.orchestration.benchmark_data import ModelConfiguration
from src.models.config.config import (
    ProviderConfig,
    SettingsManager,
    WireApiKind,
)
from src.models.model_interface import SDKClientKind


def _sample_provider_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="test-provider",
        wire_api=WireApiKind.COMPLETIONS,
        api_key="sk-test-key",
        base_url="https://api.example.com/v1",
    )


def _sample_model_configuration() -> ModelConfiguration:
    return ModelConfiguration(
        model_name="test-model",
        provider=_sample_provider_config(),
        client_id=SDKClientKind.COPILOT_CLIENT,
        reasoning_effort="medium",
    )


@pytest.mark.asyncio
async def test_save_and_load_model_configurations_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_file = tmp_path / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_file)

    original = _sample_model_configuration()

    SettingsManager.save_model_configurations([original])
    assert config_file.is_file(), "Expected model_config.json to be written"

    loaded = SettingsManager.load_model_configurations()

    assert len(loaded) == 1
    restored = loaded[0]

    assert restored.model_name == original.model_name
    assert restored.client_id == original.client_id
    assert restored.reasoning_effort == original.reasoning_effort

    assert restored.provider.provider_id == original.provider.provider_id
    assert restored.provider.wire_api == original.provider.wire_api
    assert restored.provider.api_key == original.provider.api_key
    assert restored.provider.base_url == original.provider.base_url


@pytest.mark.asyncio
async def test_load_model_configurations_returns_empty_for_missing_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing = tmp_path / "nonexistent.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", missing)

    result = SettingsManager.load_model_configurations()
    assert result == []


@pytest.mark.asyncio
async def test_save_and_load_multiple_configurations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_file = tmp_path / "model_config.json"
    monkeypatch.setattr(SettingsManager, "MODEL_CONFIG_PATH", config_file)

    first = _sample_model_configuration()
    second = ModelConfiguration(
        model_name="second-model",
        provider=ProviderConfig(
            provider_id="other-provider",
            wire_api=None,
            api_key=None,
            base_url="http://localhost:11434",
        ),
        client_id=SDKClientKind.COPILOT_CLIENT,
        reasoning_effort=None,
    )

    SettingsManager.save_model_configurations([first, second])

    loaded = SettingsManager.load_model_configurations()
    assert len(loaded) == 2

    assert loaded[0].model_name == "test-model"
    assert loaded[1].model_name == "second-model"
    assert loaded[1].provider.base_url == "http://localhost:11434"
    assert loaded[1].reasoning_effort is None
