"""Tests for pipeline YAML loading."""

from __future__ import annotations

from pathlib import Path

from src.benchmark.pipeline import Pipeline


def test_from_yaml_loads_mock_pipeline_definition(tmp_path: Path) -> None:
    """from_yaml should construct a Pipeline from the mock YAML definition."""
    definition_path = (
        Path(__file__).resolve().parents[2] / "src" / "benchmark" / "pipelines" / "mock_pipeline.yaml"
    )

    pipeline = Pipeline.from_yaml(definition_path, workspace_root=tmp_path)

    assert pipeline.name == "mock_pipeline"
    assert pipeline.workspace_root == tmp_path.resolve()
    assert [step.stage_name for step in pipeline.steps] == ["prepare", "verify"]
    assert [step.title for step in pipeline.steps] == ["Prepare workspace", "Verify output"]
    assert pipeline.steps[0].prompts == ("Read the input file.",)
    assert pipeline.steps[0].tools == ("view", "write_file")
    assert pipeline.steps[0].allowed_paths == ("src/",)
    assert pipeline.steps[0].allowed_files == ("Cargo.toml", "src/lib.rs",)
    assert pipeline.steps[1].prompts == ("Generate a result summary.",)
    assert pipeline.steps[1].tools == ("write_file", "cargo_build",)
    assert pipeline.steps[1].skills == ("subagent_write_rust_tests",)
    assert pipeline.steps[1].allowed_paths == ("tests/",)
