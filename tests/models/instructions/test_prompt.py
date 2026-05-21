"""
Tests tha dynamic prompts are generated correctly for each specific benchmarking type
"""

from pathlib import Path

from src.benchmark.instructions.examples import (
    NATURAL_LANGUAGE_EXAMPLE_ARRAY_AENEAS,
    NATURAL_LANGUAGE_EXAMPLE_ARRAY_HAX,
    NATURAL_LANGUAGE_EXAMPLE_SQUARE_AENEAS,
    NATURAL_LANGUAGE_EXAMPLE_SQUARE_HAX,
    RUST_CODE_EXAMPLE_ARRAY_AENEAS,
    RUST_CODE_EXAMPLE_ARRAY_HAX,
    RUST_CODE_EXAMPLE_COUNTDOWN_HAX,
    RUST_CODE_EXAMPLE_FOR_LOOP_AENEAS,
    RUST_CODE_EXAMPLE_INVARIANT_AENEAS,
    RUST_CODE_EXAMPLE_INVARIANT_HAX,
    RUST_CODE_EXAMPLE_RECURSIVE_AENEAS,
    RUST_CODE_EXAMPLE_SQUARE_AENEAS,
    RUST_CODE_EXAMPLE_SQUARE_HAX,
)
from src.benchmark.instructions.prompt import (
    NATURAL_LANGUAGE_PROMPT_AENEAS,
    RUST_CODE_PROMPT_AENEAS,
    construct_system_prompt,
)
from src.benchmark.orchestration.benchmark_data import BenchmarkTurnType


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


def test_construct_system_prompt_sequential_returns_list_of_strings() -> None:
    """Sequential mode returns a list of per-stage prompt strings for all pipelines."""
    pipeline_names = [
        "rust_code_hax",
        "natural_language_hax",
        "rust_code_aeneas",
        "cargo_crate_aeneas",
        "natural_language_aeneas",
        "mock_pipeline",
    ]

    for name in pipeline_names:
        result = construct_system_prompt(name, turn_type=BenchmarkTurnType.SEQUENTIAL)
        assert isinstance(result, list), (
            f"Expected list for SEQUENTIAL mode on '{name}', got {type(result).__name__}"
        )
        assert len(result) > 0, f"Expected non-empty list for '{name}'"
        for i, prompt in enumerate(result):
            assert isinstance(prompt, str), (
                f"Expected str at index {i} for '{name}', got {type(prompt).__name__}"
            )
            assert len(prompt) > 0, f"Expected non-empty prompt at index {i} for '{name}'"


def test_construct_system_prompt_continuous_returns_string() -> None:
    """Continuous mode returns a single string for all pipelines."""
    pipeline_names = [
        "rust_code_hax",
        "natural_language_hax",
        "rust_code_aeneas",
        "natural_language_aeneas",
        "mock_pipeline",
    ]

    for name in pipeline_names:
        result = construct_system_prompt(name, turn_type=BenchmarkTurnType.CONTINUOUS)
        assert isinstance(
            result, str
        ), f"Expected str for CONTINUOUS mode on '{name}', got {type(result).__name__}"
        assert len(result) > 0, f"Expected non-empty prompt for '{name}'"


def test_construct_system_prompt_continuous_includes_all_relevant_examples() -> None:
    """Every rendered example should survive the real continuous prompt constructor path."""
    expected_examples = {
        "rust_code_hax": (
            RUST_CODE_EXAMPLE_ARRAY_HAX,
            RUST_CODE_EXAMPLE_SQUARE_HAX,
            RUST_CODE_EXAMPLE_INVARIANT_HAX,
            RUST_CODE_EXAMPLE_COUNTDOWN_HAX,
        ),
        "natural_language_hax": (
            NATURAL_LANGUAGE_EXAMPLE_ARRAY_HAX,
            NATURAL_LANGUAGE_EXAMPLE_SQUARE_HAX,
        ),
        "rust_code_aeneas": (
            RUST_CODE_EXAMPLE_ARRAY_AENEAS,
            RUST_CODE_EXAMPLE_SQUARE_AENEAS,
            RUST_CODE_EXAMPLE_INVARIANT_AENEAS,
            RUST_CODE_EXAMPLE_FOR_LOOP_AENEAS,
            RUST_CODE_EXAMPLE_RECURSIVE_AENEAS,
        ),
        "cargo_crate_aeneas": (
            RUST_CODE_EXAMPLE_ARRAY_AENEAS,
            RUST_CODE_EXAMPLE_SQUARE_AENEAS,
            RUST_CODE_EXAMPLE_INVARIANT_AENEAS,
            RUST_CODE_EXAMPLE_FOR_LOOP_AENEAS,
            RUST_CODE_EXAMPLE_RECURSIVE_AENEAS,
        ),
        "natural_language_aeneas": (
            NATURAL_LANGUAGE_EXAMPLE_ARRAY_AENEAS,
            NATURAL_LANGUAGE_EXAMPLE_SQUARE_AENEAS,
        ),
    }

    for name, examples in expected_examples.items():
        prompt = construct_system_prompt(name, turn_type=BenchmarkTurnType.CONTINUOUS)
        assert isinstance(prompt, str)
        for example in examples:
            assert example in prompt, f"{name} dropped one of its rendered examples"


def test_construct_system_prompt_sequential_prompts_contain_summarise_directive() -> None:
    """Each sequential stage prompt ends with a directive to summarise and end the session."""
    pipeline_names = [
        "rust_code_hax",
        "natural_language_hax",
        "rust_code_aeneas",
        "cargo_crate_aeneas",
        "natural_language_aeneas",
    ]

    for name in pipeline_names:
        prompts = construct_system_prompt(name, turn_type=BenchmarkTurnType.SEQUENTIAL)
        assert isinstance(prompts, list)
        for i, prompt in enumerate(prompts):
            assert "You are running in sequential mode." in prompt, (
                f"Stage {i} prompt for '{name}' missing summarise directive"
            )


def test_construct_system_prompt_sequential_startup_contract_uses_available_tools() -> None:
    """Sequential prompts should not send startup turns toward stale or conflicting tools."""
    prompts = construct_system_prompt("rust_code_hax", turn_type=BenchmarkTurnType.SEQUENTIAL)
    assert isinstance(prompts, list)
    first_prompt = prompts[0]

    for prompt in prompts:
        assert "list_task_summaries" not in prompt
        assert "list_previous_task_summaries" in prompt
        assert "Start with the current stage objective" in prompt
        assert "Do not continue into the next stage after an automatic advance" in prompt
        assert "Continue with the new current task." not in prompt

    assert 'Use `read_file` (path="src/lib.rs")' in first_prompt


def test_construct_system_prompt_sequential_mock_pipeline_has_two_stages() -> None:
    """Mock pipeline in sequential mode returns exactly 2 stage prompts."""
    prompts = construct_system_prompt("mock_pipeline", turn_type=BenchmarkTurnType.SEQUENTIAL)
    assert isinstance(prompts, list)
    assert len(prompts) == 2
    assert "Mock Stage 1" in prompts[0]
    assert "Mock Stage 2" in prompts[1]
