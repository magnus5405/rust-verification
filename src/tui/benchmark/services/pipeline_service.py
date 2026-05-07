"""Prompt and pipeline helpers for benchmark runs."""

from __future__ import annotations

from pathlib import Path

from src.benchmark.loader.predefined import PredefinedTask
from src.benchmark.loader.predefined import pipeline_mode_for_input, pipeline_mode_for_predefined
from src.benchmark.instructions.prompt import (
    CARGO_CRATE_PROMPT_AENEAS,
    NATURAL_LANGUAGE_PROMPT_AENEAS,
    NATURAL_LANGUAGE_PROMPT_HAX,
    RUST_CODE_PROMPT_AENEAS,
    RUST_CODE_PROMPT_HAX,
)


def prompts_for_manual_input(
    *,
    input_text: str,
    mode: str,
    verification_method: str,
) -> tuple[str, str, str]:
    pipeline_mode = pipeline_mode_for_input(mode, verification_method)
    if mode in ("rust_code", "cargo_crate"):
        if mode == "cargo_crate" and verification_method == "aeneas":
            system_prompt = CARGO_CRATE_PROMPT_AENEAS.format(max_retries=3)
        else:
            system_prompt = (
                RUST_CODE_PROMPT_AENEAS.format(max_retries=3)
                if verification_method == "aeneas"
                else RUST_CODE_PROMPT_HAX.format(max_retries=3)
            )
        user_prompt = (
            "The Rust crate has been copied into the workspace. Begin the pipeline."
            if mode == "cargo_crate"
            else "The Rust code has been written to src/lib.rs. Begin the pipeline."
        )
        return (
            system_prompt,
            user_prompt,
            pipeline_mode,
        )

    system_prompt = (
        NATURAL_LANGUAGE_PROMPT_AENEAS.format(max_retries=3)
        if verification_method == "aeneas"
        else NATURAL_LANGUAGE_PROMPT_HAX.format(max_retries=3)
    )
    return system_prompt, f"Problem description:\n\n{input_text}", pipeline_mode


def prompts_for_predefined_task(
    task: PredefinedTask,
    workspace: Path,
    verification_method: str | None = None,
) -> tuple[str, str, str]:
    effective_method = verification_method or task.verification_method
    pipeline_mode = pipeline_mode_for_predefined(task, effective_method)
    if task.input_type in ("rust_code", "cargo_crate"):
        if task.input_type == "cargo_crate" and effective_method == "aeneas":
            system_prompt = CARGO_CRATE_PROMPT_AENEAS.format(max_retries=3)
        else:
            system_prompt = (
                RUST_CODE_PROMPT_AENEAS.format(max_retries=3)
                if effective_method == "aeneas"
                else RUST_CODE_PROMPT_HAX.format(max_retries=3)
            )
        user_prompt = (
            "The Rust crate has been copied into the workspace. Begin the pipeline."
            if task.input_type == "cargo_crate"
            else "The Rust code has been written to src/lib.rs. Begin the pipeline."
        )
        return (
            system_prompt,
            user_prompt,
            pipeline_mode,
        )

    system_prompt = (
        NATURAL_LANGUAGE_PROMPT_AENEAS.format(max_retries=3)
        if effective_method == "aeneas"
        else NATURAL_LANGUAGE_PROMPT_HAX.format(max_retries=3)
    )
    body = (workspace / "input.rs").read_text(encoding="utf-8")
    return system_prompt, f"Problem description:\n\n{body}", pipeline_mode
