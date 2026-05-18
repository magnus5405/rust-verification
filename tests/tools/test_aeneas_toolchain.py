from pathlib import Path

import pytest

from src.benchmark.aeneas_util import aeneas_init
from src.benchmark.workspace import BenchmarkWorkspace


@pytest.mark.asyncio
async def test_aeneas_toolchain_tool(tmp_path: Path) -> None:
    workspace = BenchmarkWorkspace(tmp_path)
    ws_root = workspace.create("test_aeneas_toolchain")
    assert ws_root == tmp_path / "test_aeneas_toolchain"
    
    src_dir = ws_root / "src"
    lib_rs = src_dir / "lib.rs"
    lib_rs.write_text("""pub fn add(a: i32, b: i32) -> i32 { a + b }
                         fn test2(x: u8) -> u8 {
                            let mut acc = 0;
                            for i in 0..x {
                                acc += i;
                            }
                            acc
                        }""", encoding="utf-8")

    cargo_toml = ws_root / "Cargo.toml"
    cargo_toml.write_text("""[package]
    name = "test_aeneas_toolchain"
    version = "0.1.0"
    edition = "2021"

    [dev-dependencies]
    proptest = "1.11.0"
    cargo-llvm-cov = "0.8.5"

    [dependencies]
    hax-lib = { git = "https://github.com/hacspec/hax", branch = "main" }""", encoding="utf-8")
    
    aeneas_init_output = await aeneas_init(ws_root, lambda x: print(x))
    
    #Check if llbc is present in the workspace, if not print the contents of the workspace for debugging
    llbc_path = ws_root / "test_aeneas_toolchain.llbc"
    assert llbc_path.exists(), f"Expected llbc file to be created in the workspace, but it does not exist.\nPath: {llbc_path}\nWorkspace contents: {list(ws_root.iterdir())} \nResult: {aeneas_init_output}"

    # Check that aeneas-specific output files are present

    #directory proofs/MyCrate/Code/
    assert (ws_root / "proofs").exists(), "Expected 'proofs' directory to be created in the workspace."
    assert (ws_root / "proofs" / "test_aeneas_toolchain").exists(), "Expected 'proofs/test_aeneas_toolchain' directory to be created in the workspace."
    assert (ws_root / "proofs" / "test_aeneas_toolchain" / "Code").exists(), "Expected 'proofs/test_aeneas_toolchain/Code' directory to be created in the workspace."
    assert (ws_root / "proofs" / "lean-toolchain").exists(), "Expected 'proofs/lean-toolchain' to be created in the workspace."
    assert (ws_root / "proofs" / "test_aeneas_toolchain.lean").exists(), "Expected 'proofs/test_aeneas_toolchain.lean' to be created in the workspace."
    assert (ws_root / "proofs" / "test_aeneas_toolchain" / "Properties" / "Basic.lean").exists(), "Expected 'proofs/test_aeneas_toolchain/Properties/Basic.lean' to be created in the workspace."
    assert (ws_root / "proofs" / "test_aeneas_toolchain" / "Spec" / "Basic.lean").exists(), "Expected 'proofs/test_aeneas_toolchain/Spec/Basic.lean' to be created in the workspace."

    expected_files = [
        "Types.lean",
        "Funs.lean",
        "FunsExternal.lean"
    ]
    for filename in expected_files:
        file_path = ws_root / "proofs" / "test_aeneas_toolchain" / "Code" / filename
        assert file_path.exists(), f"Expected '{filename}' to be created in 'proofs/test_aeneas_toolchain/Code', but it does not exist.\nPath: {file_path}\nWorkspace contents: {list((ws_root / 'proofs' / 'test_aeneas_toolchain' / 'Code').iterdir())} "
