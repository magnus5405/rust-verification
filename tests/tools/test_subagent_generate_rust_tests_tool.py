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
async def test_subagent_generate_rust_tests_includes_entire_src_tree(
    tmp_path: Path,
) -> None:
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )
    prompts: list[tuple[str, str]] = []

    async def _recording_specialist_runner(name: str, prompt: str) -> dict[str, str | None]:
        prompts.append((name, prompt))
        return {"content": "```rust\n// Rust test code\n```", "error": None}

    mock_runtime.specialist_runner = _recording_specialist_runner

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text("pub mod ops;\n", encoding="utf-8")
    (src_dir / "ops.rs").write_text(
        "pub fn add(a: i32, b: i32) -> i32 { a + b }\n",
        encoding="utf-8",
    )
    nested_dir = src_dir / "nested"
    nested_dir.mkdir()
    (nested_dir / "more.rs").write_text(
        "pub fn double(x: i32) -> i32 { x * 2 }\n",
        encoding="utf-8",
    )

    tooldef = subagent_generate_rust_tests(mock_runtime)
    result = await tooldef.callable(
        SubagentGenerateRustTestsParams(
            unit_tests_path="tests/test_unit.rs",
            prop_tests_path="tests/test_prop.rs",
        )
    )

    assert result["exit_code"] == 0
    assert {name for name, _prompt in prompts} == {
        "rust-test-writer",
        "rust-property-test-writer",
    }
    for _name, prompt in prompts:
        assert "File: src/lib.rs" in prompt
        assert "File: src/ops.rs" in prompt
        assert "File: src/nested/more.rs" in prompt
        assert "pub fn double" in prompt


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
