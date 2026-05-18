from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any

from pydantic import BaseModel, Field

from src.models.tooldefs.helpers import (
    add_pipeline_notification,
    cargo_crate_name,
    safe_resolve,
)
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime

_RUST_CODE_FENCE_RE = re.compile(
    r"```(?:rust|rs)?\s*\n(?P<code>.*?)```",
    flags=re.IGNORECASE | re.DOTALL,
)


class SubagentWriteRustTestsParams(BaseModel):
    """Parameters for the specialist Rust test-writing subagent."""

    tests_path: str = Field(
        default="tests/test_unit.rs",
        description="Relative path where generated Rust unit tests will be written",
    )


class SubagentGenerateRustTestsParams(BaseModel):
    """Parameters for parallel generation of unit and property test suites."""

    unit_tests_path: str = Field(
        default="tests/test_unit.rs",
        description="Relative path where generated Rust unit tests will be written",
    )
    prop_tests_path: str = Field(
        default="tests/test_prop.rs",
        description="Relative path where generated Rust property tests will be written",
    )


class SubagentWriteRustPropertyTestsParams(BaseModel):
    """Parameters for the specialist Rust property-test-writing subagent."""

    tests_path: str = Field(
        default="tests/test_prop.rs",
        description="Relative path where generated Rust property tests will be written",
    )


def _extract_rust_test_code(content: str) -> str:
    text = content.strip()
    if not text or text.lower() == "none":
        return ""

    fenced_blocks = [match.group("code").strip() for match in _RUST_CODE_FENCE_RE.finditer(text)]
    if fenced_blocks:
        for block in fenced_blocks:
            if "#[test]" in block or "proptest!" in block or "use " in block:
                text = block
                break
        else:
            text = fenced_blocks[0]

    return f"{text.rstrip()}\n" if text.strip() else ""


def _format_src_tree_for_specialist(workspace: Any) -> str:
    src_root = workspace / "src"
    source_sections: list[str] = []
    for path in sorted(src_root.rglob("*")):
        if not path.is_file():
            continue
        relative_path = path.relative_to(workspace).as_posix()
        source = path.read_text(encoding="utf-8", errors="replace")
        source_sections.append(f"File: {relative_path}\n```rust\n{source}\n```")
    return "\n\n".join(source_sections)


async def subagent_write_rust_property_tests_fn(
    runtime: ToolRuntime,
    params: SubagentWriteRustPropertyTestsParams,
) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        result = await _run_subagent_write_rust_property_tests(runtime, params)
        outcome = runtime.record(
            tool_name="subagent_write_rust_property_tests",
            exit_code=int(result.get("exit_code", -1)),
            stdout=str(result.get("path", "")),
            stderr=str(result.get("error", "")),
            duration_seconds=time.monotonic() - t0,
        )
        return add_pipeline_notification(result, outcome)
    finally:
        if runtime.metrics is not None:
            runtime.metrics.add_generate_tests_time(time.monotonic() - t0)


async def subagent_write_rust_tests_fn(
    runtime: ToolRuntime, params: SubagentWriteRustTestsParams
) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        result = await _run_subagent_write_rust_tests(runtime, params)
        outcome = runtime.record(
            tool_name="subagent_write_rust_tests",
            exit_code=int(result.get("exit_code", -1)),
            stdout=str(result.get("path", "")),
            stderr=str(result.get("error", "")),
            duration_seconds=time.monotonic() - t0,
        )
        return add_pipeline_notification(result, outcome)
    finally:
        if runtime.metrics is not None:
            runtime.metrics.add_generate_tests_time(time.monotonic() - t0)


