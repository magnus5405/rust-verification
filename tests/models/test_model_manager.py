"""Tests for model manager permission handling."""

from types import SimpleNamespace
from pathlib import Path
from typing import Any, cast

import pytest

from src.models.model_interface import ToolRequest, ToolRequestResultKind
from src.benchmark.pipeline import Pipeline
from src.models.model_manager import ModelManager, StateAwareToolRequestHandler


def _request(tool_name: str) -> ToolRequest:
    return ToolRequest(name=tool_name, tool_call_id="call-1")


def _request_with_args(tool_name: str, args: list[str]) -> ToolRequest:
    return ToolRequest(
        name=tool_name,
        tool_call_id="call-1",
        arguments=cast(dict[str, str], cast(Any, args)),
    )


def test_state_aware_handler_defaults_to_build_stage() -> None:
    """Without bound pipeline state, the handler should default to build-stage rules."""
    handler = StateAwareToolRequestHandler(logger=lambda _msg: None)

    allowed = handler.handle_request(_request("cargo_build"), logger=lambda _msg: None)
    denied = handler.handle_request(_request("lake_build"), logger=lambda _msg: None)

    assert handler.detect_pipeline_state() == "build"
    assert allowed.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert denied.kind == ToolRequestResultKind.REJECTED_REQUEST


def test_state_aware_handler_detects_pipeline_stage() -> None:
    """Pipeline stage detection should reflect key state flags."""
    handler = StateAwareToolRequestHandler(logger=lambda _msg: None)

    handler.bind_pipeline_state(
        SimpleNamespace(
            build_passed=True,
            tests_passed_once=True,
            hax_annotations_present_once=True,
            hax_passed=False,
            lake_passed=False,
        )
    )
    assert handler.detect_pipeline_state() == "hax_translation"

    handler.bind_pipeline_state(
        SimpleNamespace(
            build_passed=True,
            tests_passed_once=True,
            hax_annotations_present_once=True,
            hax_passed=True,
            lake_passed=False,
        )
    )
    assert handler.detect_pipeline_state() == "lean_verification"


def test_state_aware_handler_enforces_stage_relevant_tools() -> None:
    """Handler should approve only tools relevant to the current stage."""
    handler = StateAwareToolRequestHandler(logger=lambda _msg: None)
    handler.bind_pipeline_state(
        SimpleNamespace(
            build_passed=True,
            tests_passed_once=False,
            hax_annotations_present_once=False,
            hax_passed=False,
            lake_passed=False,
        )
    )

    testing_ok = handler.handle_request(_request("cargo_test"), logger=lambda _msg: None)
    translation_blocked = handler.handle_request(
        _request("cargo_hax_into_lean"), logger=lambda _msg: None
    )

    assert handler.detect_pipeline_state() == "testing"
    assert testing_ok.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert translation_blocked.kind == ToolRequestResultKind.REJECTED_REQUEST


def test_state_aware_handler_blocks_file_access_outside_workspace() -> None:
    """Read/write/list requests must stay inside the active benchmark workspace."""
    handler = StateAwareToolRequestHandler(logger=lambda _msg: None)
    handler.bind_workspace(Path("/workspaces/rust-verification/benchmarks/ws-a"))

    read_outside = handler.handle_request(
        _request_with_args("read_file", ['{"path":"../../src/models/model_manager.py"}']),
        logger=lambda _msg: None,
    )
    write_outside = handler.handle_request(
        _request_with_args("write_file", ['{"path":"../../README.md","content":"x"}']),
        logger=lambda _msg: None,
    )

    assert read_outside.kind == ToolRequestResultKind.REJECTED_REQUEST
    assert write_outside.kind == ToolRequestResultKind.REJECTED_REQUEST


