"""Shared prompt examples and snippet helpers for benchmark instructions."""

from __future__ import annotations

from src.benchmark.instructions.Examples import (
    CODE_ARRAY,
    CODE_SQUARE,
    CODE_INVARIANT,
    CODE_INVARIANT_AENEAS,
    CODE_TERMINATION,
    HAX_ANNOTATIONS_ARRAY,
    HAX_ANNOTATIONS_SQUARE,
    HAX_ANNOTATIONS_INVARIANT,
    HAX_ANNOTAIONS_TERMINATION,
    IDEA_OF_HAX_ANNOTATIONS_ARRAY,
    IDEA_OF_HAX_ANNOTATIONS_SQUARE,
    IDEA_IF_HAX_ANNOTATIONS_INVARIANT,
    IDEA_OF_HAX_COUNTDOWN,
    AENEAS_PROOF_ARRAY,
    AENEAS_PROOF_SQUARE,
    AENEAS_PROOF_INVARIANT,
    AENEAS_PROOF_RECURSIVE,
    CODE_FOR_LOOP,
    AENEAS_PROOF_FOR_LOOP_TEMPLATE,
    IDEA_OF_AENEAS_PROOF_FOR_LOOP_TEMPLATE,
    IDEA_OF_AENEAS_AENEAS_PROOF_ARRAY,
    IDEA_OF_AENEAS_PROOF_SQUARE,
    IDEA_OF_AENEAS_PROOF_INVARIANT,
    IDEA_OF_AENEAS_PROOF_RECURSIVE,
    UNIT_TESTS_ARRAY,
    PROPERTY_TESTS_ARRAY,
    UNIT_TESTS_SQUARE,
    PROP_TESTS_SQUARE,
    UNIT_TESTS_DIVISOR_WHILE_LOOP_AENEAS,
    PROP_TESTS_DIVISOR_WHILE_LOOP_AENEAS,
    PROP_TESTS_INVARIANT_HAX,
    UNIT_TESTS_INVARIANT_HAX,
    UNIT_TESTS_COUNTDOWN,
    PROP_TESTS_COUNTDOWN,
)


def double_curly_braces(s: str) -> str:
    """Escape braces for safe embedding inside f-strings."""
    return s.replace("{", "{{").replace("}", "}}")


RUST_CODE_EXAMPLE_ARRAY_HAX = f"""\
Rust Code Example:
```rs
{double_curly_braces(CODE_ARRAY)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(UNIT_TESTS_ARRAY)}
```
Add property tests:
```rs
{double_curly_braces(PROPERTY_TESTS_ARRAY)}
```
Add hax annotations to ensure this function is safe and does not panic:
```rs
{double_curly_braces(HAX_ANNOTATIONS_ARRAY)}
```
Proof idea:
{double_curly_braces(IDEA_OF_HAX_ANNOTATIONS_ARRAY)}
Run `cargo_hax_into_lean` to translate to Lean.
Then run `lake_build` to verify the proof.
"""

RUST_CODE_EXAMPLE_SQUARE_HAX = f"""\
Rust Code Example:
```rs
{double_curly_braces(CODE_SQUARE)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(UNIT_TESTS_SQUARE)}
```
Add property tests that :
```rs
{double_curly_braces(PROP_TESTS_SQUARE)}
```
Add hax annotations:
```rs
{double_curly_braces(HAX_ANNOTATIONS_SQUARE)}
```
Proof idea:
{double_curly_braces(IDEA_OF_HAX_ANNOTATIONS_SQUARE)}
Run `cargo_hax_into_lean` to translate to Lean.
Then run `lake_build` to verify the proof.
"""

NATURAL_LANGUAGE_EXAMPLE_ARRAY_HAX = f"""\
Natural Language Example:
"Generate a function that takes an array of u8 and an index, and returns the element at that index."
Generate Rust Code:
```rs
{double_curly_braces(CODE_ARRAY)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(UNIT_TESTS_ARRAY)}
```
Add property tests that :
```rs
{double_curly_braces(PROPERTY_TESTS_ARRAY)}
```
Add hax annotations:
```rs
{double_curly_braces(HAX_ANNOTATIONS_ARRAY)}
```
Proof idea:
{double_curly_braces(IDEA_OF_HAX_ANNOTATIONS_ARRAY)}
Run `cargo_hax_into_lean` to translate to Lean.
Then run `lake_build` to verify the proof.
"""

