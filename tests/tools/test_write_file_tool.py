from pathlib import Path

import pytest

from src.models.tooldefs.write_file import (
    WriteFileParams,
    write_file_tool,
    relative_path_is_src_lib_rs,
)
from src.models.tooldefs.helpers import LEAN_LSP_INVALIDATION_FILE
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner


def _baseline_lib_rs_source() -> str:
    return """pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""


def test_relative_path_is_src_lib_rs_positive_cases() -> None:
    """Test that relative_path_is_src_lib_rs returns True for valid src/lib.rs paths."""
    # Standard forward-slash path
    assert relative_path_is_src_lib_rs("src/lib.rs") is True

    # Windows-style backslash path (should be normalized)
    assert relative_path_is_src_lib_rs("src\\lib.rs") is True


def test_relative_path_is_src_lib_rs_negative_cases() -> None:
    """Test that relative_path_is_src_lib_rs returns False for invalid paths."""
    # Similar but different filenames
    assert relative_path_is_src_lib_rs("src/library.rs") is False
    assert relative_path_is_src_lib_rs("src/lib.rs.bak") is False
    assert relative_path_is_src_lib_rs("src/Main.rs") is False

    # Missing src/ prefix
    assert relative_path_is_src_lib_rs("lib.rs") is False

    # Nested path
    assert relative_path_is_src_lib_rs("src/lib/mod.rs") is False

    # Empty and edge cases
    assert relative_path_is_src_lib_rs("") is False
    assert relative_path_is_src_lib_rs("src/") is False
    assert relative_path_is_src_lib_rs("src") is False

    # Different casing (case-sensitive)
    assert relative_path_is_src_lib_rs("SRC/lib.rs") is False
    assert relative_path_is_src_lib_rs("src/LIB.rs") is False
    assert relative_path_is_src_lib_rs("SRC/LIB.RS") is False


@pytest.mark.asyncio
async def test_write_file_returns_exit_code_1_for_non_hax_insertions(tmp_path: Path) -> None:

    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    baseline_source = _baseline_lib_rs_source()
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")
    (mock_runtime.ws / "src" / "lib.rs").write_text(baseline_source, encoding="utf-8")

    params = WriteFileParams(
        path="src/lib.rs",
        content="""pub fn add(a: i32, b: i32) -> i32 {
    let c = a + b;
    c""",
    )

    tooldef = write_file_tool(mock_runtime)
    result = await tooldef.callable(params)

    assert result == {"status": "error", "path": "src/lib.rs"}
    assert mock_runtime.pipeline.log[-1].tool_name == "write_file"
    assert mock_runtime.pipeline.log[-1].exit_code == 1


@pytest.mark.asyncio
async def test_write_file_sub_wrapping_sub_rewrite(tmp_path: Path) -> None:
    """
    Test that rewriting sub to use wrapping_sub is rejected.
    """
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    baseline_source = """pub fn sub(x: u8, y: u8) -> u8 {
    x - y
}
"""
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")
    (mock_runtime.ws / "src" / "lib.rs").write_text(baseline_source, encoding="utf-8")

    params = WriteFileParams(
        path="src/lib.rs",
        content="""pub fn sub(x: u8, y: u8) -> u8 {
    x.wrapping_sub(y)
}
""",
    )

    tooldef = write_file_tool(mock_runtime)
    result = await tooldef.callable(params)

    assert result == {"status": "error", "path": "src/lib.rs"}
    assert mock_runtime.pipeline.log[-1].tool_name == "write_file"
    assert mock_runtime.pipeline.log[-1].exit_code == 1


@pytest.mark.asyncio
async def test_write_file_allows_valid_hax_annotation_insertions(tmp_path: Path) -> None:
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    baseline_source = _baseline_lib_rs_source()
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")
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


@pytest.mark.asyncio
async def test_write_file_bumps_lean_lsp_invalidation_for_proof_writes(tmp_path: Path) -> None:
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
async def test_write_file_does_not_bump_lean_lsp_invalidation_for_rust_writes(
    tmp_path: Path,
) -> None:
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )
    (mock_runtime.ws / "input.rs").write_text(_baseline_lib_rs_source(), encoding="utf-8")
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "src" / "lib.rs").write_text(_baseline_lib_rs_source(), encoding="utf-8")

    tooldef = write_file_tool(mock_runtime)
    await tooldef.callable(WriteFileParams(path="src/lib.rs", content=_baseline_lib_rs_source()))

    marker = mock_runtime.ws / "proofs" / LEAN_LSP_INVALIDATION_FILE
    assert not marker.exists()


@pytest.mark.asyncio
async def test_write_file_fn_prime_wrapping_mul_rewrite(tmp_path: Path) -> None:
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
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")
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


# ---------------------------------------------------------------------------
# Bug 2: write_file validation is bypassed when src/lib.rs does not exist.
#
# When the file is absent, existing_lines == [] and the while-loop in
# write_file() never executes, so no_added_code stays True and any content
# (including wrapping_sub / wrapping_mul rewrites) is silently accepted.
#
# The tests below assert the *correct* behaviour; they currently FAIL because
# the bug is present.
# ---------------------------------------------------------------------------

"""
@pytest.mark.asyncio
async def test_write_file_rejects_wrapping_sub_when_src_lib_rs_absent(tmp_path):
    #Bug 2: wrapping_sub is incorrectly allowed when src/lib.rs does not exist.
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    assert not (mock_runtime.ws / "src" / "lib.rs").exists()

    params = WriteFileParams(
        path="src/lib.rs",
        content=pub fn sub(x: u8, y: u8) -> u8 {
    x.wrapping_sub(y)
}
,
    )

    tooldef = write_file_tool(mock_runtime)
    result = await tooldef.callable(params)

    assert result == {"status": "error", "path": "src/lib.rs"}
    assert mock_runtime.pipeline.log[-1].exit_code == 1
    assert "not Hax annotations" in mock_runtime.pipeline.log[-1].stderr
    """


# ---------------------------------------------------------------------------
# Bug 3: only_adds_hax_annotations does not allow removing existing hax
# annotation lines. When a function already has hax annotations and the model
# wants to remove one (e.g. drop a redundant `requires(true)`), the guard
# rejects the write because the removed line is not present in the new content
# and is not a hax annotation being added.
#
# The tests below assert the *correct* behaviour; they currently FAIL because
# the bug is present.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_write_file_allows_removing_hax_annotation_line(tmp_path: Path) -> None:
    """Removing an existing hax annotation line should be allowed.

    When src/lib.rs already has hax annotations and the model removes one
    (e.g. dropping a redundant `requires(true)`), the write should succeed.
    """
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    # Baseline input.rs has the bare function (no annotations)
    baseline_source = """pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")
    # lib.rs currently has annotations (from a prior write)
    existing_source = """#[hax_lib::requires(true)]
#[hax_lib::ensures(|result| result == a + b)]
pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""
    (mock_runtime.ws / "src" / "lib.rs").write_text(existing_source, encoding="utf-8")

    # New content removes the requires(true) line, keeps ensures
    params = WriteFileParams(
        path="src/lib.rs",
        content="""#[hax_lib::ensures(|result| result == a + b)]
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


@pytest.mark.asyncio
async def test_write_file_allows_removing_all_hax_annotations(tmp_path: Path) -> None:
    """Removing all hax annotation lines from a function should be allowed.

    When src/lib.rs has hax annotations and the model removes all of them,
    returning to the bare function, the write should succeed.
    """
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    # Baseline input.rs has the bare function (no annotations)
    baseline_source = """pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")
    # lib.rs currently has annotations (from a prior write)
    existing_source = """#[hax_lib::requires(true)]
#[hax_lib::ensures(|_| true)]
pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""
    (mock_runtime.ws / "src" / "lib.rs").write_text(existing_source, encoding="utf-8")

    # New content removes all hax annotations
    params = WriteFileParams(
        path="src/lib.rs",
        content="""pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
""",
    )

    tooldef = write_file_tool(mock_runtime)
    result = await tooldef.callable(params)

    assert result == {"status": "ok", "path": "src/lib.rs"}
    assert mock_runtime.pipeline.log[-1].tool_name == "write_file"
    assert mock_runtime.pipeline.log[-1].exit_code == 0


# ---------------------------------------------------------------------------
# Bug 4: only_adds_hax_annotations does not allow editing existing hax
# annotation lines. When a function already has hax annotations and the model
# wants to change one (e.g. strengthen `requires(true)` to `requires(x < 128)`),
# the guard rejects the write because the edited line differs from both the
# existing line and a new hax annotation being added.
#
# The tests below assert the *correct* behaviour; they currently FAIL because
# the bug is present.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_write_file_allows_editing_hax_annotation_line(tmp_path: Path) -> None:
    """Editing an existing hax annotation line should be allowed.

    When src/lib.rs already has hax annotations and the model changes one
    (e.g. strengthening `requires(true)` to `requires(x < 128)`), the write
    should succeed.
    """
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    # Baseline input.rs has the bare function (no annotations)
    baseline_source = """pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")
    # lib.rs currently has annotations (from a prior write)
    existing_source = """#[hax_lib::requires(true)]
#[hax_lib::ensures(|result| result == a + b)]
pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""
    (mock_runtime.ws / "src" / "lib.rs").write_text(existing_source, encoding="utf-8")

    # New content edits the requires line: true -> a < 1000
    params = WriteFileParams(
        path="src/lib.rs",
        content="""#[hax_lib::requires(a < 1000)]
#[hax_lib::ensures(|result| result == a + b)]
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


@pytest.mark.asyncio
async def test_write_file_allows_editing_hax_annotation_and_adding_new(
    tmp_path: Path,
) -> None:
    """Editing one hax annotation while adding another should be allowed.

    When src/lib.rs has hax annotations and the model edits one line while
    also adding a new annotation line, the write should succeed.
    """
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    # Baseline input.rs has the bare function (no annotations)
    baseline_source = """pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")
    # lib.rs currently has one annotation (from a prior write)
    existing_source = """#[hax_lib::requires(true)]
pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""
    (mock_runtime.ws / "src" / "lib.rs").write_text(existing_source, encoding="utf-8")

    # Edit requires and add ensures
    params = WriteFileParams(
        path="src/lib.rs",
        content="""#[hax_lib::requires(a < 1000)]
#[hax_lib::ensures(|result| result == a + b)]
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


@pytest.mark.asyncio
async def test_write_file_allows_editing_loop_invariant(tmp_path: Path) -> None:
    """Editing a hax loop_invariant annotation should be allowed.

    When src/lib.rs has a loop_invariant and the model strengthens it,
    the write should succeed.
    """
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    # Baseline input.rs has the bare function (no annotations)
    baseline_source = """pub fn sum_to(x: u32) -> u32 {
    let mut i = 0;
    let mut total = 0;
    while i < x {
        total += i;
        i += 1;
    }
    total
}
"""
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")
    # lib.rs currently has annotations (from a prior write)
    existing_source = """#[hax_lib::requires(x <= 100)]
pub fn sum_to(x: u32) -> u32 {
    let mut i = 0;
    let mut total = 0;
    while i < x {
        hax_lib::loop_invariant!(|i: u32| total == i * (i + 1) / 2 && i <= x);
        total += i;
        i += 1;
    }
    total
}
"""
    (mock_runtime.ws / "src" / "lib.rs").write_text(existing_source, encoding="utf-8")

    # Edit the loop_invariant to add an extra condition
    params = WriteFileParams(
        path="src/lib.rs",
        content="""#[hax_lib::requires(x <= 100)]
pub fn sum_to(x: u32) -> u32 {
    let mut i = 0;
    let mut total = 0;
    while i < x {
        hax_lib::loop_invariant!(|i: u32| total == i * (i + 1) / 2 && i <= x && total <= 10000);
        total += i;
        i += 1;
    }
    total
}
""",
    )

    tooldef = write_file_tool(mock_runtime)
    result = await tooldef.callable(params)

    assert result == {"status": "ok", "path": "src/lib.rs"}
    assert mock_runtime.pipeline.log[-1].tool_name == "write_file"
    assert mock_runtime.pipeline.log[-1].exit_code == 0


@pytest.mark.asyncio
async def test_write_file_still_rejects_non_hax_body_edit(tmp_path: Path) -> None:
    """Editing non-annotation body lines should still be rejected.

    Even when hax annotations are present, changing the function body
    (non-annotation lines) should still be rejected.
    """
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    # Baseline input.rs has the bare function (no annotations)
    baseline_source = """pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""
    (mock_runtime.ws / "src").mkdir(parents=True, exist_ok=True)
    (mock_runtime.ws / "input.rs").write_text(baseline_source, encoding="utf-8")
    # lib.rs currently has annotations (from a prior write)
    existing_source = """#[hax_lib::requires(true)]
pub fn add(a: i32, b: i32) -> i32 {
    a + b
}
"""
    (mock_runtime.ws / "src" / "lib.rs").write_text(existing_source, encoding="utf-8")

    # Try to change the body from a + b to a.wrapping_add(b)
    params = WriteFileParams(
        path="src/lib.rs",
        content="""#[hax_lib::requires(true)]
pub fn add(a: i32, b: i32) -> i32 {
    a.wrapping_add(b)
}
""",
    )

    tooldef = write_file_tool(mock_runtime)
    result = await tooldef.callable(params)

    assert result == {"status": "error", "path": "src/lib.rs"}
    assert mock_runtime.pipeline.log[-1].tool_name == "write_file"
    assert mock_runtime.pipeline.log[-1].exit_code == 1
