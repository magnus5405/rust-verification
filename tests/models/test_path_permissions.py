"""Tests for :mod:`src.models.path_permissions`."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from src.models.path_permissions import is_copilot_tool_output_temp_file


def test_is_copilot_tool_output_temp_file_accepts_named_scratch_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    td = tmp_path / "tmpf"
    td.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(td))
    p = td / "1778499853808-copilot-tool-output-7bwlt8.txt"
    p.write_text("ok", encoding="utf-8")
    assert is_copilot_tool_output_temp_file(str(p)) is True


def test_is_copilot_tool_output_temp_file_rejects_other_tmp_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    td = tmp_path / "tmpf"
    td.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(td))
    p = td / "other.txt"
    p.write_text("x", encoding="utf-8")
    assert is_copilot_tool_output_temp_file(str(p)) is False
