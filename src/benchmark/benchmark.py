"""Single-run benchmark metrics: schema, scoring, coverage, and Lean scans.

``BenchmarkApp`` is available via lazy import to avoid circular imports with
``src.tui.benchmark.screen`` (``from src.benchmark.benchmark import BenchmarkApp``).
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import shutil
import signal
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Dict, Optional, Tuple


def __getattr__(name: str) -> Any:
    if name == "BenchmarkApp":
        from src.tui.benchmark.screen import BenchmarkApp

        return BenchmarkApp
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# For static analyzers (Ruff/F822, type checkers) that require `BenchmarkApp`
# to exist at module scope. This import is not executed at runtime, so it
# avoids circular import issues.
if TYPE_CHECKING:  # pragma: no cover
    from src.tui.benchmark.screen import BenchmarkApp


# ---------------------------------------------------------------------------
# Scoring constants (hard-coded per product choice)
# ---------------------------------------------------------------------------

SCORE_ALPHA = 0.01
SCORE_BETA = 0.01
FORMULA_VERSION = "1.0"


@dataclass
class LlvmCoverageMetrics:
    """Coverage metrics collected from ``cargo llvm-cov``.

    All numeric fields are ``None`` when coverage collection failed or was skipped.
    """

    coverage_tool: str
    coverage_error: Optional[str]
    coverage: Optional[float]
    coverage_line_pct: Optional[float]
    coverage_region_pct: Optional[float]

# ---------------------------------------------------------------------------
# cargo test output parsing
# ---------------------------------------------------------------------------

_CARGO_TEST_RESULT_RE = re.compile(
    r"test result:\s*(?:ok|FAILED)\.\s*(\d+)\s+passed(?:;\s*(\d+)\s+failed)?",
    re.IGNORECASE,
)


def parse_cargo_test_counts(stdout: str) -> Tuple[int, int]:
    """Return (passed, total) from ``cargo test`` stdout summary line.

    If no match, returns (0, 0).
    """
    lines = stdout.splitlines()
    for line in reversed(lines):
        m = _CARGO_TEST_RESULT_RE.search(line)
        if m:
            passed = int(m.group(1))
            failed = int(m.group(2) or "0")
            return passed, passed + failed
    return 0, 0


# ---------------------------------------------------------------------------
# Lean ``sorry`` scan (Hax extraction tree)
# ---------------------------------------------------------------------------

_SORRY_RE = re.compile(r"(?<![\w])sorry(?![\w])")


def lean_project_root(workspace: Path, proofs_subdir: str = "proofs") -> Path:
    """Resolve Lean/Lake project directory (same rules as tools._default_lake_dir)."""
    from src.models.tools import _default_lake_dir

    return _default_lake_dir(workspace.resolve(), proofs_subdir)


def scan_lean_for_sorry(lean_dir: Path) -> bool:
    """True if any ``*.lean`` under *lean_dir* contains a ``sorry`` token."""
    if not lean_dir.is_dir():
        return False
    for path in lean_dir.rglob("*.lean"):
        try:
            if ".lake" in path.parts:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if _SORRY_RE.search(text):
            return True
    return False


def scan_extraction_for_sorry(workspace: Path, proofs_subdir: str = "proofs") -> bool:
    """Scan ``proofs/.../extraction/**/*.lean`` when present; else whole lean project."""
    lean_dir = lean_project_root(workspace, proofs_subdir)
    
    #list all subdirectories of "proofs", needed for aeneas
    proofs_dir = lean_dir / proofs_subdir
    if proofs_dir.is_dir():
        for proof_dir in proofs_dir.iterdir():
            if proof_dir.is_dir():
                return scan_lean_for_sorry(proof_dir)

    #Check the hax extraction directory
    extraction = lean_dir / "extraction"
    if extraction.is_dir():
        return scan_lean_for_sorry(extraction)
    
    return scan_lean_for_sorry(lean_dir)


# ---------------------------------------------------------------------------
# llvm-cov JSON (optional)
# ---------------------------------------------------------------------------

# Running tests under instrumentation can be slow on cold builds; keep bounded.
LLVM_COV_SUBPROCESS_TIMEOUT_SECONDS = 600.0


def _compact_cargo_stderr(text: str, max_chars: int = 2000) -> str:
    """Shorten long ``cargo``/``llvm-cov`` stderr for metrics; keep the failure tail.

    Successful runs are quiet; failures often print pages of ``Compiling …`` first
    and put ``error:`` / ``failures:`` / ``test result: FAILED`` near the end.
    Truncating the *start* (the old behaviour) hid the real error in ``metrics.json``.
    """
    raw_len = len(text)
    s = text.strip()
    if not s or len(s) <= max_chars:
        return s
    for marker in ("\nfailures:", "\ntest result: FAILED", "\nerror[", "\nerror: "):
        j = s.rfind(marker)
        if j >= 0:
            s = s[j:]
            break
    if len(s) <= max_chars:
        return s
    return f"…({raw_len} chars in full stderr; tail below)\n" + s[-max_chars:]


async def collect_llvm_cov_metrics(
    workspace: Path,
    *,
    timeout_seconds: float | None = None,
    log_line: Callable[[str], None] | None = None,
) -> LlvmCoverageMetrics:
    """Run ``cargo llvm-cov --json --summary-only`` (tests + JSON summary); return coverage fields.

    Uses the default ``llvm-cov`` subcommand so tests run and ``*.profraw`` data
    exists. The older ``llvm-cov report`` path only reads prior profiles and
    often fails or blocks on rustup/llvm-tools setup when nothing was measured.

    Integration tests must call into the package library (e.g. ``use mycrate::*``).
    If tests instead pull in ``src/lib.rs`` via ``#[path = ...]`` or ``include!``,
    coverage for ``src/lib.rs`` stays at 0% because the instrumented library crate
    is never executed.

    On failure or missing tool, returns error metadata and null coverage numbers.

    The subprocess is bounded by *timeout_seconds* (default
    :data:`LLVM_COV_SUBPROCESS_TIMEOUT_SECONDS`) so benchmarks cannot hang
    indefinitely if ``cargo llvm-cov`` stalls.

    *log_line*: optional sink for human-readable lines (e.g. ``benchmark.log``).
    Full subprocess output is appended to ``results/llvm-cov.log`` on failure.
    """
    ws = workspace.resolve()
    cargo_toml = ws / "Cargo.toml"
    if not cargo_toml.is_file():
        return LlvmCoverageMetrics(
            coverage_tool="cargo-llvm-cov",
            coverage_error="no Cargo.toml",
            coverage=None,
            coverage_line_pct=None,
            coverage_region_pct=None,
        )

    if shutil.which("cargo") is None:
        return LlvmCoverageMetrics(
            coverage_tool="cargo-llvm-cov",
            coverage_error="cargo not on PATH",
            coverage=None,
            coverage_line_pct=None,
            coverage_region_pct=None,
        )

    effective_timeout = (
        timeout_seconds if timeout_seconds is not None else LLVM_COV_SUBPROCESS_TIMEOUT_SECONDS
    )

    def _log(msg: str) -> None:
        if log_line:
            log_line(msg)

    def _append_llvm_cov_file(label: str, out_b: bytes, err_b: bytes) -> None:
        log_path = ws / "results" / "llvm-cov.log"
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            from datetime import datetime, timezone

            ts = datetime.now(timezone.utc).isoformat()
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(f"\n--- [{ts}] {label} ---\n")
                fh.write("--- stdout ---\n")
                fh.write(out_b.decode("utf-8", errors="replace"))
                if not out_b.endswith(b"\n"):
                    fh.write("\n")
                fh.write("--- stderr ---\n")
                fh.write(err_b.decode("utf-8", errors="replace"))
                if not err_b.endswith(b"\n"):
                    fh.write("\n")
                fh.flush()
        except OSError:
            pass

    cov_cmd = (
        "cargo llvm-cov --json --summary-only "
        f"--manifest-path {cargo_toml!s} (cwd={ws!s}, timeout={effective_timeout:g}s)"
    )
    _log(f"[cov] {cov_cmd}")
    cov_started = time.monotonic()

    proc = await asyncio.create_subprocess_exec(
        "cargo",
        "llvm-cov",
        "--json",
        "--summary-only",
        "--manifest-path",
        str(cargo_toml),
        cwd=str(ws),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        out_b, err_b = await asyncio.wait_for(
            proc.communicate(),
            timeout=effective_timeout,
        )
    except TimeoutError:
        elapsed = time.monotonic() - cov_started
        _log(f"[cov] timeout reached after {elapsed:.1f}s; killing cargo llvm-cov")
        pid = getattr(proc, "pid", None)
        if pid is not None and pid > 0:
            try:
                os.killpg(os.getpgid(pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=60.0)
        except TimeoutError:
            _log("[cov] cargo llvm-cov did not exit within 60s after kill")
            pass
        err_msg = f"cargo llvm-cov timed out after {effective_timeout:g}s"
        _log(f"[cov] {err_msg}")
        _append_llvm_cov_file(
            "timeout",
            b"",
            b"(subprocess killed after timeout; no stdout/stderr captured)\n",
        )
        return LlvmCoverageMetrics(
            coverage_tool="cargo-llvm-cov",
            coverage_error=err_msg,
            coverage=None,
            coverage_line_pct=None,
            coverage_region_pct=None,
        )

    stdout = out_b.decode("utf-8", errors="replace")
    stderr = err_b.decode("utf-8", errors="replace")
    elapsed = time.monotonic() - cov_started

    if proc.returncode != 0:
        raw_err = (stderr or stdout or f"exit {proc.returncode}").strip()
        err_text = _compact_cargo_stderr(raw_err, max_chars=2000)
        preview = err_text[:500] + ("…" if len(err_text) > 500 else "")
        _log(f"[cov] exit {proc.returncode} after {elapsed:.1f}s: {preview!r}")
        _append_llvm_cov_file(f"exit_{proc.returncode}", out_b, err_b)
        return LlvmCoverageMetrics(
            coverage_tool="cargo-llvm-cov",
            coverage_error=err_text,
            coverage=None,
            coverage_line_pct=None,
            coverage_region_pct=None,
        )

    data = _parse_llvm_cov_json_object(stdout)
    if data is None:
        exc_txt = stdout[:1500] if stdout else "(empty stdout)"
        _log(f"[cov] invalid json, stdout preview: {exc_txt!r}")
        _append_llvm_cov_file("invalid_json", out_b, err_b)
        return LlvmCoverageMetrics(
            coverage_tool="cargo-llvm-cov",
            coverage_error="cargo llvm-cov produced no parseable JSON on stdout",
            coverage=None,
            coverage_line_pct=None,
            coverage_region_pct=None,
        )

    _log(f"[cov] llvm-cov JSON parsed OK after {elapsed:.1f}s")

    line_pct, region_pct = _parse_llvm_cov_summary_json(data)
    cov01 = line_pct if line_pct is not None else region_pct
    if cov01 is not None:
        cov01 = max(0.0, min(1.0, cov01))

    return LlvmCoverageMetrics(
        coverage_tool="cargo-llvm-cov",
        coverage_error=None,
        coverage=cov01,
        coverage_line_pct=line_pct,
        coverage_region_pct=region_pct,
    )


def _parse_llvm_cov_json_object(stdout: str) -> Any | None:
    """Parse JSON from ``cargo llvm-cov`` stdout; tolerate extra lines."""
    text = stdout.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return None


def _parse_llvm_cov_summary_json(data: Any) -> Tuple[Optional[float], Optional[float]]:
    """Extract line and region ratios in [0,1] from llvm-cov summary JSON."""
    line_pct: Optional[float] = None
    region_pct: Optional[float] = None

    if isinstance(data, dict):
        totals = data.get("data", [])
        if totals and isinstance(totals[0], dict):
            inner = totals[0].get("totals", data.get("totals", {}))
        else:
            inner = data.get("totals", {})

        if isinstance(inner, dict):
            lines = inner.get("lines")
            regions = inner.get("regions")
            if isinstance(lines, dict):
                count = lines.get("count")
                covered = lines.get("covered")
                if (
                    isinstance(count, (int, float))
                    and count > 0
                    and isinstance(covered, (int, float))
                ):
                    line_pct = float(covered) / float(count)
            if isinstance(regions, dict):
                count = regions.get("count")
                covered = regions.get("covered")
                if (
                    isinstance(count, (int, float))
                    and count > 0
                    and isinstance(covered, (int, float))
                ):
                    region_pct = float(covered) / float(count)

    return line_pct, region_pct


# ---------------------------------------------------------------------------
# Quality / score
# ---------------------------------------------------------------------------


def compute_rates(
    unit_pass: int,
    unit_total: int,
    prop_pass: int,
    prop_total: int,
) -> Tuple[float, float]:
    unit_rate = (unit_pass / unit_total) if unit_total > 0 else 0.0
    prop_rate = (prop_pass / prop_total) if prop_total > 0 else 0.0
    return unit_rate, prop_rate


def compute_quality(
    *,
    lean_attempts: int,
    lean_valid: bool,
    unit_rate: float,
    prop_rate: float,
    coverage: float,
) -> float:
    """Benchmark quality formula (see plan)."""
    denom = max(lean_attempts, 1)
    lean_term = (0.5 / denom) * (1.0 if lean_valid else 0.0)
    test_cov_term = 0.5 * (0.4 * unit_rate + 0.6 * prop_rate) * coverage
    return lean_term + test_cov_term


def compute_score(*, quality: float, tokens_total: int, elapsed_seconds_total: float) -> float:
    """Efficiency-adjusted score."""
    t = max(tokens_total, 0)
    s = max(elapsed_seconds_total, 0.0)
    denom = 1.0 + SCORE_ALPHA * math.log1p(t) + SCORE_BETA * math.log1p(s)
    return quality / denom if denom > 0 else 0.0


# ---------------------------------------------------------------------------
# Metrics collector (mutated by benchmark tools during a run)
# ---------------------------------------------------------------------------


@dataclass
class BenchmarkMetricsCollector:
    """Accumulates timings and test/Lean achievement data for one benchmark run."""

    elapsed_seconds_read: float = 0.0
    elapsed_seconds_build_initial: float = 0.0
    elapsed_seconds_build_annotated: float = 0.0
    elapsed_seconds_generate_tests: float = 0.0
    elapsed_seconds_test: float = 0.0
    elapsed_seconds_hax_annotation: float = 0.0
    elapsed_seconds_hax_translation: float = 0.0
    elapsed_seconds_lake_build: float = 0.0
    elapsed_seconds_coverage: float = 0.0

    lean_attempts: int = 0
    lean_build_last_success: bool = False
    lean_build_success_achieved: bool = False
    lean_has_sorry: bool = False

    unit_pass_snapshot: Optional[int] = None
    unit_total_snapshot: Optional[int] = None
    prop_pass_snapshot: Optional[int] = None
    prop_total_snapshot: Optional[int] = None

    unit_pass_achieved: Optional[int] = None
    unit_total_achieved: Optional[int] = None
    prop_pass_achieved: Optional[int] = None
    prop_total_achieved: Optional[int] = None

    achievement_frozen: bool = False

    def add_read_time(self, seconds: float) -> None:
        self.elapsed_seconds_read += seconds

    def add_cargo_build_time(self, seconds: float, hax_annotations_present_once: bool) -> None:
        if hax_annotations_present_once:
            self.elapsed_seconds_build_annotated += seconds
        else:
            self.elapsed_seconds_build_initial += seconds

    def add_generate_tests_time(self, seconds: float) -> None:
        self.elapsed_seconds_generate_tests += seconds

    def add_test_time(self, seconds: float) -> None:
        self.elapsed_seconds_test += seconds

    def add_hax_annotation_time(self, seconds: float) -> None:
        self.elapsed_seconds_hax_annotation += seconds

    def add_hax_translation_time(self, seconds: float) -> None:
        self.elapsed_seconds_hax_translation += seconds

    def add_lake_build_time(self, seconds: float) -> None:
        self.elapsed_seconds_lake_build += seconds

    def add_coverage_time(self, seconds: float) -> None:
        self.elapsed_seconds_coverage += seconds

    def note_cargo_test_unit(self, stdout: str) -> None:
        passed, total = parse_cargo_test_counts(stdout)
        self.unit_pass_snapshot = passed
        self.unit_total_snapshot = total

    def note_cargo_test_prop(self, stdout: str) -> None:
        passed, total = parse_cargo_test_counts(stdout)
        self.prop_pass_snapshot = passed
        self.prop_total_snapshot = total

    def note_full_tests_passed(self, unit_stdout: str, prop_stdout: str) -> None:
        if self.achievement_frozen:
            return
        up, ut = parse_cargo_test_counts(unit_stdout)
        pp, pt = parse_cargo_test_counts(prop_stdout)
        self.unit_pass_achieved = up
        self.unit_total_achieved = ut
        self.prop_pass_achieved = pp
        self.prop_total_achieved = pt
        self.achievement_frozen = True

    def note_lake_build_outcome(self, exit_code: int, workspace: Path) -> None:
        success = exit_code == 0
        self.lean_build_last_success = success
        if success:
            self.lean_build_success_achieved = True
            self.lean_has_sorry = scan_extraction_for_sorry(workspace)


def build_metrics_payload(
    *,
    workspace: Path,
    benchmark_name: str,
    input_type: str,
    model: str,
    reasoning_effort: Optional[str] = None,
    task_definition_id: Optional[str] = None,
    pipeline_summary: Dict[str, Any],
    collector: BenchmarkMetricsCollector,
    elapsed_seconds_total: Optional[float],
    elapsed_seconds_llm_turn: float,
    input_tokens_run: int,
    output_tokens_run: int,
    response_length: int,
    coverage_info: Optional[LlvmCoverageMetrics] = None,
) -> Dict[str, Any]:
    """Assemble the canonical ``results/metrics.json`` object."""

    ts = datetime.now(timezone.utc).isoformat()
    tokens_total = int(input_tokens_run) + int(output_tokens_run)

    cov = coverage_info
    coverage_val = cov.coverage if cov is not None else None
    coverage_f = float(coverage_val) if isinstance(coverage_val, (int, float)) else 0.0

    tests_passed_once = bool(pipeline_summary.get("tests_passed_once"))

    if tests_passed_once and collector.unit_pass_achieved is not None:
        up = int(collector.unit_pass_achieved)
        ut = int(collector.unit_total_achieved or 0)
        pp = int(collector.prop_pass_achieved or 0)
        pt = int(collector.prop_total_achieved or 0)
    else:
        up = ut = pp = pt = 0

    unit_rate, prop_rate = compute_rates(up, ut, pp, pt)

    lean_valid = bool(collector.lean_build_success_achieved and not collector.lean_has_sorry)

    quality = compute_quality(
        lean_attempts=collector.lean_attempts,
        lean_valid=lean_valid,
        unit_rate=unit_rate,
        prop_rate=prop_rate,
        coverage=coverage_f,
    )

    wall = elapsed_seconds_total if elapsed_seconds_total is not None else elapsed_seconds_llm_turn
    score = compute_score(
        quality=quality,
        tokens_total=tokens_total,
        elapsed_seconds_total=wall,
    )

    lean_denom = max(int(collector.lean_attempts), 1)
    quality_lean = (0.5 / float(lean_denom)) * (1.0 if lean_valid else 0.0)
    quality_unit = 0.5 * 0.4 * unit_rate * coverage_f
    quality_prop = 0.5 * 0.6 * prop_rate * coverage_f
    eff_log_tok = SCORE_ALPHA * math.log1p(max(tokens_total, 0))
    eff_log_time = SCORE_BETA * math.log1p(max(wall, 0.0))
    efficiency_denominator = 1.0 + eff_log_tok + eff_log_time

    timing = {
        "elapsed_seconds_total": round(wall, 6),
        "elapsed_seconds_llm_turn": round(elapsed_seconds_llm_turn, 6),
        "elapsed_seconds_read": round(collector.elapsed_seconds_read, 6),
        "elapsed_seconds_build_initial": round(collector.elapsed_seconds_build_initial, 6),
        "elapsed_seconds_build_annotated": round(collector.elapsed_seconds_build_annotated, 6),
        "elapsed_seconds_generate_tests": round(collector.elapsed_seconds_generate_tests, 6),
        "elapsed_seconds_test": round(collector.elapsed_seconds_test, 6),
        "elapsed_seconds_hax_annotation": round(collector.elapsed_seconds_hax_annotation, 6),
        "elapsed_seconds_hax_translation": round(collector.elapsed_seconds_hax_translation, 6),
        "elapsed_seconds_lake_build": round(collector.elapsed_seconds_lake_build, 6),
        "elapsed_seconds_coverage": round(collector.elapsed_seconds_coverage, 6),
    }

    meta: Dict[str, Any] = {
        "benchmark_name": benchmark_name,
        "input_type": input_type,
        "model": model,
        "timestamp": ts,
    }
    reasoning = reasoning_effort.strip() if isinstance(reasoning_effort, str) else ""
    if reasoning:
        meta["reasoning_effort"] = reasoning
    if task_definition_id:
        meta["task_id"] = task_definition_id

    tests_block: Dict[str, Any] = {
        "snapshot": {
            "unit_pass": collector.unit_pass_snapshot,
            "unit_total": collector.unit_total_snapshot,
            "prop_pass": collector.prop_pass_snapshot,
            "prop_total": collector.prop_total_snapshot,
        },
        "achievement": {
            "unit_pass": collector.unit_pass_achieved,
            "unit_total": collector.unit_total_achieved,
            "prop_pass": collector.prop_pass_achieved,
            "prop_total": collector.prop_total_achieved,
            "tests_passed_once": tests_passed_once,
        },
    }

    lean_block = {
        "lean_attempts": collector.lean_attempts,
        "lean_build_success": collector.lean_build_last_success,
        "lean_build_success_achieved": collector.lean_build_success_achieved,
        "lean_has_sorry": collector.lean_has_sorry,
        "lean_valid": lean_valid,
    }

    coverage_block = {
        "coverage": coverage_f if coverage_val is not None else None,
        "coverage_line_pct": cov.coverage_line_pct if cov is not None else None,
        "coverage_region_pct": cov.coverage_region_pct if cov is not None else None,
        "coverage_tool": cov.coverage_tool if cov is not None else "",
        "coverage_error": cov.coverage_error if cov is not None else None,
    }

    scoring = {
        "quality": round(quality, 8),
        "score": round(score, 8),
        "quality_lean": round(quality_lean, 8),
        "quality_unit": round(quality_unit, 8),
        "quality_prop": round(quality_prop, 8),
        "efficiency_denominator": round(efficiency_denominator, 8),
        "efficiency_log_tokens_term": round(eff_log_tok, 8),
        "efficiency_log_time_term": round(eff_log_time, 8),
        "score_alpha": SCORE_ALPHA,
        "score_beta": SCORE_BETA,
        "formula_version": FORMULA_VERSION,
    }

    return {
        "meta": meta,
        "timing": timing,
        "tokens": {
            "input_tokens": int(input_tokens_run),
            "output_tokens": int(output_tokens_run),
            "tokens_total": tokens_total,
        },
        "tests": tests_block,
        "coverage": coverage_block,
        "lean": lean_block,
        "scoring": scoring,
        "model": model,
        "elapsed_seconds": round(elapsed_seconds_llm_turn, 3),
        "input_tokens": int(input_tokens_run),
        "output_tokens": int(output_tokens_run),
        "response_length": int(response_length),
        "pipeline": pipeline_summary,
    }


__all__ = [
    "BenchmarkApp",
    "BenchmarkMetricsCollector",
    "FORMULA_VERSION",
    "LLVM_COV_SUBPROCESS_TIMEOUT_SECONDS",
    "LlvmCoverageMetrics",
    "SCORE_ALPHA",
    "SCORE_BETA",
    "build_metrics_payload",
    "collect_llvm_cov_metrics",
    "compute_quality",
    "compute_score",
    "compute_rates",
    "lean_project_root",
    "parse_cargo_test_counts",
    "scan_extraction_for_sorry",
    "scan_lean_for_sorry",
]
