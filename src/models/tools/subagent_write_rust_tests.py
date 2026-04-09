
from __future__ import annotations

import time
from typing import Any

from pydantic import BaseModel, Field


from src.models.tools.helpers import *
from src.models.tools.helpers import safe_resolve
from src.models.tools.helpers import cargo_crate_name

class SubagentWriteRustTestsParams(BaseModel):
    """Parameters for the specialist Rust test-writing subagent."""

    tests_path: str = Field(
        default="tests/test_unit.rs",
        description="Relative path where generated Rust unit tests will be written",
    )

async def subagent_write_rust_tests(params: SubagentWriteRustTestsParams) -> dict:
    t0 = time.monotonic()
    try:
        return await _run_subagent_write_rust_tests(params)
    finally:
        if metrics is not None:
            metrics.add_generate_tests_time(time.monotonic() - t0)

async def _run_subagent_write_rust_tests(
    params: SubagentWriteRustTestsParams,
) -> dict[str, Any]:
    lib_rs = ws / "src" / "lib.rs"
    if not lib_rs.exists() or not lib_rs.read_text(encoding="utf-8").strip():
        return {
            "exit_code": -1,
            "error": (
                "BLOCKED: src/lib.rs is missing or empty. "
                "Write source code to src/lib.rs before invoking the test subagent."
            ),
        }

    tests_target = safe_resolve(ws, params.tests_path)
    tests_target.parent.mkdir(parents=True, exist_ok=True)
    lib_source = lib_rs.read_text(encoding="utf-8", errors="replace")
    crate_name = cargo_crate_name(ws)
    tests_content = ""
    if specialist_runner is not None:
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
            specialist_result = await specialist_runner("rust-test-writer", specialist_prompt)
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
        tests_content = generate_tests_subagent_content(ws, lib_source)
    tests_target.write_text(tests_content, encoding="utf-8")

    return {
        "exit_code": 0,
        "status": "ok",
        "subagent": "Rust Test Writer",
        "path": str(tests_target.relative_to(ws)),
        "generated_tests": tests_content.count("#[test]"),
    }