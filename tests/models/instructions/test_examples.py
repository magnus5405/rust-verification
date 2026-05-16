"""Tests that example snippets are correctly concatenated."""

from src.benchmark.instructions.examples import (
    NATURAL_LANGUAGE_EXAMPLE_ARRAY_AENEAS,
    NATURAL_LANGUAGE_EXAMPLE_ARRAY_HAX,
    NATURAL_LANGUAGE_EXAMPLE_SQUARE_AENEAS,
    NATURAL_LANGUAGE_EXAMPLE_SQUARE_HAX,
    RUST_CODE_EXAMPLE_ARRAY_AENEAS,
    RUST_CODE_EXAMPLE_ARRAY_HAX,
    RUST_CODE_EXAMPLE_COUNTDOWN_HAX,
    RUST_CODE_EXAMPLE_INVARIANT_AENEAS,
    RUST_CODE_EXAMPLE_INVARIANT_HAX,
    RUST_CODE_EXAMPLE_SQUARE_AENEAS,
    RUST_CODE_EXAMPLE_SQUARE_HAX,
    double_curly_braces,
)
from src.benchmark.instructions.Examples import (
    AENEAS_PROOF_ARRAY,
    AENEAS_PROOF_INVARIANT,
    AENEAS_PROOF_SQUARE,
    CODE_ARRAY,
    CODE_INVARIANT,
    CODE_INVARIANT_AENEAS,
    CODE_SQUARE,
    CODE_TERMINATION,
    HAX_ANNOTAIONS_TERMINATION,
    HAX_ANNOTATIONS_ARRAY,
    HAX_ANNOTATIONS_INVARIANT,
    HAX_ANNOTATIONS_SQUARE,
    IDEA_IF_HAX_ANNOTATIONS_INVARIANT,
    IDEA_OF_AENEAS_AENEAS_PROOF_ARRAY,
    IDEA_OF_AENEAS_PROOF_INVARIANT,
    IDEA_OF_AENEAS_PROOF_SQUARE,
    IDEA_OF_HAX_ANNOTATIONS_ARRAY,
    IDEA_OF_HAX_ANNOTATIONS_SQUARE,
    IDEA_OF_HAX_COUNTDOWN,
    PROP_TESTS_COUNTDOWN,
    PROP_TESTS_DIVISOR_WHILE_LOOP_AENEAS,
    PROP_TESTS_INVARIANT_HAX,
    PROP_TESTS_SQUARE,
    PROPERTY_TESTS_ARRAY,
    UNIT_TESTS_ARRAY,
    UNIT_TESTS_COUNTDOWN,
    UNIT_TESTS_DIVISOR_WHILE_LOOP_AENEAS,
    UNIT_TESTS_INVARIANT_HAX,
    UNIT_TESTS_SQUARE,
)


def test_examples_include_their_full_payloads() -> None:
    """Rendered examples should preserve code, tests, proof material, and explanation."""
    expected_parts = {
        RUST_CODE_EXAMPLE_ARRAY_HAX: (
            CODE_ARRAY,
            UNIT_TESTS_ARRAY,
            PROPERTY_TESTS_ARRAY,
            HAX_ANNOTATIONS_ARRAY,
            IDEA_OF_HAX_ANNOTATIONS_ARRAY,
        ),
        NATURAL_LANGUAGE_EXAMPLE_ARRAY_HAX: (
            CODE_ARRAY,
            UNIT_TESTS_ARRAY,
            PROPERTY_TESTS_ARRAY,
            HAX_ANNOTATIONS_ARRAY,
            IDEA_OF_HAX_ANNOTATIONS_ARRAY,
        ),
        RUST_CODE_EXAMPLE_SQUARE_HAX: (
            CODE_SQUARE,
            UNIT_TESTS_SQUARE,
            PROP_TESTS_SQUARE,
            HAX_ANNOTATIONS_SQUARE,
            IDEA_OF_HAX_ANNOTATIONS_SQUARE,
        ),
        NATURAL_LANGUAGE_EXAMPLE_SQUARE_HAX: (
            CODE_SQUARE,
            UNIT_TESTS_SQUARE,
            PROP_TESTS_SQUARE,
            HAX_ANNOTATIONS_SQUARE,
            IDEA_OF_HAX_ANNOTATIONS_SQUARE,
        ),
        RUST_CODE_EXAMPLE_INVARIANT_HAX: (
            CODE_INVARIANT,
            UNIT_TESTS_INVARIANT_HAX,
            PROP_TESTS_INVARIANT_HAX,
            HAX_ANNOTATIONS_INVARIANT,
            IDEA_IF_HAX_ANNOTATIONS_INVARIANT,
        ),
        RUST_CODE_EXAMPLE_COUNTDOWN_HAX: (
            CODE_TERMINATION,
            UNIT_TESTS_COUNTDOWN,
            PROP_TESTS_COUNTDOWN,
            HAX_ANNOTAIONS_TERMINATION,
            IDEA_OF_HAX_COUNTDOWN,
        ),
        RUST_CODE_EXAMPLE_ARRAY_AENEAS: (
            CODE_ARRAY,
            UNIT_TESTS_ARRAY,
            PROPERTY_TESTS_ARRAY,
            AENEAS_PROOF_ARRAY,
            IDEA_OF_AENEAS_AENEAS_PROOF_ARRAY,
        ),
        NATURAL_LANGUAGE_EXAMPLE_ARRAY_AENEAS: (
            CODE_ARRAY,
            UNIT_TESTS_ARRAY,
            PROPERTY_TESTS_ARRAY,
            AENEAS_PROOF_ARRAY,
            IDEA_OF_AENEAS_AENEAS_PROOF_ARRAY,
        ),
        RUST_CODE_EXAMPLE_SQUARE_AENEAS: (
            CODE_SQUARE,
            UNIT_TESTS_SQUARE,
            PROP_TESTS_SQUARE,
            AENEAS_PROOF_SQUARE,
            IDEA_OF_AENEAS_PROOF_SQUARE,
        ),
        NATURAL_LANGUAGE_EXAMPLE_SQUARE_AENEAS: (
            CODE_SQUARE,
            UNIT_TESTS_SQUARE,
            PROP_TESTS_SQUARE,
            AENEAS_PROOF_SQUARE,
            IDEA_OF_AENEAS_PROOF_SQUARE,
        ),
        RUST_CODE_EXAMPLE_INVARIANT_AENEAS: (
            CODE_INVARIANT_AENEAS,
            UNIT_TESTS_DIVISOR_WHILE_LOOP_AENEAS,
            PROP_TESTS_DIVISOR_WHILE_LOOP_AENEAS,
            AENEAS_PROOF_INVARIANT,
            IDEA_OF_AENEAS_PROOF_INVARIANT,
        ),
    }

    for example, parts in expected_parts.items():
        for part in parts:
            assert double_curly_braces(part) in example


def test_aeneas_invariant_example_includes_loop_specific_guidance() -> None:
    """The loop example should carry the reasoning needed to reuse the pattern."""
    assert "loop.spec_decr_nat" in RUST_CODE_EXAMPLE_INVARIANT_AENEAS
    assert "Choose the measure `x1.val`" in RUST_CODE_EXAMPLE_INVARIANT_AENEAS
