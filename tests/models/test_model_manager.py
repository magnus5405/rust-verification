"""Tests for model manager permission handling."""

from types import SimpleNamespace

import pytest

from src.models.model_interface import ToolRequest, ToolRequestResultKind
from src.models.model_manager import ModelManager, StateAwareToolRequestHandler


def _request(tool_name: str) -> ToolRequest:
    return ToolRequest(name=tool_name, tool_call_id="call-1")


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
