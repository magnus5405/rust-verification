import pytest

from src.models.tooldefs.aeneas_toolchain import aeneas_toolchain_tool, AeneasToolchainParams
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner


@pytest.mark.asyncio
async def test_aeneas_toolchain_tool(tmp_path):
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = build_mock_pipeline_handler_runtime_runner(tmp_path)

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    lib_rs = src_dir / "lib.rs"
    lib_rs.write_text("""pub fn add(a: i32, b: i32) -> i32 { a + b }
                         fn test2(x: u8) -> u8 {
                            let mut acc = 0;
                            for i in 0..x {
                                acc += i;
                            }
                            acc
                        }""", encoding="utf-8")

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

    aeneas_toolchain_res = aeneas_toolchain_tool(runtime=mock_runtime)
    a = await aeneas_toolchain_res.callable(AeneasToolchainParams())
    print(a)
    #Check if llbc is present in the workspace, if not print the contents of the workspace for debugging
    llbc_path = mock_runtime.ws / "test_aeneas_toolchain.llbc"
    assert llbc_path.exists(), f"Expected llbc file to be created in the workspace, but it does not exist.\nPath: {llbc_path}\nWorkspace contents: {list(mock_runtime.ws.iterdir())} "

    # Check that aeneas-specific output files are present

    #directory proofs/MyCrate/Code/
    assert (mock_runtime.ws / "proofs").exists(), "Expected 'proofs' directory to be created in the workspace."
    assert (mock_runtime.ws / "proofs" / "test_aeneas_toolchain").exists(), "Expected 'proofs/test_aeneas_toolchain' directory to be created in the workspace."
    assert (mock_runtime.ws / "proofs" / "test_aeneas_toolchain" / "Code").exists(), "Expected 'proofs/test_aeneas_toolchain/Code' directory to be created in the workspace."
    assert (mock_runtime.ws / "proofs" / "lean-toolchain").exists(), "Expected 'proofs/lean-toolchain' to be created in the workspace."
    assert (mock_runtime.ws / "proofs" / "test_aeneas_toolchain.lean").exists(), "Expected 'proofs/test_aeneas_toolchain.lean' to be created in the workspace."
    assert (mock_runtime.ws / "proofs" / "test_aeneas_toolchain" / "Properties" / "Basic.lean").exists(), "Expected 'proofs/test_aeneas_toolchain/Properties/Basic.lean' to be created in the workspace."
    assert (mock_runtime.ws / "proofs" / "test_aeneas_toolchain" / "Spec" / "Basic.lean").exists(), "Expected 'proofs/test_aeneas_toolchain/Spec/Basic.lean' to be created in the workspace."

    expected_files = [
        "Types.lean",
        "Funs.lean",
        "FunsExternal.lean"
    ]
    for filename in expected_files:
        file_path = mock_runtime.ws / "proofs" / "test_aeneas_toolchain" / "Code" / filename
        assert file_path.exists(), f"Expected '{filename}' to be created in 'proofs/test_aeneas_toolchain/Code', but it does not exist.\nPath: {file_path}\nWorkspace contents: {list((mock_runtime.ws / 'proofs' / 'test_aeneas_toolchain' / 'Code').iterdir())} "
