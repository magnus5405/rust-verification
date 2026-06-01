"""Unit tests for the aeneas_init_subagent tool."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from src.models.tooldefs.aeneas_init_subagent import (
    AeneasInitSubagentParams,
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


def _mock_aeneas_init_success() -> AsyncMock:
    """Return an AsyncMock that simulates a successful aeneas_init run."""
    mock = AsyncMock()
    mock.return_value = {"exit_code": 0, "stdout": "ok", "stderr": ""}
    return mock


# ---------------------------------------------------------------------------
# aeneas_init_subagent guard tests
# ---------------------------------------------------------------------------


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
