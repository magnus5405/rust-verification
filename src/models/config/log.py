"""Shared structured logging to copilot.log (JSON-lines, append-only)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOG_PATH = Path(__file__).resolve().parent / "copilot.log"


def log_to_file(record: dict[str, Any], *, source: str = "") -> None:
    """Append a single JSON-lines entry to copilot.log.

    Args:
        record: Arbitrary dict to persist.
        source: Tag identifying the caller (e.g. "client", "config").
    """
    record["_ts"] = datetime.now(timezone.utc).isoformat()
    if source:
        record["_source"] = source
    try:
        with open(_LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, default=str) + "\n")
    except OSError:
        # Logging must never break benchmark/test execution in restricted containers.
        return
