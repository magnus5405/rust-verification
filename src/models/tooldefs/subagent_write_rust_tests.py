
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from pydantic import BaseModel, Field

from src.models.tooldefs.helpers import (
    cargo_crate_name,
    extract_first_rust_code_block,
    generate_property_tests_subagent_content,
    generate_tests_subagent_content,
    is_smoke_like_test_content,
    rust_tests_bypass_library_coverage,
    safe_resolve,
)
from src.models.tools import ToolDef
from src.models.tools import ToolRuntime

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

async def subagent_write_rust_property_tests(
    runtime: ToolRuntime,
    params: SubagentWriteRustPropertyTestsParams,
) -> dict:
    t0 = time.monotonic()
    try:
        result = await _run_subagent_write_rust_property_tests(runtime, params)
        runtime.record(
            tool_name="subagent_write_rust_property_tests",
            exit_code=int(result.get("exit_code", -1)),
            stdout=str(result.get("path", "")),
            stderr=str(result.get("error", "")),
            duration_seconds=time.monotonic() - t0,
        )
        return result
    finally:
        if runtime.metrics is not None:
            runtime.metrics.add_generate_tests_time(time.monotonic() - t0)

async def subagent_write_rust_tests(runtime: ToolRuntime, params: SubagentWriteRustTestsParams) -> dict:
    t0 = time.monotonic()
    try:
        result = await _run_subagent_write_rust_tests(runtime, params)
        runtime.record(
            tool_name="subagent_write_rust_tests",
            exit_code=int(result.get("exit_code", -1)),
            stdout=str(result.get("path", "")),
            stderr=str(result.get("error", "")),
            duration_seconds=time.monotonic() - t0,
        )
        return result
    finally:
        if runtime.metrics is not None:
            runtime.metrics.add_generate_tests_time(time.monotonic() - t0)

async def _run_subagent_write_rust_tests(
    runtime: ToolRuntime,
    params: SubagentWriteRustTestsParams,
) -> dict[str, Any]:
    lib_rs = runtime.ws / "src" / "lib.rs"
    if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
        return {
            "exit_code": -1,
            "error": (
                "BLOCKED: src/lib.rs is missing or empty. "
                "Write source code to src/lib.rs before invoking the test subagent."
            ),
        }

    tests_target = safe_resolve(runtime.ws, params.tests_path)
    tests_target.parent.mkdir(parents=True, exist_ok=True)
    lib_source = lib_rs.read_text(encoding="utf-8", errors="replace")
    crate_name = cargo_crate_name(runtime.ws)
    tests_content = ""
    if runtime.specialist_runner is not None:
        specialist_prompt = (
            "Read the Rust crate source and generate compile-safe tests for tests/test_unit.rs.\n"
            "Return ONLY Rust test code (no explanation).\n"
            "Requirements:\n"
            f"- Import the library under test with `use {crate_name}::*;` (integration tests link the crate).\n"
            "- Do NOT use `#[path = ...] mod ...` or `include!(\"../src/lib.rs\")` — that duplicates "
            "the source and breaks `cargo llvm-cov` (0% coverage on src/lib.rs).\n"
            "- No smoke tests\n"
            "- Prefer assert_eq semantic checks\n"
            "- Include deterministic checks\n"
            "- At least 2 good tests when functions exist\n\n"
            f"Source:\n```rust\n{lib_source}\n```"
        )
        try:
            specialist_result = await runtime.specialist_runner("rust-test-writer", specialist_prompt)
            raw = str(specialist_result.get("content", ""))
            candidate = extract_first_rust_code_block(raw)
            if (
                candidate
                and "#[test]" in candidate
                and not is_smoke_like_test_content(candidate)
                and not rust_tests_bypass_library_coverage(candidate)
            ):
                tests_content = candidate
        except Exception:
            tests_content = ""

    if not tests_content:
        tests_content = generate_tests_subagent_content(runtime.ws, lib_source)
    tests_target.write_text(tests_content, encoding="utf-8")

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
    lib_rs = runtime.ws / "src" / "lib.rs"
    if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
        return {
            "exit_code": -1,
            "error": (
                "BLOCKED: src/lib.rs is missing or empty. "
                "Write source code to src/lib.rs before invoking the property-test subagent."
            ),
        }

    tests_target = safe_resolve(runtime.ws, params.tests_path)
    tests_target.parent.mkdir(parents=True, exist_ok=True)
    lib_source = lib_rs.read_text(encoding="utf-8", errors="replace")
    crate_name = cargo_crate_name(runtime.ws)
    tests_content = ""
    if runtime.specialist_runner is not None:
        specialist_prompt = (
            "Read the Rust crate source and generate compile-safe property tests for "
            "tests/test_prop.rs.\n"
            "Return ONLY Rust test code (no explanation).\n"
            "Requirements:\n"
            f"- Import the library with `use {crate_name}::*;` after `use proptest::prelude::*;`.\n"
            "- Do NOT use `#[path = ...] mod ...` or `include!(\"../src/lib.rs\")` — that duplicates "
            "the source and breaks `cargo llvm-cov` (0% coverage on src/lib.rs).\n"
            "- Use proptest::prelude::*\n"
            "- Include meaningful invariants\n"
            "- Prefer prop_assert_eq!/prop_assert! checks\n"
            "- At least 2 good property tests when functions exist\n\n"
            f"Source:\n```rust\n{lib_source}\n```"
        )
        try:
            specialist_result = await runtime.specialist_runner(
                "rust-property-test-writer", specialist_prompt
            )
            raw = str(specialist_result.get("content", ""))
            candidate = extract_first_rust_code_block(raw)
            if (
                candidate
                and "prop_assert" in candidate
                and "proptest" in candidate
                and not rust_tests_bypass_library_coverage(candidate)
            ):
                tests_content = candidate
        except Exception:
            tests_content = ""

    if not tests_content:
        tests_content = generate_property_tests_subagent_content(runtime.ws, lib_source)
    tests_target.write_text(tests_content, encoding="utf-8")

    return {
        "exit_code": 0,
        "status": "ok",
        "subagent": "Rust Property Test Writer",
        "path": str(tests_target.relative_to(runtime.ws)),
        "generated_tests": tests_content.count("#[test]"),
    }
    

