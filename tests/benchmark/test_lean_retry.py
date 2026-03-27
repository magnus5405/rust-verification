"""Tests for src.benchmark.lean_retry helpers."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.benchmark.lean_retry import (
    MAX_LEAN_AGENT_TURNS,
    lake_failure_excerpt,
    lean_build_success,
    load_run_metrics,
    retry_prompt_after_failed_lean,
    run_lean_retry_loop,
)


def test_max_turns_is_three() -> None:
    assert MAX_LEAN_AGENT_TURNS == 3


def test_lean_build_success_reads_metrics_flag() -> None:
    assert lean_build_success({"lean": {"lean_build_success": True}}) is True
    assert lean_build_success({"lean": {"lean_build_success": False}}) is False
    assert lean_build_success(None) is False


def test_lake_failure_excerpt_reads_pipeline_stages(tmp_path: Path) -> None:
    ws = tmp_path / "run_001"
    results = ws / "results"
    results.mkdir(parents=True)

    payload = {
        "summary": {"lake_passed": False},
        "stages": [
            {
                "stage": "cargo_build",
                "exit_code": 0,
                "stdout": "ok",
                "stderr": "",
            },
            {
                "stage": "lake_build",
                "exit_code": 1,
                "stdout": "",
                "stderr": "error: unknown identifier core_models.num.Impl_6.MAX",
            },
        ],
    }
    (results / "pipeline_stages.json").write_text(json.dumps(payload), encoding="utf-8")

    excerpt = lake_failure_excerpt(ws)
    assert "unknown identifier" in excerpt


def test_load_run_metrics_reads_file(tmp_path: Path) -> None:
    ws = tmp_path / "w"
    (ws / "results").mkdir(parents=True)
    (ws / "results" / "metrics.json").write_text(
        json.dumps({"lean": {"lean_build_success": True}}),
        encoding="utf-8",
    )
    m = load_run_metrics(ws)
    assert m is not None
    assert lean_build_success(m) is True


def test_retry_prompt_mentions_hax_recovery_and_excerpt(tmp_path: Path) -> None:
    ws = tmp_path / "run_002"
    results = ws / "results"
    results.mkdir(parents=True)

    payload = {
        "stages": [
            {
                "stage": "lake_build",
                "exit_code": 1,
                "stdout": "",
                "stderr": "error: unsupported metavariable goals",
            }
        ]
    }
    (results / "pipeline_stages.json").write_text(json.dumps(payload), encoding="utf-8")

    prompt = retry_prompt_after_failed_lean(ws, attempt=2, max_attempts=3)
    assert "Start retry turn 2/3" in prompt
    assert "Return to STAGE 4 (ADD HAX ANNOTATIONS)" in prompt
    assert "unsupported metavariable goals" in prompt


@pytest.mark.asyncio
async def test_run_lean_retry_loop_single_turn_when_lake_succeeds(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "results").mkdir(parents=True)
    turns: list[str] = []

    async def run_turn(prompt: str) -> MagicMock:
        turns.append(prompt)
        (ws / "results" / "metrics.json").write_text(
            json.dumps({"lean": {"lean_build_success": True}}),
            encoding="utf-8",
        )
        o = MagicMock()
        o.session_error = None
        return o

    warn = MagicMock()
    await run_lean_retry_loop(
        workspace=ws,
        max_turns=MAX_LEAN_AGENT_TURNS,
        initial_user_prompt="first",
        bench_log_write=lambda s: None,
        run_turn=run_turn,
        task_id="t",
        model="m",
        run_name="run_001",
        logger_warning=warn,
    )
    assert turns == ["first"]
    warn.assert_not_called()


@pytest.mark.asyncio
async def test_run_lean_retry_loop_second_turn_after_lake_fail(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "results").mkdir(parents=True)
    (ws / "results" / "pipeline_stages.json").write_text(
        json.dumps(
            {
                "stages": [
                    {
                        "stage": "lake_build",
                        "exit_code": 1,
                        "stdout": "",
                        "stderr": "bad",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    n = 0
    prompts: list[str] = []

    async def run_turn(prompt: str) -> MagicMock:
        nonlocal n
        prompts.append(prompt)
        n += 1
        ok = n >= 2
        (ws / "results" / "metrics.json").write_text(
            json.dumps({"lean": {"lean_build_success": ok}}),
            encoding="utf-8",
        )
        o = MagicMock()
        o.session_error = None
        return o

    warn = MagicMock()

    await run_lean_retry_loop(
        workspace=ws,
        max_turns=MAX_LEAN_AGENT_TURNS,
        initial_user_prompt="first",
        bench_log_write=lambda s: None,
        run_turn=run_turn,
        task_id="t",
        model="m",
        run_name="run_001",
        logger_warning=warn,
    )
    assert n == 2
    assert "first" == prompts[0]
    assert "retry turn 2" in prompts[1].lower()
    warn.assert_called_once()


@pytest.mark.asyncio
async def test_run_lean_retry_loop_stops_on_session_error(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "results").mkdir(parents=True)
    n = 0

    async def run_turn(_prompt: str) -> MagicMock:
        nonlocal n
        n += 1
        (ws / "results" / "metrics.json").write_text(
            json.dumps({"lean": {"lean_build_success": False}}),
            encoding="utf-8",
        )
        o = MagicMock()
        o.session_error = "timeout"
        return o

    warn = MagicMock()
    await run_lean_retry_loop(
        workspace=ws,
        max_turns=MAX_LEAN_AGENT_TURNS,
        initial_user_prompt="first",
        bench_log_write=lambda s: None,
        run_turn=run_turn,
        task_id="t",
        model="m",
        run_name="run_001",
        logger_warning=warn,
    )
    assert n == 1
    warn.assert_not_called()


@pytest.mark.asyncio
async def test_run_lean_retry_loop_exhausts_max_turns(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "results").mkdir(parents=True)
    (ws / "results" / "pipeline_stages.json").write_text(
        json.dumps({"stages": []}),
        encoding="utf-8",
    )
    n = 0

    async def run_turn(_prompt: str) -> MagicMock:
        nonlocal n
        n += 1
        (ws / "results" / "metrics.json").write_text(
            json.dumps({"lean": {"lean_build_success": False}}),
            encoding="utf-8",
        )
        o = MagicMock()
        o.session_error = None
        return o

    warn = MagicMock()
    await run_lean_retry_loop(
        workspace=ws,
        max_turns=MAX_LEAN_AGENT_TURNS,
        initial_user_prompt="first",
        bench_log_write=lambda s: None,
        run_turn=run_turn,
        task_id="t",
        model="m",
        run_name="run_001",
        logger_warning=warn,
    )
    assert n == MAX_LEAN_AGENT_TURNS
    assert warn.call_count == MAX_LEAN_AGENT_TURNS - 1
