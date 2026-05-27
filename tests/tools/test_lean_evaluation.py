"""Unit tests for the lean_evaluation tool."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.models.tooldefs.lean_evaluation import (
    LeanEvaluationParams,
    lean_evaluation,
    lean_evaluation_tool,
)
from tests.utils.test_helpers import build_mock_pipeline_handler_runtime_runner


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _setup_workspace_with_proofs(tmp_path: Path) -> Path:
    """Create a minimal workspace with src/ and proofs/ directories."""
    ws = tmp_path
    (ws / "Cargo.toml").write_text(
        '[package]\nname = "test_crate"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )
    src_dir = ws / "src"
    src_dir.mkdir()
    (src_dir / "lib.rs").write_text(
        "pub fn add(a: i32, b: i32) -> i32 { a + b }\n",
        encoding="utf-8",
    )
    proofs_dir = ws / "proofs"
    proofs_dir.mkdir()
    return ws


def _write_clean_spec(ws: Path) -> Path:
    """Write a clean (no sorry) spec file and return its path."""
    spec_dir = ws / "proofs" / "test_crate" / "Spec"
    spec_dir.mkdir(parents=True)
    spec_file = spec_dir / "Basic.lean"
    spec_file.write_text(
        "import Aeneas\n\n"
        "open Aeneas\n\n"
        "theorem add_spec (a b : I32) : True :=\n"
        "  by trivial\n",
        encoding="utf-8",
    )
    return spec_file


def _write_sorry_spec(ws: Path) -> Path:
    """Write a spec file containing sorry and return its path."""
    spec_dir = ws / "proofs" / "test_crate" / "Spec"
    spec_dir.mkdir(parents=True)
    spec_file = spec_dir / "Basic.lean"
    spec_file.write_text(
        "import Aeneas\n\n"
        "open Aeneas\n\n"
        "theorem add_spec (a b : I32) : True :=\n"
        "  sorry\n",
        encoding="utf-8",
    )
    return spec_file


# ---------------------------------------------------------------------------
# Guard clause tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lean_evaluation_missing_proofs_dir(tmp_path: Path) -> None:
    """Blocked when proofs/ directory does not exist."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    params = LeanEvaluationParams()
    result = await lean_evaluation(mock_runtime, params)

    assert result["exit_code"] == -1
    assert "BLOCKED" in str(result["error"])
    assert "proofs/" in str(result["error"])


@pytest.mark.asyncio
async def test_lean_evaluation_invalid_spec_path(tmp_path: Path) -> None:
    """Blocked when spec_path escapes the workspace."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    params = LeanEvaluationParams(spec_path="../outside/spec.lean")
    result = await lean_evaluation(mock_runtime, params)

    assert result["exit_code"] == -1
    assert "BLOCKED" in str(result["error"])


# ---------------------------------------------------------------------------
# Step 1: sorry scan tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lean_evaluation_sorry_found_fails_fast(tmp_path: Path) -> None:
    """Step 1 fails when sorry is found; steps 2 and 3 are skipped."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    _setup_workspace_with_proofs(tmp_path)
    _write_sorry_spec(tmp_path)

    params = LeanEvaluationParams()
    result = await lean_evaluation(mock_runtime, params)

    assert result["exit_code"] == 1
    assert result["status"] == "failed"
    assert result["step"] == "sorry_scan"
    assert result["step_passed"] is False
    assert result["sorry_found"] is True
    assert "sorry" in str(result["error"]).lower()


@pytest.mark.asyncio
async def test_lean_evaluation_no_sorry_proceeds_to_step2(tmp_path: Path) -> None:
    """Step 1 passes when no sorry found; proceeds to step 2."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    _setup_workspace_with_proofs(tmp_path)
    _write_clean_spec(tmp_path)

    # Step 2 subagent returns unclosed_goals=true → fail at step 2
    async def _step2_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        return {
            "content": json.dumps({
                "unclosed_goals": True,
                "notes": "Found unclosed goal in add_spec.",
            }),
            "error": None,
        }

    mock_runtime.specialist_runner = _step2_specialist

    params = LeanEvaluationParams()
    result = await lean_evaluation(mock_runtime, params)

    # Should fail at step 2, not step 1
    assert result["exit_code"] == 1
    assert result["step"] == "unclosed_goals"
    assert result["sorry_scan_passed"] is True


# ---------------------------------------------------------------------------
# Step 2: unclosed goals tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lean_evaluation_unclosed_goals_fails_fast(tmp_path: Path) -> None:
    """Step 2 fails when unclosed goals detected; step 3 skipped."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    _setup_workspace_with_proofs(tmp_path)
    _write_clean_spec(tmp_path)

    async def _step2_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        return {
            "content": json.dumps({
                "unclosed_goals": True,
                "notes": "Theorem add_spec has an unclosed goal.",
            }),
            "error": None,
        }

    mock_runtime.specialist_runner = _step2_specialist

    params = LeanEvaluationParams()
    result = await lean_evaluation(mock_runtime, params)

    assert result["exit_code"] == 1
    assert result["status"] == "failed"
    assert result["step"] == "unclosed_goals"
    assert result["step_passed"] is False
    assert "unclosed" in str(result["error"]).lower()