async def _run_subagent_write_rust_tests(
    runtime: ToolRuntime,
    params: SubagentWriteRustTestsParams,
) -> dict[str, Any]:
    runtime.logger(f"Starting Rust unit test generation subagent (target={params.tests_path})...")
    lib_rs = runtime.ws / "src" / "lib.rs"
    if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
        runtime.logger("Rust unit test generation blocked: src/lib.rs missing or empty.")
        return {
            "exit_code": -1,
            "error": (
                "BLOCKED: src/lib.rs is missing or empty. "
                "Write source code to src/lib.rs before invoking the test subagent."
            ),
        }

    tests_target = safe_resolve(runtime.ws, params.tests_path)
    tests_target.parent.mkdir(parents=True, exist_ok=True)
    crate_source = _format_src_tree_for_specialist(runtime.ws)
    crate_name = cargo_crate_name(runtime.ws)
    runtime.logger(f"Resolved crate name for unit tests: {crate_name}")
    tests_content = ""
    if runtime.specialist_runner is not None:
        specialist_prompt = (
            "Read the complete Rust crate source under src/ and generate compile-safe tests for tests/test_unit.rs.\n"
            "Return ONLY Rust test code (no explanation).\n"
            "The tests should contain valid Rust comments specifying that they were generated by the specialist subagent."
            "Requirements:\n"
            f"- Import the library under test with `use {crate_name}::*;` (integration tests link the crate).\n"
            '- Do NOT use `#[path = ...] mod ...` or `include!("../src/lib.rs")` — that duplicates '
            "the source and breaks `cargo llvm-cov` (0% coverage on src/lib.rs).\n"
            "- No smoke tests\n"
            "- Prefer assert_eq semantic checks\n"
            "- Include deterministic checks\n"
            "- At least 2 good tests when functions exist\n\n"
            f"Crate source files:\n{crate_source}"
        )
        try:
            runtime.logger("Invoking specialist runner: rust-test-writer")
            specialist_result = await runtime.specialist_runner(
                "rust-test-writer", specialist_prompt
            )
            specialist_error = specialist_result.get("error")
            if specialist_error:
                runtime.logger(
                    f"Specialist runner rust-test-writer returned error: {specialist_error}"
                )
            else:
                tests_content = _extract_rust_test_code(str(specialist_result.get("content") or ""))
            runtime.logger(
                f"Specialist runner rust-test-writer completed (chars={len(tests_content)})"
            )
        except Exception as exc:
            runtime.logger(f"Specialist runner rust-test-writer failed: {exc!r}")
            tests_content = ""
    else:
        runtime.logger("Specialist runner unavailable for unit test generation.")

    if not tests_content.strip():
        message = "Specialist runner returned no usable Rust unit test code."
        runtime.logger(message)
        return {
            "exit_code": -1,
            "error": message,
            "subagent": "Rust Test Writer",
            "path": str(tests_target.relative_to(runtime.ws)),
        }

    tests_target.write_text(tests_content, encoding="utf-8")
    runtime.logger(
        "Finished Rust unit test generation "
        f"(path={tests_target.relative_to(runtime.ws)}, generated_tests={tests_content.count('#[test]')})"
    )

    return {
        "exit_code": 0,
        "status": "ok",
        "subagent": "Rust Test Writer",
        "path": str(tests_target.relative_to(runtime.ws)),
        "generated_tests": tests_content.count("#[test]"),
    }


async def _run_subagent_write_rust_property_tests(
    runtime: ToolRuntime,
    params: SubagentWriteRustPropertyTestsParams,
) -> dict[str, Any]:
    runtime.logger(
        f"Starting Rust property test generation subagent (target={params.tests_path})..."
    )
    lib_rs = runtime.ws / "src" / "lib.rs"
    if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
        runtime.logger("Rust property test generation blocked: src/lib.rs missing or empty.")
        return {
            "exit_code": -1,
            "error": (
                "BLOCKED: src/lib.rs is missing or empty. "
                "Write source code to src/lib.rs before invoking the property-test subagent."
            ),
        }

    tests_target = safe_resolve(runtime.ws, params.tests_path)
    tests_target.parent.mkdir(parents=True, exist_ok=True)
    crate_source = _format_src_tree_for_specialist(runtime.ws)
    crate_name = cargo_crate_name(runtime.ws)
    runtime.logger(f"Resolved crate name for property tests: {crate_name}")
    tests_content = ""
    if runtime.specialist_runner is not None:
        specialist_prompt = (
            "Read the complete Rust crate source under src/ and generate compile-safe property tests for "
            "tests/test_prop.rs.\n"
            "Return ONLY Rust test code (no explanation).\n"
            "The tests should contain valid Rust comments specifying that they were generated by the specialist subagent."
            "Requirements:\n"
            f"- Import the library with `use {crate_name}::*;` after `use proptest::prelude::*;`.\n"
            '- Do NOT use `#[path = ...] mod ...` or `include!("../src/lib.rs")` — that duplicates '
            "the source and breaks `cargo llvm-cov` (0% coverage on src/lib.rs).\n"
            "- Use proptest::prelude::*\n"
            "- Include meaningful invariants\n"
            "- Prefer prop_assert_eq!/prop_assert! checks\n"
            "- At least 2 good property tests when functions exist\n\n"
            f"Crate source files:\n{crate_source}"
        )
        try:
            runtime.logger("Invoking specialist runner: rust-property-test-writer")
            specialist_result = await runtime.specialist_runner(
                "rust-property-test-writer", specialist_prompt
            )
            specialist_error = specialist_result.get("error")
            if specialist_error:
                runtime.logger(
                    "Specialist runner rust-property-test-writer returned error: "
                    f"{specialist_error}"
                )
            else:
                tests_content = _extract_rust_test_code(str(specialist_result.get("content") or ""))
            runtime.logger(
                "Specialist runner rust-property-test-writer completed "
                f"(chars={len(tests_content)})"
            )
        except Exception as exc:
            runtime.logger(f"Specialist runner rust-property-test-writer failed: {exc!r}")
            tests_content = ""
    else:
        runtime.logger("Specialist runner unavailable for property test generation.")

    if not tests_content.strip():
        message = "Specialist runner returned no usable Rust property test code."
        runtime.logger(message)
        return {
            "exit_code": -1,
            "error": message,
            "subagent": "Rust Property Test Writer",
            "path": str(tests_target.relative_to(runtime.ws)),
        }

    tests_target.write_text(tests_content, encoding="utf-8")
    runtime.logger(
        "Finished Rust property test generation "
        f"(path={tests_target.relative_to(runtime.ws)}, generated_tests={tests_content.count('#[test]')})"
    )

    return {
        "exit_code": 0,
        "status": "ok",
        "subagent": "Rust Property Test Writer",
        "path": str(tests_target.relative_to(runtime.ws)),
        "generated_tests": tests_content.count("#[test]"),
    }


