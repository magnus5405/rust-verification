from __future__ import annotations

from pathlib import Path
from typing import Callable, cast

import pytest

from src.benchmark.orchestration.specialist_runner import (
    SpecialistResponse,
    SpecialistRunnerFactory,
)
from src.models.config.config import ProviderConfig, SDKProviderKind
from src.models.model_interface import SessionConfiguration
from src.models.model_manager import ModelManager
from src.models.request_handler import StateAwareToolRequestHandler
from src.utils.client_id import SDKClientKind
from tests.benchmark.orchestration.fake_sdk_client import FakeSDKClient, FakeSDKSession
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner


class _StubModelManager(ModelManager):
    def __init__(self, client: FakeSDKClient, handler: StateAwareToolRequestHandler) -> None:
        self._client = client
        self._handler = handler
        self.permission_logger: Callable[[str], None] | None = None

    def get_client(self, _client_id: str) -> FakeSDKClient:
        return self._client

    def get_permission_handler(self) -> StateAwareToolRequestHandler:
        return self._handler

    def set_permission_logger(self, logger: Callable[[str], None]) -> None:
        self.permission_logger = logger


def _provider_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="copilot",
        provider_kind=SDKProviderKind.COPILOT,
        wire_api=None,
        api_key=None,
        base_url=None,
    )


@pytest.mark.asyncio
async def test_specialist_runner_sets_session_config_fields(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, handler, _, _ = build_mock_pipeline_handler_runtime_runner(tmp_path)
    client = FakeSDKClient(model_name="fake-model", client_id="copilot")
    manager = _StubModelManager(
        client=client,
        handler=cast(StateAwareToolRequestHandler, handler),
    )

    factory = SpecialistRunnerFactory(
        client=SDKClientKind.COPILOT_CLIENT,
        model_manager=manager,
        event_log=lambda _event: None,
        model_id="fake-model",
        reasoning=None,
        provider_id="copilot",
        provider_config=_provider_config(),
        bench_log=None,
        skill_directories=["/tmp/skills"],
        logger=lambda _line: None,
        workspace=tmp_path,
    )

    async def _noop_send_wait(
        _session: FakeSDKSession,
        _options: dict[str, object],
        debug_log: Callable[[str], None] | None = None,
    ) -> None:
        del debug_log
        return None

    monkeypatch.setattr(
        SpecialistRunnerFactory,
        "_send_prompt_and_wait_benchmark_turn",
        _noop_send_wait,
    )

    runner = factory.build_runner()
    result: SpecialistResponse = await runner("rust-test-writer", "hello")

    assert result["error"] is None
    assert client.session_configs
    session_cfg: SessionConfiguration = client.session_configs[0]
    assert session_cfg.get_client_id() == "copilot"
    assert session_cfg.get_model_id() == "fake-model"
    assert session_cfg.get_permission_handler() is handler
    assert session_cfg.get_working_directory() == tmp_path
    assert session_cfg.excluded_tools == ["task"]
    assert session_cfg.skill_directories == ["/tmp/skills"]
    assert session_cfg.get_config_directory() == tmp_path / "agent"


@pytest.mark.asyncio
async def test_specialist_runner_aborts_session_after_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, handler, _, _ = build_mock_pipeline_handler_runtime_runner(tmp_path)
    client = FakeSDKClient(model_name="fake-model", client_id="copilot")
    manager = _StubModelManager(
        client=client,
        handler=cast(StateAwareToolRequestHandler, handler),
    )

    factory = SpecialistRunnerFactory(
        client=SDKClientKind.COPILOT_CLIENT,
        model_manager=manager,
        event_log=lambda _event: None,
        model_id="fake-model",
        reasoning=None,
        provider_id="copilot",
        provider_config=_provider_config(),
        bench_log=None,
        skill_directories=[],
        logger=lambda _line: None,
        workspace=tmp_path,
    )

    async def _noop_send_wait(
        _session: FakeSDKSession,
        _options: dict[str, object],
        debug_log: Callable[[str], None] | None = None,
    ) -> None:
        del debug_log
        return None

    monkeypatch.setattr(
        SpecialistRunnerFactory,
        "_send_prompt_and_wait_benchmark_turn",
        _noop_send_wait,
    )

    runner = factory.build_runner()
    _ = await runner("rust-test-writer", "hello")

    session = client.get_session()
    assert isinstance(session, FakeSDKSession)
    assert session.abort_calls == 1