NATURAL_LANGUAGE_EXAMPLE_SQUARE_HAX = f"""\
Natural Language Example:
"Generate a function that takes a u8 and returns its square."
Generate Rust Code:
```
{double_curly_braces(CODE_SQUARE)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```
{double_curly_braces(UNIT_TESTS_SQUARE)}
```
Add property tests:
```rs
{double_curly_braces(PROP_TESTS_SQUARE)}
```
Add hax annotations:
```
{double_curly_braces(HAX_ANNOTATIONS_SQUARE)}
```
Proof idea:
{double_curly_braces(IDEA_OF_HAX_ANNOTATIONS_SQUARE)}
Run `cargo_hax_into_lean` to translate to Lean.
Then run `lake_build` to verify the proof.
"""

RUST_CODE_EXAMPLE_ARRAY_AENEAS = f"""\
Rust Code Example:
```rs
{double_curly_braces(CODE_ARRAY)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(UNIT_TESTS_ARRAY)}
```
Add property tests:
```rs
{double_curly_braces(PROPERTY_TESTS_ARRAY)}
```
Add Aeneas Lean proof to ensure this function is safe and does not panic:
```rs
{double_curly_braces(AENEAS_PROOF_ARRAY)}
```
Proof idea:
{double_curly_braces(IDEA_OF_AENEAS_AENEAS_PROOF_ARRAY)}
Then run `lake_build` to verify the proof.
"""

RUST_CODE_EXAMPLE_SQUARE_AENEAS = f"""\
Rust Code Example:
```rs
{double_curly_braces(CODE_SQUARE)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(UNIT_TESTS_SQUARE)}
```
Add property tests:
```rs
{double_curly_braces(PROP_TESTS_SQUARE)}
```
Add Aeneas Lean proof to ensure this function is safe and does not panic:
```rs
{double_curly_braces(AENEAS_PROOF_SQUARE)}
```
Proof idea:
{double_curly_braces(IDEA_OF_AENEAS_PROOF_SQUARE)}
Then run `lake_build` to verify the proof.
"""

RUST_CODE_EXAMPLE_INVARIANT_HAX = f"""\
Rust Code Example:
```rs
{double_curly_braces(CODE_INVARIANT)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(UNIT_TESTS_INVARIANT_HAX)}
```
Add property tests that:
```rs
{double_curly_braces(PROP_TESTS_INVARIANT_HAX)}
```
Add hax annotations:
```rs
{double_curly_braces(HAX_ANNOTATIONS_INVARIANT)}
```
Proof idea:
{double_curly_braces(IDEA_IF_HAX_ANNOTATIONS_INVARIANT)}
Run `cargo_hax_into_lean` to translate to Lean.
Then run `lake_build` to verify the proof.
"""

RUST_CODE_EXAMPLE_INVARIANT_AENEAS = f"""\
Rust Code Example:
```rs
{double_curly_braces(CODE_INVARIANT_AENEAS)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(UNIT_TESTS_DIVISOR_WHILE_LOOP_AENEAS)}
```
Add property tests that :
```rs
{double_curly_braces(PROP_TESTS_DIVISOR_WHILE_LOOP_AENEAS)}
```
Add Aeneas Lean proof to ensure this function is safe and does not panic:
```rs
{double_curly_braces(AENEAS_PROOF_INVARIANT)}
```
Proof idea:
{double_curly_braces(IDEA_OF_AENEAS_PROOF_INVARIANT)}
Then run `lake_build` to verify the proof.
"""

RUST_CODE_EXAMPLE_RECURSIVE_AENEAS = f"""\
Recursive Aeneas Proof Example:
```lean
{double_curly_braces(AENEAS_PROOF_RECURSIVE)}
```
Proof idea:
{double_curly_braces(IDEA_OF_AENEAS_PROOF_RECURSIVE)}
"""

RUST_CODE_EXAMPLE_FOR_LOOP_AENEAS = f"""\
For-Loop Aeneas Template Example:
Rust Code:
```rs
{double_curly_braces(CODE_FOR_LOOP)}
```
Proof template:
```lean
{double_curly_braces(AENEAS_PROOF_FOR_LOOP_TEMPLATE)}
```
Proof idea:
{double_curly_braces(IDEA_OF_AENEAS_PROOF_FOR_LOOP_TEMPLATE)}
"""

RUST_CODE_EXAMPLE_COUNTDOWN_HAX = f"""\
Rust Code Example:
```rs
{double_curly_braces(CODE_TERMINATION)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(UNIT_TESTS_COUNTDOWN)}
```
Add property tests that:
```rs
{double_curly_braces(PROP_TESTS_COUNTDOWN)}
```
Add hax annotations:
```rs
{double_curly_braces(HAX_ANNOTAIONS_TERMINATION)}
```
Proof idea:
{double_curly_braces(IDEA_OF_HAX_COUNTDOWN)}
Run `cargo_hax_into_lean` to translate to Lean.
Then run `lake_build` to verify the proof.
"""

