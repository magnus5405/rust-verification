"""Timing utilities for benchmarking."""

import time
from contextlib import contextmanager
from typing import Generator


@contextmanager
def timer(name: str = "Operation") -> Generator[dict, None, None]:
    """
    Context manager for timing operations.
    
    Args:
        name: Name of the operation being timed
        
    Yields:
        Dictionary that will contain 'elapsed' key with duration
        
    Example:
        with timer("my_operation") as t:
            # do something
            pass
        print(f"Took {t['elapsed']:.2f} seconds")
    """
    result = {}
    start = time.time()
    try:
        yield result
    finally:
        result["elapsed"] = time.time() - start


def get_timestamp() -> float:
    """
    Get current timestamp.
    
    Returns:
        Current time as a float (seconds since epoch)
    """
    return time.time()
