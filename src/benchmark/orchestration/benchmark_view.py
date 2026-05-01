

class BenchmarkView:
    is_active: bool = False

    def __init__(self):
        self.is_active = True

    def is_benchmark_active(self) -> bool:
        return self.is_active

