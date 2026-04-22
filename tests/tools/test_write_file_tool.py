import pytest

from src.models.tooldefs.write_file import WriteFileParams, write_file_tool
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner


def _baseline_lib_rs_source() -> str:
    return """pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""


@pytest.mark.asyncio
async def test_write_file_returns_exit_code_1_for_non_hax_insertions(tmp_path):
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    baseline_source = _baseline_lib_rs_source()
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")

    params = WriteFileParams(
        path="src/lib.rs",
        content="""pub fn add(a: i32, b: i32) -> i32 {
    let c = a + b;
    c
}
""",
    )

    tooldef = write_file_tool(mock_runtime)
    result = await tooldef.callable(params)

    assert result == {"status": "ok", "path": "src/lib.rs"}
    assert mock_runtime.pipeline.log[-1].tool_name == "write_file"
    assert mock_runtime.pipeline.log[-1].exit_code == 1
    assert "not Hax annotations" in mock_runtime.pipeline.log[-1].stderr


@pytest.mark.asyncio
async def test_write_file_allows_valid_hax_annotation_insertions(tmp_path):
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    baseline_source = _baseline_lib_rs_source()
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")

    params = WriteFileParams(
        path="src/lib.rs",
        content="""#[hax_lib::requires(true)]
#[hax_lib::ensures(|_| true)]
pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
""",
    )

    tooldef = write_file_tool(mock_runtime)
    result = await tooldef.callable(params)

    assert result == {"status": "ok", "path": "src/lib.rs"}
    assert mock_runtime.pipeline.log[-1].tool_name == "write_file"
    assert mock_runtime.pipeline.log[-1].exit_code == 0
    assert mock_runtime.pipeline.log[-1].stderr == ""


@pytest.mark.asyncio
async def test_write_file_rejects_rust_code_line_insertions_inside_function(tmp_path):
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    baseline_source = _baseline_lib_rs_source()
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")

    params = WriteFileParams(
        path="src/lib.rs",
        content="""pub fn add(a: i32, b: i32) -> i32 {
    let mut sum = a + b;
    sum = sum + 1;
    sum
}
""",
    )

    tooldef = write_file_tool(mock_runtime)
    result = await tooldef.callable(params)

    assert result == {"status": "ok", "path": "src/lib.rs"}
    assert mock_runtime.pipeline.log[-1].tool_name == "write_file"
    assert mock_runtime.pipeline.log[-1].exit_code == 1
    assert "not Hax annotations" in mock_runtime.pipeline.log[-1].stderr
