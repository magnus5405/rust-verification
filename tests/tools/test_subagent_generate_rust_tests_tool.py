
from pathlib import Path

import pytest

from src.models.tooldefs.subagent_write_rust_tests import (
    SubagentGenerateRustTestsParams,
    subagent_generate_rust_tests,
)
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner


@pytest.mark.asyncio
async def test_subagent_generate_rust_tests(tmp_path: Path) -> None:
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    params = SubagentGenerateRustTestsParams(
        unit_tests_path="tests/test_unit.rs",
        prop_tests_path="tests/test_prop.rs",
    )

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    lib_rs = src_dir / "lib.rs"
    lib_rs.write_text("pub fn add(a: i32, b: i32) -> i32 { a + b }", encoding="utf-8")

    tooldef = subagent_generate_rust_tests(mock_runtime)
    result = await tooldef.callable(params)


    assert isinstance(result, dict)

    #Check that the files have been created with the correct content
    for path in [params.unit_tests_path, params.prop_tests_path]:
        file_path = mock_runtime.ws / path
        assert file_path.exists(), f"Expected file {file_path} to be created."
        content = file_path.read_text(encoding="utf-8")
        assert "// Rust test code" in content, f"Expected Rust test code in {file_path}. file content: {content}"