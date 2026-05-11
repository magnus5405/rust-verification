"""Scoring interfaces and templates for verification-method-specific scoring.

This package is intentionally not wired into the existing benchmark pipeline yet.
It provides additive contracts that future Hax and Aeneas scorers can implement
without changing the current metrics behavior.
"""
from src.benchmark.scoring.templates import AeneasScoreTemplate, HaxScoreTemplate

__all__ = [
    "AeneasScoreTemplate",
    "HaxScoreTemplate",
]
