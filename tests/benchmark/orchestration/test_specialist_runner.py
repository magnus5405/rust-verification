from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, cast

import pytest

from src.benchmark.orchestration.specialist_runner import (
    SpecialistResponse,
    SpecialistRunnerFactory,
)
from src.models.config.config import ProviderConfig, SDKProviderKind
from src.models.model_interface import (
    SDKSessionEvent,
    SDKSessionEventType,
    SDKSessionPayload,
    SessionConfiguration,
)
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


class _EmittingSDKSession(FakeSDKSession):
    def __init__(self, events: list[SDKSessionEvent]) -> None:
        super().__init__()
        self.events = events
        self.handlers: list[Callable[[SDKSessionEvent], None]] = []

    def on(self, handler: Callable[[SDKSessionEvent], None]) -> Callable[[], None]:
        self.handlers.append(handler)

        def _unsubscribe() -> None:
            try:
                self.handlers.remove(handler)
            except ValueError:
                pass

        return _unsubscribe

    async def send(self, payload: SDKSessionPayload) -> None:
        await super().send(payload)
        for event in self.events:
            for handler in list(self.handlers):
                handler(event)


class _EmittingSDKClient(FakeSDKClient):
    def __init__(self, events: list[SDKSessionEvent]) -> None:
        super().__init__(model_name="fake-model", client_id="copilot")
        self.events = events

    async def create_session(self, session_cfg: SessionConfiguration) -> FakeSDKSession:
        self.session_configs.append(session_cfg)
        self._session = _EmittingSDKSession(self.events)
        return self._session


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
    assert session_cfg.available_tools == []
    assert "task" in (session_cfg.excluded_tools or [])
    assert "view" in (session_cfg.excluded_tools or [])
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


@pytest.mark.asyncio
async def test_specialist_runner_returns_final_assistant_message_content(tmp_path: Path) -> None:
    _, handler, _, _ = build_mock_pipeline_handler_runtime_runner(tmp_path)
    events = [
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE,
            data=SimpleNamespace(content="```rust\n// generated unit tests\n```\n"),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.SESSION_IDLE,
            data=SimpleNamespace(background_tasks=None),
        ),
    ]
    client = _EmittingSDKClient(events)
    manager = _StubModelManager(
        client=client,
        handler=cast(StateAwareToolRequestHandler, handler),
    )
    seen_events: list[SDKSessionEvent] = []
    visible_lines: list[str] = []

    def _visible_log_factory(title: str) -> Callable[[str], None]:
        visible_lines.append(f"title:{title}")
        return visible_lines.append

    factory = SpecialistRunnerFactory(
        client=SDKClientKind.COPILOT_CLIENT,
        model_manager=manager,
        event_log=seen_events.append,
        model_id="fake-model",
        reasoning=None,
        provider_id="copilot",
        provider_config=_provider_config(),
        bench_log=None,
        skill_directories=[],
        logger=lambda _line: None,
        workspace=tmp_path,
        subagent_log_factory=_visible_log_factory,
    )

    result = await factory.build_runner()("rust-test-writer", "hello")

    assert result["error"] is None
    assert result["content"] == "```rust\n// generated unit tests\n```"
    assert seen_events == events
    assert visible_lines[0] == "title:Subagent rust-test-writer"
    assert any("\n[bold green]Agent:[/bold green]" in line for line in visible_lines)
    assert any("// generated unit tests" in line for line in visible_lines)
    assert all("[session]" not in line for line in visible_lines)
    assert all(not line.startswith("assistant.") for line in visible_lines)


@pytest.mark.asyncio
async def test_specialist_runner_visible_log_keeps_only_meaningful_events(
    tmp_path: Path,
) -> None:
    _, handler, _, _ = build_mock_pipeline_handler_runtime_runner(tmp_path)
    events = [
        SDKSessionEvent(
            type=SDKSessionEventType.SESSION_INFO,
            data=SimpleNamespace(message="provider bookkeeping"),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.PENDING_MESSAGES_MODIFIED,
            data=SimpleNamespace(),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_REASONING,
            data=SimpleNamespace(reasoning_text="checking generated tests"),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.TOOL_EXECUTION_START,
            data=SimpleNamespace(
                tool_name="cargo_test",
                tool_call_id="call_1",
                arguments={},
            ),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.TOOL_EXECUTION_COMPLETE,
            data=SimpleNamespace(
                tool_name="cargo_test",
                tool_call_id="call_1",
                result=SimpleNamespace(content=json.dumps({"exit_code": 0})),
            ),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE,
            data=SimpleNamespace(content="tests are ready"),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.SESSION_IDLE,
            data=SimpleNamespace(background_tasks=None),
        ),
    ]
    client = _EmittingSDKClient(events)
    manager = _StubModelManager(
        client=client,
        handler=cast(StateAwareToolRequestHandler, handler),
    )
    visible_lines: list[str] = []

    def _visible_log_factory(title: str) -> Callable[[str], None]:
        visible_lines.append(f"title:{title}")
        return visible_lines.append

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
        subagent_log_factory=_visible_log_factory,
    )

    result = await factory.build_runner()("rust-test-writer", "hello")

    rendered = "\n".join(visible_lines)
    assert result["error"] is None
    assert result["content"] == "tests are ready"
    assert "Thinking:" in rendered
    assert "checking generated tests" in rendered
    assert "Running cargo test" in rendered
    assert "Tests succeeded" in rendered
    assert "tests are ready" in rendered
    assert "provider bookkeeping" not in rendered
    assert "pending_messages.modified" not in rendered


