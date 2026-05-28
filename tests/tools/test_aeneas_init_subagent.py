"""Unit tests for the aeneas_init_subagent tool."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.models.tooldefs.aeneas_init_subagent import (
    AeneasInitSubagentParams,
    _parse_exclusion_list,
    aeneas_init_subagent,
    aeneas_init_subagent_tool,
)
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _mock_run_cmd_success() -> AsyncMock:
    """Return an AsyncMock that simulates a successful subprocess run."""
    mock = AsyncMock()
    mock.return_value = {"exit_code": 0, "stdout": "ok", "stderr": ""}
    return mock


def _mock_run_cmd_failure(stderr: str = "command failed") -> AsyncMock:
    """Return an AsyncMock that simulates a failed subprocess run."""
    mock = AsyncMock()
    mock.return_value = {"exit_code": 1, "stdout": "", "stderr": stderr}
    return mock


def _mock_aeneas_init_success() -> AsyncMock:
    """Return an AsyncMock that simulates a successful aeneas_init run."""
    mock = AsyncMock()
    mock.return_value = {"exit_code": 0, "stdout": "ok", "stderr": ""}
    return mock


def _mock_aeneas_init_failure(stderr: str = "aeneas_init failed") -> AsyncMock:
    """Return an AsyncMock that simulates a failed aeneas_init run."""
    mock = AsyncMock()
    mock.return_value = {"exit_code": 1, "stdout": "", "stderr": stderr}
    return mock


# ---------------------------------------------------------------------------
# _parse_exclusion_list tests
# ---------------------------------------------------------------------------


def test_parse_exclusion_list_empty() -> None:
    assert _parse_exclusion_list("") == []
    assert _parse_exclusion_list("   ") == []


def test_parse_exclusion_list_json_array() -> None:
    raw = '{"exclusions": ["crate::safe_fn", "crate::mod::SafeStruct::method"], "notes": "test"}'
    result = _parse_exclusion_list(raw)
    assert result == ["crate::safe_fn", "crate::mod::SafeStruct::method"]


def test_parse_exclusion_list_plain_json_array() -> None:
    raw = '["crate::safe_fn", "crate::mod::safe_fn2"]'
    result = _parse_exclusion_list(raw)
    assert result == ["crate::safe_fn", "crate::mod::safe_fn2"]


def test_parse_exclusion_list_code_fenced_json() -> None:
    raw = '```json\n["crate::safe_fn", "crate::mod::safe_fn2"]\n```'
    result = _parse_exclusion_list(raw)
    assert result == ["crate::safe_fn", "crate::mod::safe_fn2"]


def test_parse_exclusion_list_code_fenced_lines() -> None:
    raw = "```\ncrate::safe_fn\ncrate::mod::safe_fn2\n```"
    result = _parse_exclusion_list(raw)
    assert result == ["crate::safe_fn", "crate::mod::safe_fn2"]


def test_parse_exclusion_list_line_by_line() -> None:
    raw = "crate::safe_fn\ncrate::mod::safe_fn2\n"
    result = _parse_exclusion_list(raw)
    assert result == ["crate::safe_fn", "crate::mod::safe_fn2"]


def test_parse_exclusion_list_filters_empty_lines() -> None:
    raw = "crate::safe_fn\n\n\ncrate::mod::safe_fn2\n"
    result = _parse_exclusion_list(raw)
    assert result == ["crate::safe_fn", "crate::mod::safe_fn2"]


# ---------------------------------------------------------------------------
# aeneas_init_subagent integration tests (full flow with mocked run_cmd)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_aeneas_init_subagent_success(tmp_path: Path) -> None:
    """Aeneas init succeeds while the temporarily disabled specialist is skipped."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    mock_runtime.specialist_runner = AsyncMock(
        return_value={
            "content": json.dumps(
                {
                    "exclusions": [
                        "test_crate::safe_add",
                        "test_crate::safe_multiply",
                    ],
                    "notes": "safe_add and safe_multiply are pure arithmetic without panics.",
                }
            ),
            "error": None,
        }
    )

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text(
        "pub fn safe_add(a: i32, b: i32) -> i32 { a + b }\n"
        "pub fn risky_div(a: i32, b: i32) -> i32 { a / b }\n",
        encoding="utf-8",
    )
    # Create Cargo.toml so the crate name is predictable
    (mock_runtime.ws / "Cargo.toml").write_text(
        '[package]\nname = "test_crate"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )

    with patch(
        "src.models.tooldefs.aeneas_init_subagent.run_cmd", _mock_run_cmd_success()
    ), patch(
        "src.models.tooldefs.aeneas_init_subagent.aeneas_init", _mock_aeneas_init_success()
    ):
        params = AeneasInitSubagentParams(exclusions_path="specs/aeneas_exclusions.txt")
        result = await aeneas_init_subagent(mock_runtime, params)

    assert result["exit_code"] == 0
    assert result["status"] == "ok"
    assert result["subagent"] == "Aeneas Init"
    assert result["excluded_functions"] == 0
    assert result["llbc_file"] == "test_crate.llbc"
    mock_runtime.specialist_runner.assert_not_awaited()

    # The exclusion specialist is currently disabled, so the file is created empty.
    exclusions_file = mock_runtime.ws / "specs" / "aeneas_exclusions.txt"
    assert exclusions_file.exists()
    assert exclusions_file.read_text(encoding="utf-8") == ""

    notes_file = mock_runtime.ws / "specs" / "aeneas_exclusion_notes.txt"
    assert notes_file.exists()
    notes_content = notes_file.read_text(encoding="utf-8")
    assert "No provably panic-free functions identified" in notes_content


@pytest.mark.asyncio
async def test_aeneas_init_subagent_no_safe_functions(tmp_path: Path) -> None:
    """When no safe functions are found, charon runs without --exclude flags."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    async def _empty_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        return {
            "content": json.dumps({"exclusions": [], "notes": "All functions may panic."}),
            "error": None,
        }

    mock_runtime.specialist_runner = _empty_specialist

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text(
        "pub fn risky_div(a: i32, b: i32) -> i32 { a / b }\n",
        encoding="utf-8",
    )
    (mock_runtime.ws / "Cargo.toml").write_text(
        '[package]\nname = "test_crate"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )

    with patch(
        "src.models.tooldefs.aeneas_init_subagent.run_cmd", _mock_run_cmd_success()
    ), patch(
        "src.models.tooldefs.aeneas_init_subagent.aeneas_init", _mock_aeneas_init_success()
    ):
        params = AeneasInitSubagentParams()
        result = await aeneas_init_subagent(mock_runtime, params)

    assert result["exit_code"] == 0
    assert result["excluded_functions"] == 0

    exclusions_file = mock_runtime.ws / "specs" / "aeneas_exclusions.txt"
    assert exclusions_file.exists()

    notes_file = mock_runtime.ws / "specs" / "aeneas_exclusion_notes.txt"
    assert notes_file.exists()


@pytest.mark.asyncio
async def test_aeneas_init_subagent_aeneas_init_failure(tmp_path: Path) -> None:
    """When aeneas_init fails, the tool returns the aeneas_init error."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    async def _aeneas_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        return {
            "content": json.dumps({
                "exclusions": ["test_crate::safe_fn"],
                "notes": "One safe function.",
            }),
            "error": None,
        }

    mock_runtime.specialist_runner = _aeneas_specialist

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text("pub fn safe_fn() -> i32 { 42 }\n", encoding="utf-8")
    (mock_runtime.ws / "Cargo.toml").write_text(
        '[package]\nname = "test_crate"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )

    # cargo build --lib succeeds, aeneas_init fails
    with patch(
        "src.models.tooldefs.aeneas_init_subagent.run_cmd", _mock_run_cmd_success()
    ), patch(
        "src.models.tooldefs.aeneas_init_subagent.aeneas_init",
        _mock_aeneas_init_failure("aeneas_init: translation error"),
    ):
        params = AeneasInitSubagentParams()
        result = await aeneas_init_subagent(mock_runtime, params)

    assert result["exit_code"] == 1
    assert result["status"] == "aeneas_failed"


@pytest.mark.asyncio
async def test_aeneas_init_subagent_lake_build_failure_is_nonfatal(tmp_path: Path) -> None:
    """When post-init lake build fails, the tool still returns the aeneas result."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    async def _aeneas_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        return {
            "content": json.dumps({
                "exclusions": ["test_crate::safe_fn"],
                "notes": "One safe function.",
            }),
            "error": None,
        }

    mock_runtime.specialist_runner = _aeneas_specialist

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text("pub fn safe_fn() -> i32 { 42 }\n", encoding="utf-8")
    (mock_runtime.ws / "Cargo.toml").write_text(
        '[package]\nname = "test_crate"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )

    with patch(
        "src.models.tooldefs.aeneas_init_subagent.run_cmd",
        _mock_run_cmd_failure("lake build error"),
    ), patch(
        "src.models.tooldefs.aeneas_init_subagent.aeneas_init", _mock_aeneas_init_success()
    ):
        params = AeneasInitSubagentParams()
        result = await aeneas_init_subagent(mock_runtime, params)

    assert result["exit_code"] == 0
    assert result["status"] == "ok"
    assert result["excluded_functions"] == 0


@pytest.mark.asyncio
async def test_aeneas_init_subagent_missing_src_dir(tmp_path: Path) -> None:
    """Blocked when src/ directory does not exist."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    params = AeneasInitSubagentParams()
    result = await aeneas_init_subagent(mock_runtime, params)

    assert result["exit_code"] == -1
    assert "BLOCKED" in str(result["error"])
    assert "src/" in str(result["error"])


@pytest.mark.asyncio
async def test_aeneas_init_subagent_no_rs_files(tmp_path: Path) -> None:
    """Blocked when src/ exists but has no .rs files."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    # Create a non-.rs file to ensure the directory is non-empty
    (src_dir / "README.md").write_text("# Source", encoding="utf-8")

    params = AeneasInitSubagentParams()
    result = await aeneas_init_subagent(mock_runtime, params)

    assert result["exit_code"] == -1
    assert "BLOCKED" in str(result["error"])
    assert ".rs" in str(result["error"])


# ---------------------------------------------------------------------------
# Specialist edge case tests (still need run_cmd mocked since charon runs)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_aeneas_init_subagent_specialist_returns_empty_content(tmp_path: Path) -> None:
    """When specialist returns empty content, tool succeeds with no exclusions."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    async def _empty_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        return {"content": "", "error": None}

    mock_runtime.specialist_runner = _empty_specialist

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text(
        "pub fn add(a: i32, b: i32) -> i32 { a + b }\n", encoding="utf-8"
    )
    (mock_runtime.ws / "Cargo.toml").write_text(
        '[package]\nname = "test_crate"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )

    with patch(
        "src.models.tooldefs.aeneas_init_subagent.run_cmd", _mock_run_cmd_success()
    ), patch(
        "src.models.tooldefs.aeneas_init_subagent.aeneas_init", _mock_aeneas_init_success()
    ):
        params = AeneasInitSubagentParams()
        result = await aeneas_init_subagent(mock_runtime, params)

    assert result["exit_code"] == 0
    assert result["excluded_functions"] == 0


@pytest.mark.asyncio
async def test_aeneas_init_subagent_specialist_raises_exception(tmp_path: Path) -> None:
    """When specialist runner raises, tool handles gracefully with no exclusions."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    async def _failing_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        raise RuntimeError("Specialist crashed")

    mock_runtime.specialist_runner = _failing_specialist

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text(
        "pub fn add(a: i32, b: i32) -> i32 { a + b }\n", encoding="utf-8"
    )
    (mock_runtime.ws / "Cargo.toml").write_text(
        '[package]\nname = "test_crate"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )

    with patch(
        "src.models.tooldefs.aeneas_init_subagent.run_cmd", _mock_run_cmd_success()
    ), patch(
        "src.models.tooldefs.aeneas_init_subagent.aeneas_init", _mock_aeneas_init_success()
    ):
        params = AeneasInitSubagentParams()
        result = await aeneas_init_subagent(mock_runtime, params)

    assert result["exit_code"] == 0
    assert result["excluded_functions"] == 0


@pytest.mark.asyncio
async def test_aeneas_init_subagent_no_specialist_runner(tmp_path: Path) -> None:
    """When specialist_runner is None, tool succeeds with no exclusions."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    mock_runtime.specialist_runner = None

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text(
        "pub fn add(a: i32, b: i32) -> i32 { a + b }\n", encoding="utf-8"
    )
    (mock_runtime.ws / "Cargo.toml").write_text(
        '[package]\nname = "test_crate"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )

    with patch(
        "src.models.tooldefs.aeneas_init_subagent.run_cmd", _mock_run_cmd_success()
    ), patch(
        "src.models.tooldefs.aeneas_init_subagent.aeneas_init", _mock_aeneas_init_success()
    ):
        params = AeneasInitSubagentParams()
        result = await aeneas_init_subagent(mock_runtime, params)

    assert result["exit_code"] == 0
    assert result["excluded_functions"] == 0


@pytest.mark.asyncio
async def test_aeneas_init_subagent_custom_exclusions_path(tmp_path: Path) -> None:
    """Custom exclusions_path is respected even when exclusions are empty."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    async def _aeneas_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        return {
            "content": json.dumps({
                "exclusions": ["test_crate::safe_fn"],
                "notes": "One safe function.",
            }),
            "error": None,
        }

    mock_runtime.specialist_runner = _aeneas_specialist

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text("pub fn safe_fn() -> i32 { 42 }\n", encoding="utf-8")
    (mock_runtime.ws / "Cargo.toml").write_text(
        '[package]\nname = "test_crate"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )

    with patch(
        "src.models.tooldefs.aeneas_init_subagent.run_cmd", _mock_run_cmd_success()
    ), patch(
        "src.models.tooldefs.aeneas_init_subagent.aeneas_init", _mock_aeneas_init_success()
    ):
        params = AeneasInitSubagentParams(exclusions_path="custom/exclusions.txt")
        result = await aeneas_init_subagent(mock_runtime, params)

    assert result["exit_code"] == 0
    custom_file = mock_runtime.ws / "custom" / "exclusions.txt"
    assert custom_file.exists()
    assert custom_file.read_text(encoding="utf-8") == ""


@pytest.mark.asyncio
async def test_aeneas_init_subagent_scans_all_rs_files(tmp_path: Path) -> None:
    """Tool does not invoke the temporarily disabled specialist scanner."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    captured_prompt: list[str] = []

    async def _capturing_specialist(_name: str, prompt: str) -> dict[str, Any]:
        captured_prompt.append(prompt)
        return {
            "content": json.dumps({
                "exclusions": ["test_crate::safe_fn"],
                "notes": "ok",
            }),
            "error": None,
        }

    mock_runtime.specialist_runner = _capturing_specialist

    src_dir = mock_runtime.ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text("pub fn a() -> i32 { 1 }\n", encoding="utf-8")
    sub_dir = src_dir / "submod"
    sub_dir.mkdir()
    (sub_dir / "mod.rs").write_text("pub fn b() -> i32 { 2 }\n", encoding="utf-8")
    (mock_runtime.ws / "Cargo.toml").write_text(
        '[package]\nname = "test_crate"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )

    with patch(
        "src.models.tooldefs.aeneas_init_subagent.run_cmd", _mock_run_cmd_success()
    ), patch(
        "src.models.tooldefs.aeneas_init_subagent.aeneas_init", _mock_aeneas_init_success()
    ):
        params = AeneasInitSubagentParams()
        result = await aeneas_init_subagent(mock_runtime, params)

    assert result["exit_code"] == 0
    assert captured_prompt == []
    assert result["excluded_functions"] == 0


# ---------------------------------------------------------------------------
# ToolDef factory tests
# ---------------------------------------------------------------------------


def test_aeneas_init_subagent_tool_factory(tmp_path: Path) -> None:
    """ToolDef factory creates a properly configured ToolDef."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    tooldef = aeneas_init_subagent_tool(mock_runtime)

    assert tooldef.name == "aeneas_init_subagent"
    assert "aeneas-init" in tooldef.description
    assert "panic-free" in tooldef.description
    assert tooldef.paramtypes == AeneasInitSubagentParams
    assert tooldef.runtime is mock_runtime
    assert callable(tooldef.callable)


def test_aeneas_init_subagent_params_defaults() -> None:
    """Default parameter values are correct."""
    params = AeneasInitSubagentParams()
    assert params.exclusions_path == "specs/aeneas_exclusions.txt"


def test_aeneas_init_subagent_params_custom() -> None:
    """Custom parameter values are accepted."""
    params = AeneasInitSubagentParams(exclusions_path="custom/path.txt")
    assert params.exclusions_path == "custom/path.txt"
