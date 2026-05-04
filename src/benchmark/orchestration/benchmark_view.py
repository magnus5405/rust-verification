
class BenchmarkView:
    is_active: bool
    _benchmark_log: list[str]

    def __init__(self) -> None:
        self.is_active = True
        self._benchmark_log = []

    def is_benchmark_active(self) -> bool:
        return self.is_active

    def view_benchmark_log(self) -> list[str]:
        return self._benchmark_log

    def get_benchmark_log_length(self) -> int:
        return len(self._benchmark_log)

    def get_benchmark_entry(self, index: int) -> str:
        return self._benchmark_log[index]

    def _add_log_entry(self, entry: str) -> None:
        self._benchmark_log.append(entry)
