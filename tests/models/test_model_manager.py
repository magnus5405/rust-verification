"""Tests for model manager permission handling."""

import tempfile
from pathlib import Path
from typing import Callable

import pytest

from src.models.model_interface import ToolRequest, ToolRequestArgs, ToolRequestResultKind
from src.benchmark.pipeline import Pipeline
from src.models.model_manager import ModelManager
from src.models.request_handler import StateAwareToolRequestHandler

def mock_logger(x: str) -> None:
    print(x)

def _setup(tmp_path: Path) -> tuple[ModelManager, Pipeline, StateAwareToolRequestHandler]:
    workspace = tmp_path
    pipeline = Pipeline.load("mock_pipeline", workspace)
    model_manager = ModelManager(logger=lambda _msg: None)
    model_manager.set_pipeline(pipeline)
    handler = model_manager.get_permission_handler()
    return model_manager, pipeline, handler


def _request(tool_name: str) -> ToolRequest:
    arguments: ToolRequestArgs = ToolRequestArgs(paths=[], skills=[])
    return ToolRequest(name=tool_name, arguments=arguments, tool_call_id="call-1")


def _request_with_args(tool_name: str, arguments: ToolRequestArgs) -> ToolRequest:
    return ToolRequest(name=tool_name, tool_call_id="call-1", arguments=arguments)


def test_state_aware_handler_enforces_stage_relevant_tools(tmp_path: Path) -> None:
    """Stage-irrelevant tools should be recoverable tool results, not SDK rejects."""
    _, _, handler = _setup(tmp_path)
    

    testing_ok = handler.handle_request(_request("view"), logger=lambda _msg: None)
    translation_blocked = handler.handle_request(
        _request("cargo_hax_into_lean"), logger=lambda _msg: None
    )

    assert testing_ok.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert translation_blocked.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert "normal tool feedback" in translation_blocked.feedback


def test_state_aware_handler_blocks_file_access_outside_workspace(tmp_path: Path) -> None:
    """Read/write/list requests must stay inside the active benchmark workspace."""
    model_manager, pipeline, handler = _setup(tmp_path)

    arguments = ToolRequestArgs(paths=["../../src/models/model_manager.py"], skills=[])

    read_outside = handler.handle_request(
        _request_with_args("read_file", arguments=arguments),
    )

    arguments2 = ToolRequestArgs(paths=["../../README.md"], skills=[])

    write_outside = handler.handle_request(
        _request_with_args("write_file", arguments2),
        logger=lambda _msg: None,
    )

    assert read_outside.kind == ToolRequestResultKind.REJECTED_REQUEST
    assert write_outside.kind == ToolRequestResultKind.REJECTED_REQUEST