@pytest.mark.asyncio
async def test_lean_evaluation_step2_passes_proceeds_to_step3(tmp_path: Path) -> None:
    """Step 2 passes when no unclosed goals; proceeds to step 3."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    _setup_workspace_with_proofs(tmp_path)
    _write_clean_spec(tmp_path)

    call_count = 0

    async def _multi_step_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:  # Step 2
            return {
                "content": json.dumps({
                    "unclosed_goals": False,
                    "notes": "All goals closed.",
                }),
                "error": None,
            }
        # Step 3 — fail
        return {
            "content": json.dumps({
                "proof_quality_pass": False,
                "panic_freedom_pass": True,
                "precondition_appropriate": False,
                "postcondition_correct": False,
                "coverage_pass": True,
                "notes": "Postcondition is just True.",
            }),
            "error": None,
        }

    mock_runtime.specialist_runner = _multi_step_specialist

    params = LeanEvaluationParams()
    result = await lean_evaluation(mock_runtime, params)

    # Should fail at step 3
    assert result["exit_code"] == 1
    assert result["unclosed_goals_passed"] is True
    assert result["proof_quality_passed"] is False


# ---------------------------------------------------------------------------
# Step 3: proof quality tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lean_evaluation_proof_quality_fails(tmp_path: Path) -> None:
    """Step 3 fails when proof quality check fails."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    _setup_workspace_with_proofs(tmp_path)
    _write_clean_spec(tmp_path)

    call_count = 0

    async def _multi_step_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:  # Step 2 — pass
            return {
                "content": json.dumps({
                    "unclosed_goals": False,
                    "notes": "All goals closed.",
                }),
                "error": None,
            }
        # Step 3 — fail
        return {
            "content": json.dumps({
                "proof_quality_pass": False,
                "panic_freedom_pass": True,
                "precondition_appropriate": True,
                "postcondition_correct": False,
                "coverage_pass": True,
                "notes": "Postcondition is `True` — not meaningful.",
            }),
            "error": None,
        }

    mock_runtime.specialist_runner = _multi_step_specialist

    params = LeanEvaluationParams()
    result = await lean_evaluation(mock_runtime, params)

    assert result["exit_code"] == 1
    assert result["status"] == "failed"
    assert result["proof_quality_passed"] is False
    assert "proof quality" in str(result["error"]).lower()