@pytest.mark.asyncio
async def test_specialist_runner_prefers_streamed_deltas_over_final_duplicate(
    tmp_path: Path,
) -> None:
    _, handler, _, _ = build_mock_pipeline_handler_runtime_runner(tmp_path)
    events = [
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            data=SimpleNamespace(delta_content="use demo::*;\n"),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            data=SimpleNamespace(delta_content="#[test]\nfn it_works() {}\n"),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE,
            data=SimpleNamespace(content="this final payload would duplicate streamed content"),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.SESSION_IDLE,
            data=SimpleNamespace(background_tasks=None),
        ),
    ]
    client = _EmittingSDKClient(events)
    manager = _StubModelManager(
        client=client,
        handler=cast(StateAwareToolRequestHandler, handler),
    )
    visible_lines: list[str] = []

    def _visible_log_factory(title: str) -> Callable[[str], None]:
        visible_lines.append(f"title:{title}")
        return visible_lines.append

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
        subagent_log_factory=_visible_log_factory,
    )

    result = await factory.build_runner()("rust-test-writer", "hello")

    assert result["error"] is None
    assert result["content"] == "use demo::*;\n#[test]\nfn it_works() {}"
    rendered = "\n".join(visible_lines)
    assert "use demo::*;" in rendered
    assert "fn it_works() {}" in rendered
    assert "this final payload would duplicate streamed content" not in rendered


@pytest.mark.asyncio
async def test_specialist_runner_updates_visible_blocks_while_streaming(
    tmp_path: Path,
) -> None:
    _, handler, _, _ = build_mock_pipeline_handler_runtime_runner(tmp_path)
    events = [
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_REASONING_DELTA,
            data=SimpleNamespace(delta_content="checking "),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_REASONING_DELTA,
            data=SimpleNamespace(delta_content="edge cases"),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.TOOL_EXECUTION_START,
            data=SimpleNamespace(
                tool_name="cargo_test",
                tool_call_id="call_1",
                arguments={},
            ),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            data=SimpleNamespace(delta_content="use demo::*;\n"),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.ASSISTANT_MESSAGE_DELTA,
            data=SimpleNamespace(delta_content="#[test]\nfn it_works() {}\n"),
        ),
        SDKSessionEvent(
            type=SDKSessionEventType.SESSION_IDLE,
            data=SimpleNamespace(background_tasks=None),
        ),
    ]
    client = _EmittingSDKClient(events)
    manager = _StubModelManager(
        client=client,
        handler=cast(StateAwareToolRequestHandler, handler),
    )
    visible_events: list[tuple[str, str, str]] = []

    class _LiveSink:
        def __call__(self, rich_markup: str) -> None:
            visible_events.append(("append", "", rich_markup))

        def update_block(self, block_id: str, rich_markup: str) -> None:
            visible_events.append(("update", block_id, rich_markup))

        def finalize_block(self, block_id: str, rich_markup: str) -> None:
            visible_events.append(("finalize", block_id, rich_markup))

    def _visible_log_factory(_title: str) -> Callable[[str], None]:
        return cast(Callable[[str], None], _LiveSink())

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
        subagent_log_factory=_visible_log_factory,
    )

    result = await factory.build_runner()("rust-test-writer", "hello")

    assert result["error"] is None
    assert result["content"] == "use demo::*;\n#[test]\nfn it_works() {}"
    assert any(
        kind == "update" and block_id.startswith("reasoning:") and "checking edge cases" in markup
        for kind, block_id, markup in visible_events
    )
    assert any(
        kind == "update" and block_id.startswith("response:") and "fn it_works" in markup
        for kind, block_id, markup in visible_events
    )
    assert any(kind == "append" and "Running cargo test" in markup for kind, _, markup in visible_events)
