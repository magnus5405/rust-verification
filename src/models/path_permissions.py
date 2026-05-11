"""Shared path rules for benchmark sessions (workspace + limited exceptions)."""

from __future__ import annotations

import tempfile
from pathlib import Path

# Copilot exposes large tool stdout via temp files such as:
#   /tmp/1778499853808-copilot-tool-output-<id>.txt


def unescape_model_path(path: str) -> str:
    """Tolerate shell-style escaped spaces in paths emitted by model tool calls."""
    if "\\ " not in path:
        return path
    return path.replace("\\ ", " ")


def is_copilot_tool_output_temp_file(path_str: str) -> bool:
    """True when *path_str* resolves to a Copilot tool-output scratch file under the OS temp dir."""

    raw = unescape_model_path(path_str.strip())
    if not raw:
        return False
    try:
        resolved = Path(raw).resolve(strict=False)
    except OSError:
        return False
    tmp_root = Path(tempfile.gettempdir()).resolve(strict=False)
    try:
        resolved.relative_to(tmp_root)
    except ValueError:
        return False
    name_lower = resolved.name.lower()
    if "copilot-tool-output" not in name_lower:
        return False
    if resolved.exists() and not resolved.is_file():
        return False
    return True
