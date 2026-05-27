from pathlib import Path

import pytest

from src.benchmark.pipeline import Pipeline

def test_load_all_pipelines() -> None:
    """Test that all pipeline YAML files in src/benchmark/pipelines/ can be loaded."""
    # The pipelines directory is relative to the pipeline.py file
    # In the repo structure, it's src/benchmark/pipelines/
    pipelines_dir = Path("src/benchmark/pipelines")
    
    # Ensure the directory exists before proceeding
    if not pipelines_dir.is_dir():
        pytest.fail(f"Pipelines directory not found at {pipelines_dir}")

    pipeline_files = list(pipelines_dir.glob("*.yaml"))
    
    assert len(pipeline_files) > 0, "No pipeline YAML files found in src/benchmark/pipelines/"

    for pipeline_file in pipeline_files:
        # The name is the filename without the .yaml extension
        pipeline_name = pipeline_file.stem
        
        # Attempt to load the pipeline
        # We use the current directory as workspace_root for the test
        pipeline = Pipeline.load(pipeline_name, workspace_root=Path("."))
        
        # Assertions to verify the loaded pipeline is valid
        assert pipeline.name == pipeline_name 
        # Note: The YAML might have a different 'name' field than the filename.
        # But the load method uses the filename to find the file.
        
        assert len(pipeline.steps) > 0, f"Pipeline '{pipeline_name}' has no steps loaded."
        
        # Verify we can access the current step
        assert pipeline.current_step().stage_name is not None


def test_cargo_crate_aeneas_pipeline_loads_with_crate_stages() -> None:
    pipeline = Pipeline.load("cargo_crate_aeneas", workspace_root=Path("."))

    assert pipeline.name == "cargo_crate_aeneas"
    assert [step.stage_name for step in pipeline.steps] == [
        "read_crate",
        "cargo_build",
        "test_writing",
        "cargo_test",
        "aeneas_init",
        "aeneas_proof",
        "lean_verification",
        "completed",
    ]
    assert "Cargo.toml" in pipeline.current_step().prompt
    assert pipeline.steps[2].allows_write_path("tests/test_unit.rs")
