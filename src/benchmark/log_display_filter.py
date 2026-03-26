"""Filter benchmark log lines for live CLI/TUI display (file still gets full log)."""


def should_hide_benchmark_log_line_from_display(line: str) -> bool:
    """Return True for lines stored in benchmark.log that must not appear in live tail/UI."""
    return "[session]" in line
