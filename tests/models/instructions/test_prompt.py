"""
Tests tha dynamic prompts are generated correctly for each specific benchmarking type
"""

from pathlib import Path

from src.models.instructions.prompt import (
    NATURAL_LANGUAGE_PROMPT_AENEAS,
    RUST_CODE_PROMPT_AENEAS,
)


def test_aeneas_prompts_load_main_agent_skills_without_proof_subagent() -> None:
    """Aeneas proof work is owned by the main agent, backed by Aeneas skills."""
    prompts = (
        RUST_CODE_PROMPT_AENEAS.format(max_retries=3),
        NATURAL_LANGUAGE_PROMPT_AENEAS.format(max_retries=3),
    )

    for prompt in prompts:
        assert "subagent_aeneas_proof_generator" not in prompt
        assert "Do NOT use a proof-writing subagent" in prompt
        assert "aeneas-lean-core" in prompt
        assert "aeneas-tactics-quickref" in prompt
        assert "lean-lsp-mcp" in prompt
        assert "proof-patterns" in prompt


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
        source_file = skill_root / f"{skill_name}.instructions.md"
        assert skill_file.is_file()
        assert skill_file.read_text(encoding="utf-8") == source_file.read_text(
            encoding="utf-8"
        )
