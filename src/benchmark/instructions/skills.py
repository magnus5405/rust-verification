"""Canonical specialist subagent SKILL definitions.

The benchmark workflow uses these specialist subagents:
- subagent_write_rust_tests
- subagent_write_rust_property_tests
- subagent_add_hax_annotations

Their instructions should be defined in one place so tool descriptions,
pipeline prompts, and future integrations stay consistent.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.benchmark.instructions.examples import (
    HAX_ANNOTATIONS_ARRAY,
    HAX_ANNOTATIONS_SQUARE,
    HAX_ANNOTATIONS_INVARIANT,
    PROP_TESTS_INVARIANT_HAX,
    UNIT_TESTS_ARRAY,
    UNIT_TESTS_SQUARE,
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
        "Read src/lib.rs plus public module source and target the current crate API.",
        "Write test code to tests/test_unit.rs (or the requested tests_path).",
        "Only test public items callable from an integration test; import through public module paths when needed.",
        "Prefer assert_eq!-based semantic checks over execution-only checks.",
        "Cover all discovered public functions with at least one meaningful assertion.",
        "Include boundary/edge cases where function semantics make them relevant.",
    ),
    quality_gates=(
        "Tests compile with cargo test.",
        "Tests are deterministic (same input, same output).",
        "Do not emit tests that are wrapped in markdown code blocks or otherwise not executable characters for Rust code.",
        "No smoke-only suite: avoid only assert!(true) or no-op tests.",
    ),
    forbidden_actions=(
        "Do not emit trivial pass-through tests that only call a function without checking results.",
        "Do not mutate source files outside the tests target path.",
        "Do not bypass pipeline ordering (tests come before first cargo_test).",
    ),
    expected_outputs=(
        "Rust test file containing #[test] functions with concrete assertions and no markdown formatting for .rs files.",
        "Tests prerequisite marked complete for pipeline progression.",
    ),
    example_snippets=(UNIT_TESTS_ARRAY, UNIT_TESTS_SQUARE),
)

_WRITE_RUST_PROPERTY_TESTS_SKILL = SubagentSkill(
    tool_name="subagent_write_rust_property_tests",
    title="Rust Property Test Writer",
    objective="Generate deterministic property-based Rust tests before the first cargo_test run.",
    required_actions=(
        "Read src/lib.rs plus public module source and target the current crate API.",
        "Write property-based tests to tests/test_prop.rs (or the requested tests_path).",
        "Only test public items callable from an integration test; import through public module paths when needed.",
        "Use proptest with concrete invariants, not only random execution.",
        "Focus on algebraic and safety properties relevant to discovered functions.",
        "Keep tests deterministic and reproducible.",
    ),
    quality_gates=(
        "Property tests compile and run with cargo test --test test_prop.",
        "Each property includes at least one meaningful assertion (prop_assert! or prop_assert_eq!).",
        "Do not emit tests that are wrapped in markdown code blocks or otherwise not executable characters for Rust code.",
        "No smoke-only suite.",
    ),
    forbidden_actions=(
        "Do not mutate source files outside the tests target path.",
        "Do not emit property tests without concrete assertions.",
        "Do not bypass pipeline ordering (tests come before first cargo_test).",
        "Do not use #[path] or include!(../src/lib.rs) in tests; use use <crate>::* so llvm-cov measures the library.",
    ),
    expected_outputs=(
        "Rust property-test file containing proptest-based assertions, with no markdown syntax and valid .rs file.",
        "Tests prerequisite marked complete for pipeline progression.",
    ),
    example_snippets=(PROP_TESTS_INVARIANT_HAX,),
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
        "Do not emit annotations that are wrapped in markdown code blocks or otherwise not executable characters for Rust code.",
        "Existing explicit hax contracts are respected and not weakened.",
    ),
    forbidden_actions=(
        "Do not edit generated Lean files under proofs/lean or extraction artifacts.",
        "Do not remove existing stronger preconditions/postconditions.",
        "Do not proceed to hax translation before annotations exist at least once.",
    ),
    expected_outputs=(
        "Updated src/lib.rs with baseline hax annotations where needed, without markdown syntax and without changing actual source code of the function..",
        "Updated specs/hax_annotations.txt describing inserted baseline contracts.",
    ),
    example_snippets=(HAX_ANNOTATIONS_ARRAY, HAX_ANNOTATIONS_SQUARE, HAX_ANNOTATIONS_INVARIANT),
)

_AENEAS_INIT_SUBAGENT_SKILL = SubagentSkill(
    tool_name="aeneas_init_subagent",
    title="Aeneas Init",
    objective="Scan Rust source for panic-free functions and produce a charon-compatible exclusion list so that only panicking functions are translated by Aeneas.",
    required_actions=(
        "Read all Rust source files under src/ and identify functions that are provably panic-free.",
        "Check for absence of: unchecked indexing, division by zero, integer overflow, explicit panics, unwrap/expect, failing assertions.",
        "Write a charon-compatible exclusion list of safe functions to specs/aeneas_exclusions.txt.",
        "Write analysis notes to specs/aeneas_exclusion_notes.txt explaining which functions were excluded (safe) and which were kept (may panic).",
    ),
    quality_gates=(
        "Every excluded function is provably panic-free with a documented reason.",
        "Functions that could panic are NOT excluded (they are the translation targets).",
        "Exclusion paths use charon-compatible format (crate::module::function or {impl ... for ...}).",
    ),
    forbidden_actions=(
        "Do not edit Rust source files.",
        "Do not exclude functions that could panic — only exclude provably safe functions.",
        "Do not proceed to Aeneas translation before exclusions are written.",
    ),
    expected_outputs=(
        "specs/aeneas_exclusions.txt with one charon-compatible exclusion path per safe function.",
        "specs/aeneas_exclusion_notes.txt with human-readable analysis of which functions were excluded (safe) and which were kept (may panic).",
    ),
)

_LEAN_EVALUATION_UNCLOSED_GOALS_SKILL = SubagentSkill(
    tool_name="lean_evaluation_unclosed_goals",
    title="Lean Evaluation — Unclosed Goals",
    objective="Use lean-lsp-mcp tools to check for unclosed proof goals in Lean specification and proof files.",
    required_actions=(
        "Use lean-lsp-mcp tools (lean_goal, lean_diagnostic_messages) to inspect proof files.",
        "CRITICAL: All file_path parameters must be relative to the Lean project root (proofs/ directory containing lakefile.lean), NOT the workspace root. Use <crate_name>/Code/Funs.lean, not proofs/<crate_name>/Code/Funs.lean.",
        "Look for goals that are not closed, errors or warnings, and incomplete theorem statements.",
        "Only report unclosed goals in user-written proof/spec files (under proofs/<crate>/Spec/ or proofs/<crate>/Properties/).",
        "Do not flag goals in generated files (Code/Funs.lean, Code/Types.lean).",
    ),
    quality_gates=(
        "All proof goals are closed (no unclosed theorems).",
        "No errors or warnings in user-written proof/spec files.",
    ),
    forbidden_actions=(
        "Do not edit Rust source files or generated Lean files (Code/Funs.lean, Code/Types.lean).",
        "Do not report success if unclosed goals are found.",
    ),
    expected_outputs=(
        'JSON with key "unclosed_goals": true if any unclosed goals exist, false otherwise.',
        'JSON with key "notes": a human-readable summary of findings.',
    ),
)

_LEAN_EVALUATION_PROOF_QUALITY_SKILL = SubagentSkill(
    tool_name="lean_evaluation_proof_quality",
    title="Lean Evaluation — Proof Quality",
    objective="Compare Rust source against Lean proofs to verify panic freedom, pre/post condition appropriateness, and coverage.",
    required_actions=(
        "Compare Rust source code against Lean specification and proof files.",
        "Evaluate panic freedom: do preconditions rule out all panic sources (division by zero, OOB access, overflow, unwrap)?",
        "Evaluate precondition appropriateness: are preconditions minimal, excluding only genuinely unsafe inputs?",
        "Evaluate postcondition correctness: are postconditions meaningful (not just `True`) and describe actual function behavior?",
        "Evaluate coverage: are all public panicking functions covered by specification theorems?",
    ),
    quality_gates=(
        "Preconditions rule out all panic sources (division by zero, OOB access, overflow, unwrap).",
        "Postconditions are meaningful (not just `True`) and describe actual function behavior.",
        "All public panicking functions have specification theorems.",
        "Preconditions are minimal — they only exclude genuinely unsafe inputs.",
    ),
    forbidden_actions=(
        "Do not edit Rust source files or generated Lean files (Code/Funs.lean, Code/Types.lean).",
        "Do not report success if any quality criterion fails.",
    ),
    expected_outputs=(
        'JSON with key "proof_quality_pass": true/false.',
        'JSON with keys "panic_freedom_pass", "precondition_appropriate", "postcondition_correct", "coverage_pass": true/false each.',
        'JSON with key "notes": a human-readable summary of findings, including specific issues found.',
    ),
)

SUBAGENT_SKILLS: dict[str, SubagentSkill] = {
    _WRITE_RUST_TESTS_SKILL.tool_name: _WRITE_RUST_TESTS_SKILL,
    _WRITE_RUST_PROPERTY_TESTS_SKILL.tool_name: _WRITE_RUST_PROPERTY_TESTS_SKILL,
    _ADD_HAX_ANNOTATIONS_SKILL.tool_name: _ADD_HAX_ANNOTATIONS_SKILL,
    _AENEAS_INIT_SUBAGENT_SKILL.tool_name: _AENEAS_INIT_SUBAGENT_SKILL,
    _LEAN_EVALUATION_UNCLOSED_GOALS_SKILL.tool_name: _LEAN_EVALUATION_UNCLOSED_GOALS_SKILL,
    _LEAN_EVALUATION_PROOF_QUALITY_SKILL.tool_name: _LEAN_EVALUATION_PROOF_QUALITY_SKILL,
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
AENEAS_INIT_SUBAGENT_SKILL_TEXT = get_subagent_skill_instruction(
    "aeneas_init_subagent"
)
LEAN_EVALUATION_UNCLOSED_GOALS_SKILL_TEXT = get_subagent_skill_instruction(
    "lean_evaluation_unclosed_goals"
)
LEAN_EVALUATION_PROOF_QUALITY_SKILL_TEXT = get_subagent_skill_instruction(
    "lean_evaluation_proof_quality"
)
__all__ = [
    "AENEAS_INIT_SUBAGENT_SKILL_TEXT",
    "LEAN_EVALUATION_UNCLOSED_GOALS_SKILL_TEXT",
    "LEAN_EVALUATION_PROOF_QUALITY_SKILL_TEXT",
    "SUBAGENT_SKILLS",
    "SUBAGENT_WRITE_RUST_PROPERTY_TESTS_SKILL_TEXT",
    "SUBAGENT_WRITE_RUST_TESTS_SKILL_TEXT",
    "SUBAGENT_ADD_HAX_ANNOTATIONS_SKILL_TEXT",
    "SubagentSkill",
    "get_subagent_skill_instruction",
]