def test_state_aware_handler_allows_copilot_temp_tool_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Copilot materializes large tool stdout under the OS temp directory."""
    ext_root = tmp_path.parent / f"sys_tmp_{tmp_path.name}"
    ext_root.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(ext_root))
    scratch = ext_root / "1778499853808-copilot-tool-output-7bwlt8.txt"
    scratch.write_text("tool output", encoding="utf-8")
    _, _, handler = _setup(tmp_path)
    arguments = ToolRequestArgs(paths=[str(scratch)], skills=[])
    allowed = handler.handle_request(_request_with_args("view", arguments))
    assert allowed.kind == ToolRequestResultKind.ALLOWED_REQUEST

    other = ext_root / "unrelated.txt"
    other.write_text("x", encoding="utf-8")
    blocked = handler.handle_request(
        _request_with_args("view", ToolRequestArgs(paths=[str(other)], skills=[]))
    )
    assert blocked.kind == ToolRequestResultKind.REJECTED_REQUEST


def test_state_aware_handler_allows_shell_escaped_workspace_spaces(tmp_path: Path) -> None:
    """Model-emitted absolute paths may escape spaces as ``\\ ``."""
    workspace = tmp_path / "asdasdasd test"
    workspace.mkdir()
    pipeline = Pipeline.load("mock_pipeline", workspace)
    handler = StateAwareToolRequestHandler(lambda _msg: None, pipeline, workspace)
    escaped_workspace = str(workspace).replace(" ", "\\ ")

    result = handler.handle_request(
        _request_with_args(
            "view",
            ToolRequestArgs(paths=[escaped_workspace], skills=[]),
        )
    )

    assert result.kind == ToolRequestResultKind.ALLOWED_REQUEST


def test_state_aware_handler_allows_stage_writes_only(tmp_path: Path) -> None:
    """Stage write denials should be reported by the guarded tool call."""
    _model_manager, _pipeline, handler = _setup(tmp_path)

    arguments = ToolRequestArgs(paths=["./README.md"], skills=[])

    rejected_write = handler.handle_request(
        _request_with_args("write_file", arguments=arguments),
        logger=lambda _msg: None,
    )

    assert rejected_write.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert rejected_write.message == "Requested write target is not allowed in the current stage."


def test_write_file_not_globally_allowed_when_stage_omits_tool(tmp_path: Path) -> None:
    """A missing stage tool is recoverable so the session can continue."""
    pipeline = Pipeline.load("rust_code_hax", tmp_path)
    handler = StateAwareToolRequestHandler(lambda _msg: None, pipeline, tmp_path)

    arguments = ToolRequestArgs(paths=["src/lib.rs"],skills=[])

    rejected_write = handler.handle_request(
        _request_with_args("write_file", arguments=arguments),
        logger=lambda _msg: None,
    )

    assert pipeline.current_stage_name() == "read_code"
    assert rejected_write.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert "normal tool feedback" in rejected_write.feedback


def test_skill_tool_is_allowed_across_pipeline_stages(tmp_path: Path) -> None:
    """Main-agent skill loading should not be blocked by stage tool gates."""
    pipeline = Pipeline.load("rust_code_aeneas", tmp_path)
    handler = StateAwareToolRequestHandler(lambda _msg: None, pipeline, tmp_path)

    arguments = ToolRequestArgs(paths=[], skills=["aeneas-lean-core"])

    result = handler.handle_request(
        _request_with_args("skill", arguments=arguments),
        logger=lambda _msg: None,
    )

    assert pipeline.current_stage_name() == "read_code"
    assert result.kind == ToolRequestResultKind.ALLOWED_REQUEST


def test_subagent_write_targets_are_stage_checked(tmp_path: Path) -> None:
    """Subagent target params should be handled as recoverable write denials."""
    pipeline = Pipeline.load("rust_code_hax", tmp_path)
    pipeline.change_task(2)
    handler = StateAwareToolRequestHandler(lambda _msg: None, pipeline, tmp_path)

    arguments = ToolRequestArgs(
        paths=["proofs/Bad.lean", "tests/test_prop.rs"],
        skills=[],)

    rejected_subagent = handler.handle_request(
        _request_with_args(
            "subagent_generate_rust_tests",
            arguments,
        ),
        logger=lambda _msg: None,
    )

    assert pipeline.current_stage_name() == "test_writing"
    assert rejected_subagent.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert rejected_subagent.message == "Requested write target is not allowed in the current stage."


def test_state_aware_handler_allows_writes_for_allowed_files(tmp_path: Path) -> None:
    """src/lib.rs should be writable during hax annotation/translation/lean verification."""
    _, _, handler = _setup(tmp_path)

    arguments = ToolRequestArgs(paths=["src/lib.rs"], skills=[])

    cargo_toml_write = handler.handle_request(
        _request_with_args("write_file", arguments=arguments),
        logger=lambda _msg: None,
    )

    assert cargo_toml_write.kind == ToolRequestResultKind.ALLOWED_REQUEST


def test_tool_blocked_until_first_stage_completion(tmp_path: Path) -> None:
    """Early stage tool calls should not become terminal SDK permission rejects."""
    _, pipeline, handler = _setup(tmp_path)

    assert pipeline.current_stage_name() == "prepare"

    arguments = ToolRequestArgs(paths=[], skills=[])

    rejected_write = handler.handle_request(
        _request_with_args("cargo_build", arguments),
        logger=lambda _msg: None,
    )

    assert rejected_write.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert "normal tool feedback" in rejected_write.feedback

    pipeline.record(
            tool_name="view",
            exit_code=0,
            stdout="",
            stderr="",
            duration_seconds=0.1)
    pipeline.record(
            tool_name="advance_to_next_task",
            exit_code=0,
            stdout="",
            stderr="",
            duration_seconds=0.1)

    assert pipeline.current_stage_name() == "verify"

    arguments = ToolRequestArgs(paths=[], skills=[])

    rejected_write = handler.handle_request(
        _request_with_args("cargo_build", arguments),
        logger=lambda _msg: None,
    )

    assert rejected_write.kind == ToolRequestResultKind.ALLOWED_REQUEST


def test_model_manager_accepts_pipeline_objects(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """ModelManager should bind the YAML-backed Pipeline object directly."""

    class _FakeClientLoader:
        def __init__(self, logger: Callable[[str], None]) -> None:
            del logger

        def get_clients(self) -> dict[str, object]:
            ret: dict[str, object] = {
                "mock_client": self
            }
            return ret

    monkeypatch.setattr("src.models.model_manager.ClientLoader", _FakeClientLoader)

    manager, pipeline, _ = _setup(tmp_path)


    manager.set_pipeline(pipeline)
    assert manager.get_permission_handler() is not None
