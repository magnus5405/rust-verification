def specialist_system_prompt(agent_name: str) -> str:
    """Return the skill prompt for a direct specialist session."""
    from src.benchmark.instructions.skills import get_subagent_skill_instruction

    skill_name_by_agent = {
        "rust-test-writer": "subagent_write_rust_tests",
        "rust-property-test-writer": "subagent_write_rust_property_tests",
        "hax-annotator": "subagent_add_hax_annotations",
        "aeneas-init": "aeneas_init_subagent",
    }
    return get_subagent_skill_instruction(skill_name_by_agent.get(agent_name, agent_name))