async def subagent_generate_rust_tests_fn(
    runtime: ToolRuntime, params: SubagentGenerateRustTestsParams
) -> dict[str, Any]:
    # Guard: refuse to overwrite existing test files.
    unit_target = safe_resolve(runtime.ws, params.unit_tests_path)
    prop_target = safe_resolve(runtime.ws, params.prop_tests_path)
    existing: list[str] = []
    if unit_target.exists():
        existing.append(str(unit_target.relative_to(runtime.ws)))
    if prop_target.exists():
        existing.append(str(prop_target.relative_to(runtime.ws)))
    if existing:
        message = (
            "BLOCKED: test file(s) already exist — "
            + ", ".join(existing)
            + ". Complete the task by editing the test files with `write_file`."
        )
        runtime.logger(message)
        outcome = runtime.record(
            tool_name="subagent_generate_rust_tests",
            exit_code=1,
            stdout="",
            stderr=message,
            duration_seconds=0.0,
        )
        return add_pipeline_notification(
            {"exit_code": 1, "error": message}, outcome
        )

    gen_t0 = time.monotonic()
    unit_result, prop_result = await asyncio.gather(
        _run_subagent_write_rust_tests(
            runtime, SubagentWriteRustTestsParams(tests_path=params.unit_tests_path)
        ),
        _run_subagent_write_rust_property_tests(
            runtime, SubagentWriteRustPropertyTestsParams(tests_path=params.prop_tests_path)
        ),
    )
    gen_dt = time.monotonic() - gen_t0
    if runtime.metrics is not None:
        runtime.metrics.add_generate_tests_time(gen_dt)

    err: dict[str, Any] | None = None
    if unit_result.get("exit_code") != 0:
        err = unit_result
    elif prop_result.get("exit_code") != 0:
        err = prop_result

    if err is not None:
        outcome = runtime.record(
            tool_name="subagent_generate_rust_tests",
            exit_code=int(err.get("exit_code", -1)),
            stdout="",
            stderr=str(err.get("error", "Unknown error during test generation")),
            duration_seconds=gen_dt,
        )
        return add_pipeline_notification(err, outcome)

    outcome = runtime.record(
        tool_name="subagent_generate_rust_tests",
        exit_code=0,
        stdout=json.dumps(
            {
                "unit_path": unit_result.get("path"),
                "prop_path": prop_result.get("path"),
            }
        ),
        stderr="",
        duration_seconds=gen_dt,
    )

    return add_pipeline_notification(
        {
            "exit_code": 0,
            "status": "ok",
            "subagent": "Rust Test Generators",
            "unit": unit_result,
            "property": prop_result,
        },
        outcome,
    )


def subagent_write_rust_tests_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: SubagentWriteRustTestsParams) -> dict[str, Any]:
        return await subagent_write_rust_tests_fn(runtime, params)

    return ToolDef(
        name="subagent_write_rust_tests",
        description=(
            "Run the specialist Rust test-writing subagent. "
            "It reads the crate source under src/ and writes deterministic unit tests to tests/test_unit.rs. "
            "Call this before cargo_test."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=SubagentWriteRustTestsParams,
    )


def subagent_generate_rust_tests(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: SubagentGenerateRustTestsParams) -> dict[str, Any]:
        return await subagent_generate_rust_tests_fn(runtime, params)

    return ToolDef(
        name="subagent_generate_rust_tests",
        description=(
            "Run unit-test and property-test specialist subagents in parallel. "
            "It generates tests/test_unit.rs and tests/test_prop.rs concurrently."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=SubagentGenerateRustTestsParams,
    )


def subagent_write_rust_property_tests_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: SubagentWriteRustPropertyTestsParams) -> dict[str, Any]:
        return await subagent_write_rust_property_tests_fn(runtime, params)

    return ToolDef(
        name="subagent_write_rust_property_tests",
        description=(
            "Run the specialist property-test subagent. "
            "It reads the crate source under src/, writes property-based tests to tests/test_prop.rs, "
            "and marks the tests prerequisite as complete for pipeline progression. "
            "Call this before cargo_test.\n\n"
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=SubagentWriteRustPropertyTestsParams,
    )
