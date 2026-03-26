"""TTY-friendly formatted output for repeated benchmark CLI runs."""

from __future__ import annotations

import asyncio
import shutil
import sys
from pathlib import Path
from typing import Any, Coroutine, TypeVar

from src.benchmark.log_display_filter import should_hide_benchmark_log_line_from_display

T = TypeVar("T")

BRAILLE_FRAMES = ("⣾", "⣽", "⣻", "⢿", "⡿", "⣟", "⣯", "⣷")

LOG_TAIL_LINE_COUNT = 3
_LOG_TAIL_READ_BYTES = 65536


def format_banner(task_id: str, models: list[str], repeat: int) -> str:
    """One-line banner listing models (Oxford comma) and repeat count."""
    quoted = [f"`{m}`" for m in models]
    n = len(quoted)
    if n == 0:
        names = ""
    elif n == 1:
        names = quoted[0]
    elif n == 2:
        names = f"{quoted[0]} and {quoted[1]}"
    else:
        names = ", ".join(quoted[:-1]) + f", and {quoted[-1]}"
    times = "once" if repeat == 1 else f"{repeat} times each"
    return f"Benchmarking {names} {times} on task `{task_id}`."


def run_passed(metrics: dict[str, Any] | None, session_error: str | None) -> bool:
    """Whether the run counts as success for the ✓/✗ header."""
    if session_error:
        return False
    if not metrics:
        return False
    lean = metrics.get("lean")
    if isinstance(lean, dict) and "lean_valid" in lean:
        return bool(lean.get("lean_valid"))
    pipeline = metrics.get("pipeline") or {}
    return bool(pipeline.get("lake_passed"))


def _pass_label(flag: Any) -> str:
    if isinstance(flag, bool):
        return "passed" if flag else "failed"
    return "unknown"


def _pct_display(cov: dict[str, Any]) -> str | None:
    line_pct = cov.get("coverage_line_pct")
    region_pct = cov.get("coverage_region_pct")
    raw = cov.get("coverage")
    for val in (line_pct, region_pct):
        if isinstance(val, (int, float)):
            return f"{float(val):.0f}%"
    if isinstance(raw, (int, float)):
        v = float(raw)
        if 0.0 <= v <= 1.0:
            return f"{v * 100:.0f}%"
        return f"{v:.0f}%"
    return None


def _coverage_hint(cov: dict[str, Any]) -> str:
    err = cov.get("coverage_error")
    if isinstance(err, str) and err.strip():
        low = err.lower()
        if "llvm-cov" in low or "no such command" in low:
            return "unavailable (llvm-cov missing)"
        line = err.strip().split("\n", 1)[0]
        if len(line) > 60:
            line = line[:57] + "…"
        return f"unavailable ({line})"
    return "unavailable"


def format_run_detail_lines(metrics: dict[str, Any] | None) -> list[str]:
    """Indented bullet lines for a completed run (metrics.json shape)."""
    if not metrics:
        return [" - (no metrics written)"]

    pipeline = metrics.get("pipeline") or {}
    tests = metrics.get("tests") or {}
    snap = (tests.get("snapshot") or {}) if isinstance(tests.get("snapshot"), dict) else {}
    cov = metrics.get("coverage") or {}
    lean = metrics.get("lean") or {}
    scoring = metrics.get("scoring") or {}

    lines: list[str] = []

    lines.append(f" - Cargo build: {_pass_label(pipeline.get('build_passed'))}")

    u_pass, u_tot = snap.get("unit_pass"), snap.get("unit_total")
    if isinstance(u_tot, int) and u_tot > 0 and isinstance(u_pass, int):
        lines.append(f" - Unit tests: {u_pass}/{u_tot} passed")
    else:
        lines.append(" - Unit tests: n/a")

    p_pass, p_tot = snap.get("prop_pass"), snap.get("prop_total")
    if isinstance(p_tot, int) and p_tot > 0 and isinstance(p_pass, int):
        lines.append(f" - Property tests: {p_pass}/{p_tot} passed")
    else:
        lines.append(" - Property tests: n/a")

    pct = _pct_display(cov) if isinstance(cov, dict) else None
    if pct is not None:
        lines.append(f" - Test coverage: {pct}")
    else:
        hint = _coverage_hint(cov) if isinstance(cov, dict) else "unavailable"
        lines.append(f" - Test coverage: {hint}")

    lines.append(f" - Hax generation: {_pass_label(pipeline.get('hax_passed'))}")

    attempts = lean.get("lean_attempts") if isinstance(lean, dict) else None
    n_attempts = int(attempts) if isinstance(attempts, (int, float)) else 0
    att_s = f" ({n_attempts} attempts)" if n_attempts > 0 else ""

    if isinstance(lean, dict) and "lean_valid" in lean:
        if lean.get("lean_valid"):
            lines.append(f" - Lean proof: valid{att_s}")
        else:
            lines.append(f" - Lean proof: failed{att_s}")
    else:
        lines.append(f" - Lean proof: {_pass_label(pipeline.get('lake_passed'))}{att_s}")

    score = scoring.get("score")
    if isinstance(score, (int, float)):
        lines.append(f"Score {float(score):.2f}")
    else:
        lines.append("Score —")

    return lines


