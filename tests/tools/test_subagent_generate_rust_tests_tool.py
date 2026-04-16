from pathlib import Path

from src.benchmark.pipeline import Pipeline
from src.models.model_interface import ToolRequestHandler
from src.models.model_manager import ModelManager
from src.models.tooldefs.helpers import SpecialistRunner
from src.models.tooldefs.subagent_write_rust_tests import subagent_generate_rust_tests_tool, SubagentGenerateRustTestsParams
from src.models.tools import ToolRuntime
from tests.utils.test_helpers import AutoAllowToolRequestHandler, build_mock_pipeline_handler_runtime_runner


def test_subagent_generate_rust_tests_tool(tmp_path):
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = build_mock_pipeline_handler_runtime_runner(tmp_path)

    params = SubagentGenerateRustTestsParams(
        unit_test_paths=["tests/test_unit.rs"],
        prop_test_paths=["tests/test_prop.rs"],
    )
    tooldef = subagent_generate_rust_tests_tool(mock_runtime) 
    result = tooldef.callable(params)
    assert isinstance(result, dict)

    #Check that the files have been created with the correct content
    for path in params.unit_test_paths + params.prop_test_paths:
        file_path = mock_runtime.ws / path
        assert file_path.exists(), f"Expected file {file_path} to be created."
        content = file_path.read_text()
        assert "// Rust test code" in content, f"Expected Rust test code in {file_path}."