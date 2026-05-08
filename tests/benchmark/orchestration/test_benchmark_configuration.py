from __future__ import annotations

from pathlib import Path

import pytest

from src.benchmark.orchestration.benchmark_configuration import BenchmarkConfigurationFactory
from src.benchmark.orchestration.benchmark_data import BenchmarkTurnType


def test_build_configuration_rejects_invalid_benchmark_name(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Benchmark name cannot start with a number."):
        BenchmarkConfigurationFactory.build_configuration(
            profile_id="default",
            benchmark_name="1233123",
            pipeline_mode="rust_code_aeneas",
            verification_method="aeneas",
            workspace_root=tmp_path,
            turn_type=BenchmarkTurnType.CONTINUOUS,
            task_id="prime",
        )
