"""
Tests tha dynamic prompts are generated correctly for each specific benchmarking type
"""

from pathlib import Path

from src.benchmark.instructions.prompt import (
    CARGO_CRATE_PROMPT_AENEAS,
    NATURAL_LANGUAGE_PROMPT_AENEAS,
    RUST_CODE_PROMPT_AENEAS,
)


def test_aeneas_prompts_load_main_agent_skills_without_proof_subagent() -> None:
    """Aeneas proof work is owned by the main agent, backed by Aeneas skills."""
    prompts = (
        RUST_CODE_PROMPT_AENEAS,
        NATURAL_LANGUAGE_PROMPT_AENEAS,
    )

    for prompt in prompts:
        assert "subagent_aeneas_proof_generator" not in prompt
        assert "Do NOT use a proof-writing subagent" in prompt
        assert "aeneas-lean-core" in prompt
        assert "aeneas-tactics-quickref" in prompt
        assert "lean-lsp-mcp" in prompt
        assert "proof-patterns" in prompt
        assert "hax" not in prompt
        assert "HAX" not in prompt
        assert "Hax" not in prompt


def test_aeneas_instruction_files_are_exposed_as_loadable_skills() -> None:
    """The SDK skill loader expects each skill at <skill-name>/SKILL.md."""
    skill_root = Path(".github/skills/aeneas")

    for skill_name in (
        "aeneas-lean-core",
        "aeneas-tactics-quickref",
        "lean-lsp-mcp",
        "proof-patterns",
    ):
        skill_file = skill_root / skill_name / "SKILL.md"
        assert skill_file.is_file()


def test_cargo_crate_aeneas_prompt_targets_only_panic_capable_functions() -> None:
    assert "proving panic freedom" in CARGO_CRATE_PROMPT_AENEAS
    assert "Do not write Aeneas theorems for every function by default" in (
        CARGO_CRATE_PROMPT_AENEAS
    )
    assert "only for those panic-capable functions" in CARGO_CRATE_PROMPT_AENEAS
    assert "Functions that cannot panic" in CARGO_CRATE_PROMPT_AENEAS
