

from typing import Any

from src.benchmark.scoring.data import CommonBenchmarkDataCalculator


class V1BenchmarkMetricsCalculator:
    """This class calculates the V1 benchmark scores from the common benchmark data calculated by CommonBenchmarkDataCalculator."""
    def __init__(self, benchmark_calculator: CommonBenchmarkDataCalculator):
        del benchmark_calculator
        raise NotImplementedError("V1BenchmarkMetricsCalculator is not implemented yet")

    def calculate_metrics(self) -> Any:
        raise NotImplementedError("V1BenchmarkMetricsCalculator is not implemented yet")