@pytest.mark.asyncio
async def test_lean_evaluation_all_steps_pass(tmp_path: Path) -> None:
    """All three steps pass — full success."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    _setup_workspace_with_proofs(tmp_path)
    _write_clean_spec(tmp_path)

    call_count = 0

    async def _multi_step_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:  # Step 2 — pass
            return {
                "content": json.dumps({
                    "unclosed_goals": False,
                    "notes": "All goals closed.",
                }),
                "error": None,
            }
        # Step 3 — pass
        return {
            "content": json.dumps({
                "proof_quality_pass": True,
                "panic_freedom_pass": True,
                "precondition_appropriate": True,
                "postcondition_correct": True,
                "coverage_pass": True,
                "notes": "All quality checks passed.",
            }),
            "error": None,
        }

    mock_runtime.specialist_runner = _multi_step_specialist

    params = LeanEvaluationParams()
    result = await lean_evaluation(mock_runtime, params)

    assert result["exit_code"] == 0
    assert result["status"] == "ok"
    assert result["all_passed"] is True
    assert result["sorry_scan_passed"] is True
    assert result["unclosed_goals_passed"] is True
    assert result["proof_quality_passed"] is True
    assert result["proof_quality_details"]["panic_freedom_pass"] is True
    assert result["proof_quality_details"]["postcondition_correct"] is True


# ---------------------------------------------------------------------------
# Specialist edge case tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lean_evaluation_no_specialist_runner(tmp_path: Path) -> None:
    """When specialist_runner is None, steps 2 and 3 pass (don't block)."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    _setup_workspace_with_proofs(tmp_path)
    _write_clean_spec(tmp_path)

    mock_runtime.specialist_runner = None

    params = LeanEvaluationParams()
    result = await lean_evaluation(mock_runtime, params)

    assert result["exit_code"] == 0
    assert result["all_passed"] is True
    assert result["unclosed_goals_passed"] is True
    assert result["proof_quality_passed"] is True


@pytest.mark.asyncio
async def test_lean_evaluation_step2_specialist_raises_exception(tmp_path: Path) -> None:
    """When step 2 specialist raises, step 2 fails."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    _setup_workspace_with_proofs(tmp_path)
    _write_clean_spec(tmp_path)

    async def _failing_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        raise RuntimeError("Specialist crashed")

    mock_runtime.specialist_runner = _failing_specialist

    params = LeanEvaluationParams()
    result = await lean_evaluation(mock_runtime, params)

    assert result["exit_code"] == 1
    assert result["step"] == "unclosed_goals"
    assert result["step_passed"] is False


@pytest.mark.asyncio
async def test_lean_evaluation_step3_specialist_returns_empty_content(tmp_path: Path) -> None:
    """When step 3 specialist returns empty content, step 3 fails."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    _setup_workspace_with_proofs(tmp_path)
    _write_clean_spec(tmp_path)

    call_count = 0

    async def _multi_step_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:  # Step 2 — pass
            return {
                "content": json.dumps({
                    "unclosed_goals": False,
                    "notes": "All goals closed.",
                }),
                "error": None,
            }
        # Step 3 — empty content
        return {"content": "", "error": None}

    mock_runtime.specialist_runner = _multi_step_specialist

    params = LeanEvaluationParams()
    result = await lean_evaluation(mock_runtime, params)

    assert result["exit_code"] == 1
    assert result["proof_quality_passed"] is False


# ---------------------------------------------------------------------------
# Custom spec_path test
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lean_evaluation_custom_spec_path(tmp_path: Path) -> None:
    """Custom spec_path is respected."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    _setup_workspace_with_proofs(tmp_path)

    # Create a custom spec file
    custom_spec_dir = tmp_path / "proofs" / "custom"
    custom_spec_dir.mkdir(parents=True)
    custom_spec = custom_spec_dir / "MySpec.lean"
    custom_spec.write_text(
        "theorem my_spec : True := by trivial\n",
        encoding="utf-8",
    )

    call_count = 0

    async def _multi_step_specialist(_name: str, _prompt: str) -> dict[str, Any]:
        nonlocal call_count
        call_count += 1
        return {
            "content": json.dumps({
                "unclosed_goals" if call_count == 1 else "proof_quality_pass": False
                if call_count == 1
                else True,
                "notes": "ok",
            }),
            "error": None,
        }

    mock_runtime.specialist_runner = _multi_step_specialist

    params = LeanEvaluationParams(spec_path="proofs/custom/MySpec.lean")
    result = await lean_evaluation(mock_runtime, params)

    assert result["spec_path"] == "proofs/custom/MySpec.lean"


# ---------------------------------------------------------------------------
# ToolDef factory tests
# ---------------------------------------------------------------------------


def test_lean_evaluation_tool_factory(tmp_path: Path) -> None:
    """ToolDef factory creates a properly configured ToolDef."""
    _mock_pipeline, _mock_handler, mock_runtime, _runner_spy = (
        build_mock_pipeline_handler_runtime_runner(tmp_path)
    )

    tooldef = lean_evaluation_tool(mock_runtime)

    assert tooldef.name == "lean_evaluation"
    assert "sorry" in tooldef.description.lower()
    assert "unclosed" in tooldef.description.lower()
    assert "proof quality" in tooldef.description.lower()
    assert tooldef.paramtypes == LeanEvaluationParams
    assert tooldef.runtime is mock_runtime
    assert callable(tooldef.callable)


def test_lean_evaluation_params_defaults() -> None:
    """Default parameter values are correct."""
    params = LeanEvaluationParams()
    assert params.spec_path == ""


def test_lean_evaluation_params_custom() -> None:
    """Custom parameter values are accepted."""
    params = LeanEvaluationParams(spec_path="proofs/custom/Spec.lean")
    assert params.spec_path == "proofs/custom/Spec.lean"
