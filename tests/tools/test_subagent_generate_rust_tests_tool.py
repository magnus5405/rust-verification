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

    # Check that the files have been created with the correct content
    for path in [params.unit_tests_path, params.prop_tests_path]:
        file_path = mock_runtime.ws / path
        assert file_path.exists(), f"Expected file {file_path} to be created."
        content = file_path.read_text(encoding="utf-8")
        assert (
            "// Rust test code" in content
        ), f"Expected Rust test code in {file_path}. file content: {content}"
        assert "```" not in content


@pytest.mark.asyncio
async def test_subagent_generate_rust_tests_fails_when_specialist_returns_no_code(
    tmp_path: Path,
) -> None:
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    async def _empty_specialist_runner(_name: str, _prompt: str) -> dict[str, str | None]:
        return {"content": "", "error": None}

    mock_runtime.specialist_runner = _empty_specialist_runner
    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text(
        "pub fn add(a: i32, b: i32) -> i32 { a + b }",
        encoding="utf-8",
    )

    tooldef = subagent_generate_rust_tests(mock_runtime)
    result = await tooldef.callable(
        SubagentGenerateRustTestsParams(
            unit_tests_path="tests/test_unit.rs",
            prop_tests_path="tests/test_prop.rs",
        )
    )

    assert result["exit_code"] == -1
    assert "no usable Rust unit test code" in str(result["error"])
    assert not (mock_runtime.ws / "tests" / "test_unit.rs").exists()


@pytest.mark.asyncio
async def test_subagent_generate_rust_tests_blocks_when_files_already_exist(
    tmp_path: Path,
) -> None:
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text(
        "pub fn add(a: i32, b: i32) -> i32 { a + b }",
        encoding="utf-8",
    )

    # Pre-create the unit test file so the guard triggers.
    tests_dir = mock_runtime.ws / "tests"
    tests_dir.mkdir(parents=True)
    (tests_dir / "test_unit.rs").write_text("// pre-existing unit tests", encoding="utf-8")

    tooldef = subagent_generate_rust_tests(mock_runtime)
    result = await tooldef.callable(
        SubagentGenerateRustTestsParams(
            unit_tests_path="tests/test_unit.rs",
            prop_tests_path="tests/test_prop.rs",
        )
    )

    assert result["exit_code"] == 1
    assert "BLOCKED" in str(result["error"])
    assert "test_unit.rs" in str(result["error"])
    # The prop test file should not have been created either.
    assert not (tests_dir / "test_prop.rs").exists()
