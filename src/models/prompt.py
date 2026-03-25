"""Compatibility shim for prompt templates.

Prompt templates now live under src.models.instructions.prompt.
"""

from src.models.instructions.prompt import (
    BENCHMARK_PIPELINE_STEPS,
    BENCHMARK_PROMPT_BRIEFS,
    NATURAL_LANGUAGE_PROMPT,
    RUST_CODE_PROMPT,
    VERINA_PROMPT,
)

__all__ = [
    "BENCHMARK_PIPELINE_STEPS",
    "BENCHMARK_PROMPT_BRIEFS",
    "NATURAL_LANGUAGE_PROMPT",
    "RUST_CODE_PROMPT",
    "VERINA_PROMPT",
]