NATURAL_LANGUAGE_EXAMPLE_ARRAY_AENEAS = f"""\
Natural Language Example:
"Generate a function that takes an array of u8 and an index, and returns the element at that index."
Generate Rust Code:
```rs
{double_curly_braces(CODE_ARRAY)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```rs
{double_curly_braces(UNIT_TESTS_ARRAY)}
```
Add property tests:
```rs
{double_curly_braces(PROPERTY_TESTS_ARRAY)}
```
Add Aeneas Lean proof to ensure this function is safe and does not panic:
```rs
{double_curly_braces(AENEAS_PROOF_ARRAY)}
```
Proof idea:
{double_curly_braces(IDEA_OF_AENEAS_AENEAS_PROOF_ARRAY)}
Then run `lake_build` to verify the proof.
"""

NATURAL_LANGUAGE_EXAMPLE_SQUARE_AENEAS = f"""\
Natural Language Example:
"Generate a function that takes a u8 and returns its square."
Generate Rust Code:
```
{double_curly_braces(CODE_SQUARE)}
```
Add unit tests that cover normal cases, edge cases, and failure modes:
```
{double_curly_braces(UNIT_TESTS_SQUARE)}
```
Add property tests:
```rs
{double_curly_braces(PROP_TESTS_SQUARE)}
```
Add Aeneas Lean proof to ensure this function is safe and does not panic:
```
{double_curly_braces(AENEAS_PROOF_SQUARE)}
```
Proof idea:
{double_curly_braces(IDEA_OF_AENEAS_PROOF_SQUARE)}
Then run `lake_build` to verify the proof.
"""

__all__ = [
    "double_curly_braces",
    "CODE_ARRAY",
    "CODE_SQUARE",
    "CODE_INVARIANT",
    "CODE_INVARIANT_AENEAS",
    "CODE_TERMINATION",
    "CODE_FOR_LOOP",
    "HAX_ANNOTATIONS_ARRAY",
    "HAX_ANNOTATIONS_SQUARE",
    "HAX_ANNOTATIONS_INVARIANT",
    "HAX_ANNOTAIONS_TERMINATION",
    "IDEA_OF_HAX_ANNOTATIONS_ARRAY",
    "IDEA_OF_HAX_ANNOTATIONS_SQUARE",
    "IDEA_IF_HAX_ANNOTATIONS_INVARIANT",
    "IDEA_OF_HAX_COUNTDOWN",
    "AENEAS_PROOF_ARRAY",
    "AENEAS_PROOF_SQUARE",
    "AENEAS_PROOF_INVARIANT",
    "AENEAS_PROOF_RECURSIVE",
    "AENEAS_PROOF_FOR_LOOP_TEMPLATE",
    "IDEA_OF_AENEAS_AENEAS_PROOF_ARRAY",
    "IDEA_OF_AENEAS_PROOF_SQUARE",
    "IDEA_OF_AENEAS_PROOF_INVARIANT",
    "IDEA_OF_AENEAS_PROOF_RECURSIVE",
    "IDEA_OF_AENEAS_PROOF_FOR_LOOP_TEMPLATE",
    "NATURAL_LANGUAGE_EXAMPLE_ARRAY_HAX",
    "NATURAL_LANGUAGE_EXAMPLE_SQUARE_HAX",
    "RUST_CODE_EXAMPLE_ARRAY_HAX",
    "RUST_CODE_EXAMPLE_SQUARE_HAX",
    "NATURAL_LANGUAGE_EXAMPLE_ARRAY_AENEAS",
    "NATURAL_LANGUAGE_EXAMPLE_SQUARE_AENEAS",
    "RUST_CODE_EXAMPLE_ARRAY_AENEAS",
    "RUST_CODE_EXAMPLE_SQUARE_AENEAS",
    "RUST_CODE_EXAMPLE_INVARIANT_HAX",
    "RUST_CODE_EXAMPLE_INVARIANT_AENEAS",
    "RUST_CODE_EXAMPLE_RECURSIVE_AENEAS",
    "RUST_CODE_EXAMPLE_FOR_LOOP_AENEAS",
    "RUST_CODE_EXAMPLE_COUNTDOWN_HAX",
    "UNIT_TESTS_ARRAY",
    "PROPERTY_TESTS_ARRAY",
    "UNIT_TESTS_SQUARE",
    "PROP_TESTS_SQUARE",
    "UNIT_TESTS_DIVISOR_WHILE_LOOP_AENEAS",
    "PROP_TESTS_DIVISOR_WHILE_LOOP_AENEAS",
    "PROP_TESTS_INVARIANT_HAX",
    "UNIT_TESTS_INVARIANT_HAX",
    "UNIT_TESTS_COUNTDOWN",
    "PROP_TESTS_COUNTDOWN",
]
