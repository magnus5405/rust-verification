"""Hax and Aeneas scoring templates.

These classes deliberately contain no scoring formulas. They document the
extension points and method-specific evidence future implementations are likely
to need.
"""

from __future__ import annotations



class CommonScoreTemplate():
    def score(cls, benchmark_logs: list[BenchmarkSessionOutcome]) -> BenchmarkScore:
        """Compute a score from benchmark logs."""
        raise NotImplementedError("This method should be implemented by subclasses.")

class HaxScoreTemplate(CommonScoreTemplate):
    """Template for a future Hax scorer.

    Likely Hax evidence:
    - hax annotation success and timing
    - cargo hax translation success and timing
    - generated Lean proof build status
    - sorry-free Lean artifacts
    - unit/property test success and coverage
    """

    name = "hax-score-template"
    verification_method = "hax"
    formula_version = "hax-unimplemented-template"

    def score(self) -> None:
        """Compute Hax-specific quality and score from ``evidence``."""


class AeneasScoreTemplate(CommonScoreTemplate):
    """Template for a future Aeneas scorer.

    Likely Aeneas evidence:
    - Charon/Aeneas initialization and translation success
    - generated Lean proof build status
    - sorry-free Lean artifacts
    - Aeneas proof obligations solved or remaining
    - unit/property test success and coverage
    """

    name = "aeneas-score-template"
    verification_method = "aeneas"
    formula_version = "aeneas-unimplemented-template"

    def score(self) -> None:
        """Compute Aeneas-specific quality and score from ``evidence``."""
