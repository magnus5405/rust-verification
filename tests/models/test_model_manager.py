"""Tests for model manager permission handling."""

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
    """Handler should approve only tools relevant to the current stage."""
    _, _, handler = _setup(tmp_path)
    

    testing_ok = handler.handle_request(_request("view"), logger=lambda _msg: None)
    translation_blocked = handler.handle_request(
        _request("cargo_hax_into_lean"), logger=lambda _msg: None
    )

    assert testing_ok.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert translation_blocked.kind == ToolRequestResultKind.REJECTED_REQUEST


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
    """Writable files should be constrained by pipeline stage."""
    _model_manager, _pipeline, handler = _setup(tmp_path)

    arguments = ToolRequestArgs(paths=["./README.md"], skills=[])

    rejected_write = handler.handle_request(
        _request_with_args("write_file", arguments=arguments),
        logger=lambda _msg: None,
    )

    assert rejected_write.kind == ToolRequestResultKind.REJECTED_REQUEST


def test_write_file_not_globally_allowed_when_stage_omits_tool(tmp_path: Path) -> None:
    """A stage allowed path should not imply write access without write_file."""
    pipeline = Pipeline.load("rust_code_hax", tmp_path)
    handler = StateAwareToolRequestHandler(lambda _msg: None, pipeline, tmp_path)

    arguments = ToolRequestArgs(paths=["src/lib.rs"],skills=[])

    rejected_write = handler.handle_request(
        _request_with_args("write_file", arguments=arguments),
        logger=lambda _msg: None,
    )

    assert pipeline.current_stage_name() == "read_code"
    assert rejected_write.kind == ToolRequestResultKind.REJECTED_REQUEST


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
    """Subagent target params should be treated as write paths."""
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
    assert rejected_subagent.kind == ToolRequestResultKind.REJECTED_REQUEST


def test_state_aware_handler_allows_writes_for_allowed_files(tmp_path: Path) -> None:
    """src/lib.rs should be writable during hax annotation/translation/lean verification."""
    model_manager, pipeline, handler = _setup(tmp_path)

    arguments = ToolRequestArgs(paths=["src/lib.rs"], skills=[])

    cargo_toml_write = handler.handle_request(
        _request_with_args("write_file", arguments=arguments),
        logger=lambda _msg: None,
    )

    assert cargo_toml_write.kind == ToolRequestResultKind.ALLOWED_REQUEST


def test_tool_blocked_until_first_stage_completion(tmp_path: Path) -> None:
    """Tools should be blocked until the first stage is completed."""
    _, pipeline, handler = _setup(tmp_path)

    assert pipeline.current_stage_name() == "prepare"

    arguments = ToolRequestArgs(paths=[], skills=[])

    rejected_write = handler.handle_request(
        _request_with_args("cargo_build", arguments),
        logger=lambda _msg: None,
    )

    assert rejected_write.kind == ToolRequestResultKind.REJECTED_REQUEST

    pipeline.record(
            tool_name="view",
            exit_code=0,
            stdout="",
            stderr="",)
    pipeline.record(
            tool_name="advance_to_next_task",
            exit_code=0,
            stdout="",
            stderr="",)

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
