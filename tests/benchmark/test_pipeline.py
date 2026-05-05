"""Tests for pipeline YAML loading."""

from __future__ import annotations

from pathlib import Path

from src.benchmark.pipeline import Pipeline


def test_from_yaml_loads_mock_pipeline_definition(tmp_path: Path) -> None:
    """from_yaml should construct a Pipeline from the mock YAML definition."""

    pipeline = Pipeline.load("mock_pipeline", workspace_root=tmp_path)

    assert pipeline.name == "mock_pipeline"
    assert pipeline.workspace_root == tmp_path.resolve()
    assert [step.stage_name for step in pipeline.steps] == ["prepare", "verify"]
    assert [step.title for step in pipeline.steps] == ["Prepare workspace", "Verify output"]
    assert pipeline.steps[0].prompt == "Mock Stage 1"
    assert set(pipeline.steps[0].tools) == {"view", "write_file"}
    assert set(pipeline.steps[0].allowed_paths) == {"src/"}
    assert set(pipeline.steps[0].allowed_files) == {"Cargo.toml", "src/lib.rs"}
    assert pipeline.steps[1].prompt == "Mock Stage 2"
    assert set(pipeline.steps[1].tools) == {"write_file", "cargo_build"}
    assert set(pipeline.steps[1].skills) == {"subagent_write_rust_tests"}
    assert set(pipeline.steps[1].allowed_paths) == {"tests/"}


def test_rust_code_read_file_auto_advances_and_redundant_advance_noops(
    tmp_path: Path,
) -> None:
    pipeline = Pipeline.load("rust_code_aeneas", workspace_root=tmp_path)

    assert pipeline.current_stage_name() == "read_code"

    outcome = pipeline.record("read_file", 0, "pub fn f() {}", "")

    assert outcome.advanced is True
    assert outcome.next_stage == "cargo_build"
    assert outcome.reason == "goal_completed_advanced"
    assert pipeline.current_stage_name() == "cargo_build"

    stale_advance = pipeline.record("advance_to_next_task", 0, "", "")

    assert stale_advance.advanced is False
    assert stale_advance.reason == "already_advanced_by_goal"
    assert pipeline.current_stage_name() == "cargo_build"


def test_goal_tool_auto_advances_and_reports_next_stage(tmp_path: Path) -> None:
    pipeline = Pipeline.load("rust_code_aeneas", workspace_root=tmp_path)
    pipeline.active_step = 1
    pipeline.current_stage_passed = False

    outcome = pipeline.record("cargo_build", 0, "", "")

    assert outcome.advanced is True
    assert outcome.next_stage == "test_writing"
    assert outcome.reason == "goal_completed_advanced"
    assert pipeline.current_stage_name() == "test_writing"
    assert pipeline.build_passed is True


def test_native_test_subagents_advance_after_unit_and_property_complete(
    tmp_path: Path,
) -> None:
    pipeline = Pipeline.load("rust_code_aeneas", workspace_root=tmp_path)
    pipeline.active_step = 2
    pipeline.current_stage_passed = True

    unit = pipeline.record("subagent_write_rust_tests", 0, "tests/test_unit.rs", "")
    prop = pipeline.record("subagent_write_rust_property_tests", 0, "tests/test_prop.rs", "")

    assert unit.advanced is False
    assert prop.advanced is True
    assert prop.reason == "implicit_stage_completed_advanced"
    assert pipeline.current_stage_name() == "cargo_test"
