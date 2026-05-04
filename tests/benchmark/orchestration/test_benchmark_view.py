from src.benchmark.orchestration.benchmark_view import BenchmarkView

def test_benchmark_view_creation():
    view = BenchmarkView()
    assert view.is_benchmark_active() is True

def test_benchmark_view_log_entries():
    
    view = BenchmarkView()
    view._add_log_entry("Entry 1") #type: ignore
    view._add_log_entry("Entry 2") #type: ignore
    
    assert view.get_benchmark_log_length() == 2
    assert view.view_benchmark_log() == ["Entry 1", "Entry 2"]
    assert view.get_benchmark_entry(0) == "Entry 1"
    assert view.get_benchmark_entry(1) == "Entry 2"
