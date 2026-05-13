from __future__ import annotations

from pathlib import Path

import pytest

from src.benchmark.orchestration.benchmark_session import BenchmarkSessionOutcome
from src.benchmark.scoring import data as scoring_data
from src.benchmark.scoring.data import CommonBenchmarkDataCalculator


class FakePipelineState:
    def __init__(self, workspace: Path) -> None:
        self._workspace = workspace

    def get_workspace(self) -> Path:
        return self._workspace


@pytest.mark.parametrize("scanner_result", [False, True])
def test_calculate_lake_has_sorry_scans_pipeline_workspace_proofs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scanner_result: bool,
) -> None:
    captured: dict[str, Path] = {}

    def fake_scan_extraction_for_sorry(workspace: Path, proofs_subdir: Path) -> bool:
        captured["workspace"] = workspace
        captured["proofs_subdir"] = proofs_subdir
        return scanner_result

    monkeypatch.setattr(
        scoring_data,
        "scan_extraction_for_sorry",
        fake_scan_extraction_for_sorry,
    )
    calculator = CommonBenchmarkDataCalculator(
        BenchmarkSessionOutcome(
            pipeline_record=[],
            pipeline_state=FakePipelineState(tmp_path),
        )
    )

    assert calculator._calculate_lake_has_sorry() is scanner_result
    assert captured == {
        "workspace": tmp_path,
        "proofs_subdir": tmp_path / "proofs",
    }
