"""TTY-friendly formatted output for repeated benchmark CLI runs."""

from __future__ import annotations

import asyncio
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Callable, Coroutine, TypeVar

from src.benchmark.log_display_filter import should_hide_benchmark_log_line_from_display

T = TypeVar("T")

BRAILLE_FRAMES = ("⣾", "⣽", "⣻", "⢿", "⡿", "⣟", "⣯", "⣷")

LOG_TAIL_LINE_COUNT = 8
_LOG_TAIL_READ_BYTES = 65536

_ANSI_RESET = "\033[0m"
_ANSI_BOLD = "\033[1m"


def format_pretty_meta_line(
    mode: str, models: list[str], task_name: str, repeats: int
) -> str:
    """Single-line summary: mode, models, task id, repeat count."""
    models_s = ", ".join(models) if models else "(none)"
    per = "1 time per model" if repeats == 1 else f"{repeats} times per model"
    return f"{mode} | {models_s} | Task {task_name} | {per}"


def format_elapsed_hms(seconds: float) -> str:
    """Short human-readable duration for live timers."""
    if seconds < 0:
        seconds = 0.0
    if seconds < 60:
        return f"{seconds:.1f}s"
    sec_i = int(seconds)
    m, s = divmod(sec_i, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h {m}m {s}s"
    return f"{m}m {s}s"


def _title_line_bold(title: str, width: int) -> str:
    plain = _truncate_line(title, width)
    pad = max(0, width - len(plain))
    return f"{_ANSI_BOLD}{plain}{_ANSI_RESET}" + (" " * pad)


def _title_meta_line_bold(title: str, meta: str, width: int) -> str:
    """Single line: bold *title*, then *meta*; truncated to *width* display cells."""
    if width < 1:
        return ""
    if not meta.strip():
        return _title_line_bold(title, width)
    sep = "  "
    combined = f"{title}{sep}{meta}"
    if len(combined) <= width:
        pad = width - len(combined)
        return (
            f"{_ANSI_BOLD}{title}{_ANSI_RESET}{sep}{meta}" + (" " * pad)
        )
    if len(title) + len(sep) <= width:
        room = width - len(title) - len(sep)
        m = _truncate_line(meta, max(0, room))
        out = f"{_ANSI_BOLD}{title}{_ANSI_RESET}{sep}{m}"
        pad = width - len(out)
        return out + (" " * max(0, pad))
    t = _truncate_line(title, width)
    return f"{_ANSI_BOLD}{t}{_ANSI_RESET}" + (" " * max(0, width - len(t)))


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
    coro: Coroutine[Any, Any, T],
    *,
    title: str = "",
    meta_line: str = "",
    model: str = "",
    run_index: int = 1,
    repeat_total: int = 1,
    run_label: str = "",
    get_stage: Callable[[], int] | None = None,
    benchmark_started_monotonic: float = 0.0,
    run_started_monotonic: float = 0.0,
    is_tty: bool | None = None,
    log_path: Path | None = None,
) -> T:
    """Run *coro* while animating a braille spinner (TTY only).

    With *log_path*, uses the alternate screen: one line with bold *title* and
    *meta_line*, status (Running … Stage *n*), a blank line, the last
    :data:`LOG_TAIL_LINE_COUNT` non-``[session]`` log lines, another blank line, and
    live total/current timers. Without *log_path*, a single-line spinner.
    """
    use_tty = sys.stdout.isatty() if is_tty is None else is_tty
    if not use_tty:
        return await coro

    stage_fn = get_stage or (lambda: 1)
    task = asyncio.create_task(coro)
    frame_i = 0
    term_w = _terminal_width()
    status_plain = f"Running {model} ({run_index}/{repeat_total}) {run_label} - Stage 1"
    clear_w = min(_line_clear_width(status_plain), term_w)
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
            stage_n = stage_fn()
            status_raw = (
                f"{frame} Running {model} ({run_index}/{repeat_total}) {run_label} "
                f"- Stage {stage_n}"
            )
            now = time.monotonic()
            total_s = now - benchmark_started_monotonic
            current_s = now - run_started_monotonic
            timer_raw = (
                f"Total: {format_elapsed_hms(total_s)} | "
                f"Current: {format_elapsed_hms(current_s)}"
            )

            if log_path is not None:
                sys.stdout.write("\033[H")
                sys.stdout.write(
                    _title_meta_line_bold(title, meta_line, term_w) + "\033[K\n"
                )
                sys.stdout.write(_line_fixed_width(status_raw, term_w) + "\033[K\n")
                sys.stdout.write(_line_fixed_width("", term_w) + "\033[K\n")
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
                    sys.stdout.write(_line_fixed_width(row_text, term_w) + "\033[K\n")
                sys.stdout.write(_line_fixed_width("", term_w) + "\033[K\n")
                sys.stdout.write(_line_fixed_width(timer_raw, term_w) + "\033[K")
                sys.stdout.write("\033[J")
            else:
                pad = max(0, clear_w - len(status_raw))
                sys.stdout.write("\r" + status_raw + " " * pad + "\033[K")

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