def test_state_aware_handler_allows_stage_writes_only() -> None:
    """Writable files should be constrained by pipeline stage."""
    handler = StateAwareToolRequestHandler(logger=lambda _msg: None)
    pipeline = Pipeline.load(
        "rust_code", Path("/workspaces/rust-verification/benchmarks/ws-b")
    )
    pipeline.build_passed = True
    handler.bind_pipeline(pipeline)

    tests_write = handler.handle_request(
        _request_with_args(
            "write_file",
            ['{"path":"tests/test_main.rs","content":"#[test] fn t(){ assert_eq!(1,1); }"}'],
        ),
        logger=lambda _msg: None,
    )
    src_write = handler.handle_request(
        _request_with_args("write_file", ['{"path":"src/lib.rs","content":"pub fn f(){}"}']),
        logger=lambda _msg: None,
    )
    other_write = handler.handle_request(
        _request_with_args("write_file", ['{"path":"README.md","content":"x"}']),
        logger=lambda _msg: None,
    )

    assert tests_write.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert src_write.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert other_write.kind == ToolRequestResultKind.REJECTED_REQUEST


def test_state_aware_handler_allows_lib_rs_writes_for_later_stages() -> None:
    """src/lib.rs should be writable during hax annotation/translation/lean verification."""
    handler = StateAwareToolRequestHandler(logger=lambda _msg: None)
    handler.bind_workspace(Path("/workspaces/rust-verification/benchmarks/ws-c"))

    def _stage_state(*, tests_passed_once: bool, hax_annotations_present_once: bool, hax_passed: bool):
        return SimpleNamespace(
            build_passed=True,
            tests_passed_once=tests_passed_once,
            hax_annotations_present_once=hax_annotations_present_once,
            hax_passed=hax_passed,
            lake_passed=False,
        )

    handler.bind_pipeline_state(
        _stage_state(tests_passed_once=True, hax_annotations_present_once=False, hax_passed=False)
    )
    hax_annotation_write = handler.handle_request(
        _request_with_args("write_file", ['{"path":"src/lib.rs","content":"pub fn a(){}"}']),
        logger=lambda _msg: None,
    )

    handler.bind_pipeline_state(
        _stage_state(tests_passed_once=True, hax_annotations_present_once=True, hax_passed=False)
    )
    hax_translation_write = handler.handle_request(
        _request_with_args("write_file", ['{"path":"src/lib.rs","content":"pub fn b(){}"}']),
        logger=lambda _msg: None,
    )

    handler.bind_pipeline_state(
        _stage_state(tests_passed_once=True, hax_annotations_present_once=True, hax_passed=True)
    )
    lean_verification_write = handler.handle_request(
        _request_with_args("write_file", ['{"path":"src/lib.rs","content":"pub fn c(){}"}']),
        logger=lambda _msg: None,
    )

    assert hax_annotation_write.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert hax_translation_write.kind == ToolRequestResultKind.ALLOWED_REQUEST
    assert lean_verification_write.kind == ToolRequestResultKind.ALLOWED_REQUEST


def test_model_manager_tracks_pipeline_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """ModelManager should expose the state-aware permission handler and stage detection."""

    class _FakeClientLoader:
        def __init__(self, logger):
            del logger

        def get_clients(self):
            return {}

    monkeypatch.setattr("src.models.model_manager.ClientLoader", _FakeClientLoader)

    manager = ModelManager(logger=lambda _msg: None)
    assert isinstance(manager.permission_handler, StateAwareToolRequestHandler)

    manager.set_pipeline_state(
        SimpleNamespace(
            build_passed=True,
            tests_passed_once=False,
            hax_annotations_present_once=False,
            hax_passed=False,
            lake_passed=False,
        )
    )
    assert manager.detect_pipeline_state() == "testing"


def test_model_manager_accepts_pipeline_objects(monkeypatch: pytest.MonkeyPatch) -> None:
    """ModelManager should bind the YAML-backed Pipeline object directly."""

    class _FakeClientLoader:
        def __init__(self, logger):
            del logger

        def get_clients(self):
            return {}

    monkeypatch.setattr("src.models.model_manager.ClientLoader", _FakeClientLoader)

    manager = ModelManager(logger=lambda _msg: None)
    pipeline = Pipeline.load("rust_code", Path("/workspaces/rust-verification/benchmarks/ws-d"))

    manager.set_pipeline(pipeline)
    assert manager.detect_pipeline_state() == "build"
