import pytest

from src.models.tooldefs.write_file import WriteFileParams, write_file_tool
from src.models.tooldefs.helpers import LEAN_LSP_INVALIDATION_FILE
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
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "src" / "lib.rs").write_text(baseline_source, encoding="utf-8")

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

    assert result == {"status": "error", "path": "src/lib.rs"}
    assert mock_runtime.pipeline.log[-1].tool_name == "write_file"
    assert mock_runtime.pipeline.log[-1].exit_code == 1
    assert "not Hax annotations" in mock_runtime.pipeline.log[-1].stderr


@pytest.mark.asyncio
async def test_write_file_allows_valid_hax_annotation_insertions(tmp_path):
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    baseline_source = _baseline_lib_rs_source()
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "src" / "lib.rs").write_text(baseline_source, encoding="utf-8")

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
async def test_write_file_bumps_lean_lsp_invalidation_for_proof_writes(tmp_path):
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    tooldef = write_file_tool(mock_runtime)
    result = await tooldef.callable(
        WriteFileParams(path="proofs/Foo/Spec.lean", content="def x := 1\n")
    )

    marker = mock_runtime.ws / "proofs" / LEAN_LSP_INVALIDATION_FILE
    assert result == {"status": "ok", "path": "proofs/Foo/Spec.lean"}
    assert marker.is_file()
    assert "proofs/Foo/Spec.lean" in marker.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_write_file_does_not_bump_lean_lsp_invalidation_for_rust_writes(tmp_path):
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )
    (mock_runtime.ws / "input.rs").write_text(_baseline_lib_rs_source(), encoding="utf-8")

    tooldef = write_file_tool(mock_runtime)
    await tooldef.callable(WriteFileParams(path="src/lib.rs", content=_baseline_lib_rs_source()))

    marker = mock_runtime.ws / "proofs" / LEAN_LSP_INVALIDATION_FILE
    assert not marker.exists()


@pytest.mark.asyncio
async def test_write_file_fn_prime_wrapping_mul_rewrite(tmp_path):
    """
    Test attempting to rewrite fn_prime to use wrapping_mul instead of simple multiplication.
    This test should fail as the implementation is currently not working.
    """
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    baseline_source = """pub fn fn_prime(x: u8) -> u8 {
    2 * x
}
"""
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "src" / "lib.rs").write_text(baseline_source, encoding="utf-8")

    params = WriteFileParams(
        path="src/lib.rs",
        content="""pub fn fn_prime(x: u8) -> u8 {
    2u8.wrapping_mul(x)
}
""",
    )

    tooldef = write_file_tool(mock_runtime)
    result = await tooldef.callable(params)

    assert result == {"status": "error", "path": "src/lib.rs"}
    assert mock_runtime.pipeline.log[-1].tool_name == "write_file"
    # The test expects failure because the implementation is not working
    assert mock_runtime.pipeline.log[-1].exit_code == 1
    # Should report that this is not a valid Hax annotation
    assert "not Hax annotations" in mock_runtime.pipeline.log[-1].stderr
