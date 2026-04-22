"""Canonical specialist subagent SKILL definitions.

The benchmark workflow uses two specialist subagents:
- subagent_write_rust_tests
- subagent_write_rust_property_tests
- subagent_add_hax_annotations

Their instructions should be defined in one place so tool descriptions,
pipeline prompts, and future integrations stay consistent.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.models.instructions.examples import (
    HAX_ANNOTATIONS_ARRAY,
    HAX_ANNOTATIONS_SQUARE,
    HAX_ANNOTATIONS_INVARIANT,
    PROP_TEST_INVARIANT,
    TESTS_ARRAY,
    TESTS_SQUARE,
)


@dataclass(frozen=True)
class SubagentSkill:
    """Structured SKILL contract for a specialist subagent tool."""

    tool_name: str
    title: str
    objective: str
    required_actions: tuple[str, ...]
    quality_gates: tuple[str, ...]
    forbidden_actions: tuple[str, ...]
    expected_outputs: tuple[str, ...]
    example_snippets: tuple[str, ...] = ()

    def as_instruction_block(self) -> str:
        """Render the SKILL into a compact prompt-ready instruction block."""
        lines: list[str] = [
            f"SKILL: {self.title}",
            f"Tool: {self.tool_name}",
            f"Objective: {self.objective}",
            "Required actions:",
        ]
        lines.extend(f"- {item}" for item in self.required_actions)
        lines.append("Quality gates:")
        lines.extend(f"- {item}" for item in self.quality_gates)
        lines.append("Forbidden actions:")
        lines.extend(f"- {item}" for item in self.forbidden_actions)
        lines.append("Expected outputs:")
        lines.extend(f"- {item}" for item in self.expected_outputs)
        if self.example_snippets:
            lines.append("Reference examples:")
            for snippet in self.example_snippets:
                lines.append("```rs")
                lines.append(snippet)
                lines.append("```")
        return "\n".join(lines)


_WRITE_RUST_TESTS_SKILL = SubagentSkill(
    tool_name="subagent_write_rust_tests",
    title="Rust Test Writer",
    objective="Generate deterministic, meaningful Rust tests before the first cargo_test run.",
    required_actions=(
        "Read src/lib.rs and target the current crate API.",
        "Write test code to tests/test_unit.rs (or the requested tests_path).",
        "Prefer assert_eq!-based semantic checks over execution-only checks.",
        "Cover all discovered public functions with at least one meaningful assertion.",
        "Include boundary/edge cases where function semantics make them relevant.",
    ),
    quality_gates=(
        "Tests compile with cargo test.",
        "Tests are deterministic (same input, same output).",
        "No smoke-only suite: avoid only assert!(true) or no-op tests.",
    ),
    forbidden_actions=(
        "Do not emit trivial pass-through tests that only call a function without checking results.",
        "Do not mutate source files outside the tests target path.",
        "Do not bypass pipeline ordering (tests come before first cargo_test).",
    ),
    expected_outputs=(
        "Rust test file containing #[test] functions with concrete assertions.",
        "Tests prerequisite marked complete for pipeline progression.",
    ),
    example_snippets=(TESTS_ARRAY, TESTS_SQUARE),
)

_WRITE_RUST_PROPERTY_TESTS_SKILL = SubagentSkill(
    tool_name="subagent_write_rust_property_tests",
    title="Rust Property Test Writer",
    objective="Generate deterministic property-based Rust tests before the first cargo_test run.",
    required_actions=(
        "Read src/lib.rs and target the current crate API.",
        "Write property-based tests to tests/test_prop.rs (or the requested tests_path).",
        "Use proptest with concrete invariants, not only random execution.",
        "Focus on algebraic and safety properties relevant to discovered functions.",
        "Keep tests deterministic and reproducible.",
    ),
    quality_gates=(
        "Property tests compile and run with cargo test --test test_prop.",
        "Each property includes at least one meaningful assertion (prop_assert! or prop_assert_eq!).",
        "No smoke-only suite.",
    ),
    forbidden_actions=(
        "Do not mutate source files outside the tests target path.",
        "Do not emit property tests without concrete assertions.",
        "Do not bypass pipeline ordering (tests come before first cargo_test).",
        "Do not use #[path] or include!(../src/lib.rs) in tests; use use <crate>::* so llvm-cov measures the library.",
    ),
    expected_outputs=(
        "Rust property-test file containing proptest-based assertions.",
        "Tests prerequisite marked complete for pipeline progression.",
    ),
    example_snippets=(PROP_TEST_INVARIANT,),
)

_ADD_HAX_ANNOTATIONS_SKILL = SubagentSkill(
    tool_name="subagent_add_hax_annotations",
    title="Hax Annotator",
    objective="Insert baseline hax contracts before the first cargo_hax_into_lean run.",
    required_actions=(
        "Read src/lib.rs and locate top-level functions eligible for annotation.",
        "Add baseline contracts when missing: #[hax_lib::requires(true)] and #[hax_lib::ensures(|_| true)].",
        "Preserve existing stronger contracts and avoid duplicate annotations.",
        "Write an annotation summary to specs/hax_annotations.txt (or requested spec_path).",
    ),
    quality_gates=(
        "Annotated Rust still compiles with cargo_build after refinement.",
        "Every newly annotated function has both requires and ensures baseline contracts.",
        "Existing explicit hax contracts are respected and not weakened.",
    ),
    forbidden_actions=(
        "Do not edit generated Lean files under proofs/lean or extraction artifacts.",
        "Do not remove existing stronger preconditions/postconditions.",
        "Do not proceed to hax translation before annotations exist at least once.",
    ),
    expected_outputs=(
        "Updated src/lib.rs with baseline hax annotations where needed.",
        "Updated specs/hax_annotations.txt describing inserted baseline contracts.",
    ),
    example_snippets=(HAX_ANNOTATIONS_ARRAY, HAX_ANNOTATIONS_SQUARE, HAX_ANNOTATIONS_INVARIANT),
)

_AENEAS_PROOF_GENERATOR_SKILL = SubagentSkill(
    tool_name="subagent_aeneas_proof_generator",
    title="Aeneas Proof Generator",
    objective="Generate Aeneas Lean proofs before lake_build.",
    required_actions=(
        "Read generated Lean files under proofs/Code to understand function semantics.",
        "Write Aeneas Lean proofs to proofs/Properties (or requested proof_path) following the pattern of existing proofs.",
        "Ensure proofs are complete and correctly reference the Aneas documentation.",
    ),
    quality_gates=(
        "Generated Lean proofs compile and verify with lake_build.",
        "Proofs correctly reference the intended Rust functions.",
    ),
    forbidden_actions=(
        "Do not edit src/lib.rs; focus on Lean proof generation.",
        "Do not generate incomplete or placeholder proofs that fail verification.",
    ),
    expected_outputs=(
        "Complete Aeneas Lean proof files under proofs/Properties for Rust functions.",
        "Proofs prerequisite marked complete for pipeline progression.",
    ),
)

SUBAGENT_SKILLS: dict[str, SubagentSkill] = {
    _WRITE_RUST_TESTS_SKILL.tool_name: _WRITE_RUST_TESTS_SKILL,
    _WRITE_RUST_PROPERTY_TESTS_SKILL.tool_name: _WRITE_RUST_PROPERTY_TESTS_SKILL,
    _ADD_HAX_ANNOTATIONS_SKILL.tool_name: _ADD_HAX_ANNOTATIONS_SKILL,
    _AENEAS_PROOF_GENERATOR_SKILL.tool_name: _AENEAS_PROOF_GENERATOR_SKILL,
}


def get_subagent_skill_instruction(tool_name: str) -> str:
    """Return prompt-ready SKILL text for a specialist tool name."""
    skill = SUBAGENT_SKILLS.get(tool_name)
    if skill is None:
        return ""
    return skill.as_instruction_block()


SUBAGENT_WRITE_RUST_TESTS_SKILL_TEXT = get_subagent_skill_instruction("subagent_write_rust_tests")
SUBAGENT_WRITE_RUST_PROPERTY_TESTS_SKILL_TEXT = get_subagent_skill_instruction(
    "subagent_write_rust_property_tests"
)
SUBAGENT_ADD_HAX_ANNOTATIONS_SKILL_TEXT = get_subagent_skill_instruction(
    "subagent_add_hax_annotations"
)
SUBAGENT_AENEAS_PROOF_GENERATOR_SKILL_TEXT = get_subagent_skill_instruction(
    "subagent_aeneas_proof_generator"
)

__all__ = [
    "SUBAGENT_SKILLS",
    "SUBAGENT_WRITE_RUST_PROPERTY_TESTS_SKILL_TEXT",
    "SUBAGENT_WRITE_RUST_TESTS_SKILL_TEXT",
    "SUBAGENT_ADD_HAX_ANNOTATIONS_SKILL_TEXT",
    "SUBAGENT_AENEAS_PROOF_GENERATOR_SKILL_TEXT",
    "SubagentSkill",
    "get_subagent_skill_instruction",
]
