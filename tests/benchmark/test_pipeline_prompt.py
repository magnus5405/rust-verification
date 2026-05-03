from pathlib import Path

from src.benchmark.pipeline import Pipeline


def test_pipeline_get_system_prompt_for_mock_pipeline():
    """Construct a Pipeline named `mock_pipeline` and verify get_system_prompt()."""
    pipeline = Pipeline(name="mock_pipeline", workspace_root=Path("."))
    prompt = pipeline.get_system_prompt()
    assert isinstance(prompt, str)
    # our minimal mock prompt should mention "mock" so check lowercase contains "mock"
    assert "mock" in prompt.lower()
