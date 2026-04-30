"""
Tests that example snippets are correctly included in the rendered instruction blocks for each relevant SKILL.    
"""

from src.benchmark.instructions.skills import SUBAGENT_SKILLS


def test_aeneas_proof_work_is_not_registered_as_specialist_subagent() -> None:
    """The main agent uses Aeneas skills directly instead of a proof-writing subagent."""
    assert "subagent_aeneas_proof_generator" not in SUBAGENT_SKILLS
