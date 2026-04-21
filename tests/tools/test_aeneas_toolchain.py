import pytest

from src.models.tooldefs.charon_cargo import charon_cargo_tool, CharonCargoParams
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner


@pytest.mark.asyncio
async def test_charon_cargo_tool(tmp_path):
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = build_mock_pipeline_handler_runtime_runner(tmp_path)

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    lib_rs = src_dir / "lib.rs"
    lib_rs.write_text("pub fn add(a: i32, b: i32) -> i32 { a + b }", encoding="utf-8")

    cargo_toml = mock_runtime.ws / "Cargo.toml"
    cargo_toml.write_text("""[package]
    name = "test_aeneas_toolchain"
    version = "0.1.0"
    edition = "2021"

    [dev-dependencies]
    proptest = "1.11.0"
    cargo-llvm-cov = "0.8.5"

    [dependencies]
    hax-lib = { git = "https://github.com/hacspec/hax", branch = "main" }""", encoding="utf-8")

    charon_toolchain_res = charon_cargo_tool(runtime=mock_runtime)
    await charon_toolchain_res.callable(CharonCargoParams())
    #Check if llbc is present in the workspace, if not print the contents of the workspace for debugging
    llbc_path = mock_runtime.ws / "test_aeneas_toolchain.llbc"
    assert llbc_path.exists(), f"Expected llbc file to be created in the workspace, but it does not exist.\nPath: {llbc_path}\nWorkspace contents: {list(mock_runtime.ws.iterdir())} "