def format_reasoning_label(reasoning: str | None) -> str:
    """Display string for reasoning on the ✓/✗ line."""
    if reasoning and str(reasoning).strip():
        return str(reasoning).strip()
    return "none"


def _line_clear_width(label: str) -> int:
    try:
        w = shutil.get_terminal_size().columns
    except OSError:
        w = 120
    return max(40, min(w, len(label) + 40))


def read_last_log_lines(path: Path, n: int = LOG_TAIL_LINE_COUNT) -> list[str]:
    """Return up to the last *n* raw lines from *path* (tests, callers that need unfiltered)."""
    if not path.is_file():
        return []
    try:
        size = path.stat().st_size
    except OSError:
        return []
    try:
        with open(path, "rb") as fh:
            if size <= _LOG_TAIL_READ_BYTES:
                fh.seek(0)
                data = fh.read()
            else:
                fh.seek(max(0, size - _LOG_TAIL_READ_BYTES))
                fh.readline()
                data = fh.read()
    except OSError:
        return []
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if not lines:
        return []
    return lines[-n:]


def read_last_log_lines_for_display(path: Path, n: int = LOG_TAIL_LINE_COUNT) -> list[str]:
    """Last *n* lines from *path* for live display, excluding ``[session]`` trace lines."""
    if not path.is_file():
        return []
    try:
        size = path.stat().st_size
    except OSError:
        return []
    try:
        with open(path, "rb") as fh:
            if size <= _LOG_TAIL_READ_BYTES:
                fh.seek(0)
                data = fh.read()
            else:
                fh.seek(max(0, size - _LOG_TAIL_READ_BYTES))
                fh.readline()
                data = fh.read()
    except OSError:
        return []
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    filtered = [ln for ln in lines if not should_hide_benchmark_log_line_from_display(ln)]
    if not filtered:
        return []
    return filtered[-n:]


def _truncate_line(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    if max_chars <= 1:
        return "…"
    return text[: max_chars - 1] + "…"


def _line_fixed_width(text: str, width: int) -> str:
    """Pad or truncate *text* so the line uses exactly *width* characters (avoids wrapping)."""
    if width < 1:
        return ""
    truncated = _truncate_line(text, width)
    if len(truncated) < width:
        return truncated + " " * (width - len(truncated))
    return truncated


def _terminal_width() -> int:
    try:
        return max(40, shutil.get_terminal_size().columns)
    except OSError:
        return 120


async def run_with_braille_spinner(
    label: str,
    coro: Coroutine[Any, Any, T],
    *,
    is_tty: bool | None = None,
    log_path: Path | None = None,
) -> T:
    """Run *coro* while animating a braille spinner (TTY only).

    If *log_path* is set, the last :data:`LOG_TAIL_LINE_COUNT` non-``[session]`` lines
    are shown below the spinner. The alternate screen buffer is used so redraws do not
    corrupt the main terminal scrollback.
    """
    use_tty = sys.stdout.isatty() if is_tty is None else is_tty
    if not use_tty:
        return await coro

    task = asyncio.create_task(coro)
    frame_i = 0
    term_w = _terminal_width()
    clear_w = min(_line_clear_width(label), term_w)
    tail_lines = LOG_TAIL_LINE_COUNT
    alt_screen = False
    if log_path is not None:
        sys.stdout.write("\033[?1049h\033[2J\033[H")
        sys.stdout.flush()
        alt_screen = True

    drew_status = False
    try:
        while not task.done():
            drew_status = True
            frame = BRAILLE_FRAMES[frame_i % len(BRAILLE_FRAMES)]
            frame_i += 1
            line1_raw = f"{frame} {label}"

            if log_path is not None:
                sys.stdout.write("\033[H")
                line1 = _line_fixed_width(line1_raw, term_w)
                sys.stdout.write(line1 + "\033[K")
                sys.stdout.write("\n" + _line_fixed_width("", term_w) + "\033[K")
                raw_tail = read_last_log_lines_for_display(log_path, tail_lines)
                while len(raw_tail) < tail_lines:
                    raw_tail.insert(0, "")
                log_display = raw_tail[-tail_lines:]
                max_piece = max(4, term_w - 3)
                for row in range(tail_lines):
                    piece = _truncate_line(log_display[row], max_piece)
                    if not piece.strip():
                        piece = " …"
                    row_text = f" │ {piece}"
                    sys.stdout.write("\n" + _line_fixed_width(row_text, term_w) + "\033[K")
            else:
                pad = max(0, clear_w - len(line1_raw))
                sys.stdout.write("\r" + line1_raw + " " * pad + "\033[K")

            sys.stdout.flush()
            await asyncio.sleep(0.08)
        return await task
    finally:
        if alt_screen:
            sys.stdout.write("\033[?1049l")
            sys.stdout.flush()
        elif drew_status:
            sys.stdout.write("\r" + " " * clear_w + "\r")
            sys.stdout.flush()
