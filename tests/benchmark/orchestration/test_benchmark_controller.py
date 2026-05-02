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

def test_benchmark_controller_creates_work_directory(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    _ = controller.start_with_configuration(config = benchmark_configuration)

    expected_work_dir = benchmark_configuration.benchmark_root / benchmark_configuration.task.benchmark_name
    assert expected_work_dir.exists() and expected_work_dir.is_dir()


def test_benchmark_controller_initializes_pipeline_with_continuous_or_sequental_execution(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    _ = controller.start_with_configuration(config = benchmark_configuration)

    expected_pipeline_type = benchmark_configuration.task.turn_type.value
    actual_pipeline_type = controller._pipeline.turn_type.value # type: ignore
    assert expected_pipeline_type == actual_pipeline_type

def test_benchmark_controller_initializes_permission_handler_when_pipeline_is_bound(tmp_path: Path) -> None:
    benchmark_configuration: BenchmarkConfiguration = get_mock_benchmark_configuration(tmp_path)

    controller = BenchmarkController(callback=lambda x: print(x))
    _ = controller.start_with_configuration(config = benchmark_configuration)

    assert controller._model_manager.get_permission_handler() is not None #type: ignore