"""Compatibility shim for prompt templates.

Prompt templates now live under src.models.instructions.prompt.
"""

from src.models.instructions.prompt import (
    BENCHMARK_PIPELINE_STEPS,
    BENCHMARK_PROMPT_BRIEFS,
    NATURAL_LANGUAGE_PROMPT_AENEAS,
    NATURAL_LANGUAGE_PROMPT_HAX,
    RUST_CODE_PROMPT_AENEAS,
    RUST_CODE_PROMPT_HAX,
)

# Legacy names default to the hax-oriented templates.
NATURAL_LANGUAGE_PROMPT = NATURAL_LANGUAGE_PROMPT_HAX
RUST_CODE_PROMPT = RUST_CODE_PROMPT_HAX

__all__ = [
    "BENCHMARK_PIPELINE_STEPS",
    "BENCHMARK_PROMPT_BRIEFS",
    "NATURAL_LANGUAGE_PROMPT",
    "NATURAL_LANGUAGE_PROMPT_AENEAS",
    "NATURAL_LANGUAGE_PROMPT_HAX",
    "RUST_CODE_PROMPT",
    "RUST_CODE_PROMPT_AENEAS",
    "RUST_CODE_PROMPT_HAX",
]
