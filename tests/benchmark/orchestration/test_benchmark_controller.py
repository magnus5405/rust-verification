from __future__ import annotations
from pathlib import Path

from src.benchmark.orchestration.benchmark_controller import BenchmarkController
from src.benchmark.orchestration.benchmark_data import BenchmarkConfiguration
from src.benchmark.orchestration.benchmark_view import BenchmarkView
from tests.benchmark.orchestration.benchmark_controller_helper import get_mock_benchmark_configuration


def test_benchmark_controller_loads_mock_pipeline_and_exposes_active_view(tmp_path: Path) -> None:

    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    benchmark_view: BenchmarkView = controller.start_with_configuration(config = benchmark_configuration)


    assert benchmark_view.is_benchmark_active() is True