async def subagent_generate_rust_tests(runtime: ToolRuntime, params: SubagentGenerateRustTestsParams) -> dict:
    gen_t0 = time.monotonic()
    unit_result, prop_result = await asyncio.gather(
        _run_subagent_write_rust_tests(
            runtime,
            SubagentWriteRustTestsParams(tests_path=params.unit_tests_path)
        ),
        _run_subagent_write_rust_property_tests(
            runtime,
            SubagentWriteRustPropertyTestsParams(tests_path=params.prop_tests_path)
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
        runtime.record(
            tool_name="subagent_generate_rust_tests",
            exit_code=int(err.get("exit_code", -1)),
            stdout="",
            stderr=str(err.get("error", "Unknown error during test generation")),
            duration_seconds=gen_dt,
        )
        return err

    runtime.record(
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

    return {
        "exit_code": 0,
        "status": "ok",
        "subagent": "Rust Test Generators",
        "unit": unit_result,
        "property": prop_result,
    }

def subagent_write_rust_tests_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: SubagentWriteRustTestsParams) -> dict:
        return await subagent_write_rust_tests(runtime, params)

    return ToolDef(
        name="subagent_write_rust_tests",
        description=(
            "Run the specialist Rust test-writing subagent. "
            "It reads src/lib.rs and writes deterministic unit tests to tests/test_unit.rs. "
            "Call this before cargo_test."
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=SubagentWriteRustTestsParams,
    )

def subagent_generate_rust_tests_tool(runtime: ToolRuntime) -> ToolDef:
    async def callable_fn(params: SubagentGenerateRustTestsParams) -> dict:
        return await subagent_generate_rust_tests(runtime, params)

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
    async def callable_fn(params: SubagentWriteRustPropertyTestsParams) -> dict:
        return await subagent_write_rust_property_tests(runtime, params)

    return ToolDef(
        name="subagent_write_rust_property_tests",
        description=(
            "Run the specialist property-test subagent. "
            "It reads src/lib.rs, writes property-based tests to tests/test_prop.rs, "
            "and marks the tests prerequisite as complete for pipeline progression. "
            "Call this before cargo_test.\n\n"
        ),
        runtime=runtime,
        callable=callable_fn,
        paramtypes=SubagentWriteRustPropertyTestsParams,
    )
