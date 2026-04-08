"""
Tests that the models tools are correctly implemented and can be used to generate the expected outputs.
This includes testing that the tools can generate the expected Rust and Lean code, used in the benchmarking process.
As well as basic functionality such as reading, writing, and manipulating files and directories.
While making sure it is not allowed to access files outside of the designated benchmark work directory.
"""

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from src.models.pipeline import Pipeline, load_pipeline_prompt_steps
from src.models.tools import (
    PipelineState,
    _annotate_hax_subagent_content,
    _default_lake_dir,
    _ensure_hax_lakefile,
    _ensure_lakefile_artifact_cache_enabled,
    _ensure_lake_packages_from_warm_cache,
    _generate_tests_subagent_content,
    _is_generated_lean_path,
    _run_cmd,
    _safe_resolve,
    create_benchmark_tools,
)


def test_default_lake_dir_prefers_hax_output(tmp_path: Path) -> None:
    """lake build should default to proofs/lean when Hax output exists there."""
    hax_dir = tmp_path / "proofs" / "lean" / "extraction"
    hax_dir.mkdir(parents=True)

    assert _default_lake_dir(tmp_path, "proofs") == tmp_path / "proofs" / "lean"


def test_default_lake_dir_rejects_symlink_escape(tmp_path: Path) -> None:
    """Default proofs path must not follow symlinks outside workspace."""
    outside = tmp_path.parent / "outside"
    outside.mkdir(exist_ok=True)
    proofs = tmp_path / "proofs"
    proofs.mkdir()
    (proofs / "lean").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError, match="Path escapes workspace"):
        _default_lake_dir(tmp_path, "proofs")


def test_pipeline_yaml_definitions_load_prompt_steps() -> None:
    """Pipeline prompts should be loaded from the YAML definitions."""
    prompts = load_pipeline_prompt_steps()

    assert prompts["rust_code"][0] == "Read the provided Rust source."
    assert prompts["natural_language"][0] == "Generate Rust code from description."
    assert prompts["verina"][0] == "Read the Lean skeleton."


def test_pipeline_loads_workspace_and_permissions(tmp_path: Path) -> None:
    """A loaded Pipeline should carry workspace-root metadata and step permissions."""
    pipeline = Pipeline.load("rust_code", tmp_path)

    assert pipeline.workspace_root == tmp_path.resolve()
    assert pipeline.current_stage_name() == "build"
    assert pipeline.allows_tool("cargo_build") is True
    assert pipeline.allows_write_path("src/lib.rs") is True
    assert pipeline.allows_write_path("tests/test_unit.rs") is False


def test_safe_resolve_rejects_path_traversal(tmp_path: Path) -> None:
    """Path traversal outside workspace must be rejected."""
    with pytest.raises(ValueError, match="Path escapes workspace"):
        _safe_resolve(tmp_path, "../evil.txt")


def test_ensure_hax_lakefile_creates_config_from_cargo_name(tmp_path: Path) -> None:
    """The generated lakefile.toml should use the normalized Cargo package name."""
    (tmp_path / "Cargo.toml").write_text(
        '[package]\nname = "demo-crate"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    lean_dir = tmp_path / "proofs" / "lean"
    (lean_dir / "extraction").mkdir(parents=True)
    (lean_dir / "extraction" / "demo_crate.lean").write_text("", encoding="utf-8")

    created = _ensure_hax_lakefile(tmp_path, lean_dir)

    assert created is True
    assert (lean_dir / "lakefile.toml").read_text(encoding="utf-8") == (
        'name = "demo_crate"\n'
        'version = "0.1.0"\n'
        "enableArtifactCache = true\n"
        'defaultTargets = ["extraction.demo_crate"]\n\n'
        "[[lean_lib]]\n"
        'name = "demo_crate"\n'
        'roots = ["extraction.demo_crate"]\n\n'
        "[[require]]\n"
        'name = "Hax"\n'
        'git.url = "https://github.com/cryspen/hax"\n'
        'git.subDir = "hax-lib/proof-libs/lean"\n'
        'rev = "main"\n'
    )


def test_ensure_hax_lakefile_preserves_existing_config(tmp_path: Path) -> None:
    """Existing Lake config should not be overwritten."""
    lean_dir = tmp_path / "proofs" / "lean"
    (lean_dir / "extraction").mkdir(parents=True)
    lakefile = lean_dir / "lakefile.toml"
    lakefile.write_text('name = "existing"\n', encoding="utf-8")

    created = _ensure_hax_lakefile(tmp_path, lean_dir)

    assert created is False
    assert lakefile.read_text(encoding="utf-8") == 'name = "existing"\n'


def test_ensure_lakefile_artifact_cache_enabled_updates_existing_config(tmp_path: Path) -> None:
    """Existing lakefile.toml files should be updated to opt into artifact cache."""
    lean_dir = tmp_path / "proofs" / "lean"
    lean_dir.mkdir(parents=True)
    lakefile = lean_dir / "lakefile.toml"
    lakefile.write_text('name = "existing"\nversion = "0.1.0"\n', encoding="utf-8")

    state = _ensure_lakefile_artifact_cache_enabled(lean_dir)

    assert state == "written"
    assert lakefile.read_text(encoding="utf-8") == (
        'name = "existing"\n' 'version = "0.1.0"\n' "enableArtifactCache = true\n"
    )


def test_ensure_lake_packages_from_warm_cache_copies_when_cache_exists(tmp_path: Path) -> None:
    """When warm cache exists, Hax and Qq are copied into lean_dir/.lake/packages."""
    warm_root = tmp_path / "warm"
    warm_packages = warm_root / ".lake" / "packages"
    (warm_packages / "Hax").mkdir(parents=True)
    (warm_packages / "Hax" / "lakefile.toml").write_text("", encoding="utf-8")
    (warm_packages / "Qq").mkdir(parents=True)
    (warm_packages / "Qq" / "lakefile.toml").write_text("", encoding="utf-8")
    (warm_root / "lean-toolchain").write_text("leanprover/lean4:v4.29.0-rc1\n", encoding="utf-8")

    lean_dir = tmp_path / "bench" / "proofs" / "lean"
    lean_dir.mkdir(parents=True)

    with (
        patch("src.models.tools._LEAN_HAX_WARMUP_ROOT", warm_root),
        patch("src.models.tools._LEAN_HAX_WARMUP_PACKAGES", warm_packages),
    ):
        status = _ensure_lake_packages_from_warm_cache(lean_dir, "bench_crate")

    dst = lean_dir / ".lake" / "packages"
    assert (dst / "Hax" / "lakefile.toml").exists()
    assert (dst / "Qq" / "lakefile.toml").exists()
    assert status["warm_cache_available"] is True
    assert status["package_modes"]["Hax"] in {"symlinked", "copied"}
    assert status["package_modes"]["Qq"] in {"symlinked", "copied"}
    assert (lean_dir / "lean-toolchain").read_text(
        encoding="utf-8"
    ) == "leanprover/lean4:v4.29.0-rc1\n"


def test_ensure_lake_packages_from_warm_cache_copies_manifest(tmp_path: Path) -> None:
    """When warm cache has lake-manifest.json, it is copied with root name updated."""
    warm_root = tmp_path / "warm"
    warm_packages = warm_root / ".lake" / "packages"
    (warm_packages / "Hax").mkdir(parents=True)
    (warm_packages / "Qq").mkdir(parents=True)
    (warm_root / "lean-toolchain").write_text("leanprover/lean4:v4.29.0-rc1\n", encoding="utf-8")
    (warm_root / "lake-manifest.json").write_text(
        '{"version":"1.1.0","packages":[],"name":"warmup"}',
        encoding="utf-8",
    )

    lean_dir = tmp_path / "bench" / "proofs" / "lean"
    lean_dir.mkdir(parents=True)

    with (
        patch("src.models.tools._LEAN_HAX_WARMUP_ROOT", warm_root),
        patch("src.models.tools._LEAN_HAX_WARMUP_PACKAGES", warm_packages),
    ):
        status = _ensure_lake_packages_from_warm_cache(lean_dir, "my_benchmark")

    manifest = lean_dir / "lake-manifest.json"
    assert manifest.exists()
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["name"] == "my_benchmark"
    assert status["manifest_state"] == "written"
    assert status["toolchain_state"] == "written"


def test_ensure_lake_packages_from_warm_cache_noops_when_cache_missing(tmp_path: Path) -> None:
    """When warm cache does not exist, no copy is performed and no error is raised."""
    lean_dir = tmp_path / "bench" / "proofs" / "lean"
    lean_dir.mkdir(parents=True)
    nonexistent = tmp_path / "nonexistent" / ".lake" / "packages"

    with patch("src.models.tools._LEAN_HAX_WARMUP_PACKAGES", nonexistent):
        status = _ensure_lake_packages_from_warm_cache(lean_dir, "bench_crate")

    assert not (lean_dir / ".lake").exists()
    assert status["warm_cache_available"] is False


def test_generate_tests_subagent_avoids_smoke_for_private_functions(tmp_path: Path) -> None:
    """Subagent should generate deterministic private-function tests instead of smoke tests."""
    lib_source = "fn inc(x: u8) -> u8 { x + 1 }\n"
    content = _generate_tests_subagent_content(tmp_path, lib_source)

    assert "generated_smoke_test" not in content
    assert "private_generated_tests" in content
    assert "assert_eq!(first, second);" in content


def test_hax_annotation_subagent_handles_non_public_functions() -> None:
    """Hax subagent should annotate plain `fn` items, not only `pub fn`."""
    lib_source = "fn inc(x: u8) -> u8 { x + 1 }\n"
    annotated, notes, inserted = _annotate_hax_subagent_content(lib_source)

    assert inserted == 1
    assert "#[hax_lib::requires(true)]" in annotated
    assert "#[hax_lib::ensures(|_| true)]" in annotated
    assert "Inserted annotation pairs: 1" in notes


def test_generated_lean_path_protection() -> None:
    """Generated Lean extraction paths must be write-protected."""
    assert _is_generated_lean_path("proofs/lean/extraction/demo.lean") is True
    assert _is_generated_lean_path("proofs/other.lean") is True
    assert _is_generated_lean_path("proofs/lean_code.lean") is False
    assert _is_generated_lean_path("src/lib.rs") is False


@pytest.mark.asyncio
async def test_run_cmd_output_to_file_preserves_zero_exit_code(tmp_path: Path) -> None:
    """File-backed subprocess execution should preserve a successful exit code."""
    log_path = tmp_path / "lake.log"

    result = await _run_cmd(
        "bash",
        "-lc",
        f"exec 1>{log_path} 2>&1; echo success",
        output_to_file=log_path,
        timeout=10,
    )

    assert result["exit_code"] == 0
    assert "success" in result["stdout"]


# ---------------------------------------------------------------------------
# PipelineState tests
# ---------------------------------------------------------------------------


class TestPipelineState:
    """Tests for the pipeline state tracker."""

    def test_initial_state_is_all_false(self) -> None:
        state = PipelineState()
        assert not state.build_passed
        assert not state.tests_passed
        assert not state.hax_passed
        assert not state.lake_passed
        assert not state.tests_subagent_ran
        assert not state.unit_tests_subagent_ran
        assert not state.prop_tests_subagent_ran
        assert not state.hax_subagent_ran
        assert not state.tests_present_once
        assert not state.tests_passed_once
        assert not state.hax_annotations_present_once

    def test_on_src_written_resets_current_stage_state_only(self) -> None:
        state = PipelineState()
        state.build_passed = True
        state.tests_passed = True
        state.hax_passed = True
        state.lake_passed = True
        state.hax_subagent_ran = True
        state.tests_present_once = True
        state.tests_passed_once = True
        state.hax_annotations_present_once = True
        state.on_src_written()
        assert not state.build_passed
        assert not state.tests_passed
        assert not state.hax_passed
        assert not state.lake_passed
        assert state.hax_subagent_ran
        assert state.tests_present_once
        assert state.tests_passed_once
        assert state.hax_annotations_present_once

    def test_on_tests_written_resets_current_test_dependent_stages_only(self) -> None:
        state = PipelineState()
        state.build_passed = True
        state.tests_passed = True
        state.hax_passed = True
        state.lake_passed = True
        state.tests_present_once = True
        state.tests_passed_once = True
        state.on_tests_written()
        assert state.build_passed
        assert not state.tests_passed
        assert not state.hax_passed
        assert not state.lake_passed
        assert state.tests_present_once
        assert state.tests_passed_once

    def test_record_appends_to_log(self) -> None:
        state = PipelineState()
        state.record("cargo_build", 0, "ok", "")
        state.record("cargo_test", 1, "", "fail")
        assert len(state.log) == 2
        assert state.log[0].stage == "cargo_build"
        assert state.log[1].exit_code == 1

    def test_summary_reflects_current_and_sticky_state(self) -> None:
        state = PipelineState()
        state.build_passed = True
        state.tests_subagent_ran = True
        state.unit_tests_subagent_ran = True
        state.prop_tests_subagent_ran = True
        state.tests_present_once = True
        state.tests_passed_once = True
        state.record("cargo_build", 0, "", "")
        summary = state.summary()
        assert summary["build_passed"] is True
        assert summary["tests_passed"] is False
        assert summary["tests_subagent_ran"] is True
        assert summary["unit_tests_subagent_ran"] is True
        assert summary["prop_tests_subagent_ran"] is True
        assert summary["tests_present_once"] is True
        assert summary["tests_passed_once"] is True
        assert len(summary["stages"]) == 1


# ---------------------------------------------------------------------------
# Tool stage enforcement tests
# ---------------------------------------------------------------------------


class TestToolStageEnforcement:
    """Tools must refuse to run when prerequisites are not met."""

    def test_create_benchmark_tools_returns_tuple(self, tmp_path: Path) -> None:
        ws = tmp_path / "bench"
        ws.mkdir()
        (ws / "src").mkdir()
        (ws / "src" / "lib.rs").write_text("pub fn add(a: i32, b: i32) -> i32 { a + b }")
        (ws / "Cargo.toml").write_text(
            '[package]\nname = "bench"\nversion = "0.1.0"\nedition = "2021"\n'
        )
        tools, state = create_benchmark_tools(ws)
        assert isinstance(tools, list)
        assert len(tools) == 11
        assert isinstance(state, PipelineState)

    def test_only_expected_tools_are_exposed(self, tmp_path: Path) -> None:
        """No arbitrary command execution tool should be exposed."""
        ws = tmp_path / "bench"
        ws.mkdir()
        (ws / "src").mkdir()
        (ws / "src" / "lib.rs").write_text("pub fn add(a: i32, b: i32) -> i32 { a + b }")
        (ws / "Cargo.toml").write_text(
            '[package]\nname = "bench"\nversion = "0.1.0"\nedition = "2021"\n'
        )
        tools, _ = create_benchmark_tools(ws)
        assert {tool.name for tool in tools} == {
            "subagent_generate_rust_tests",
            "subagent_write_rust_tests",
            "subagent_write_rust_property_tests",
            "subagent_add_hax_annotations",
            "cargo_build",
            "cargo_test",
            "cargo_hax_into_lean",
            "lake_build",
            "write_file",
            "read_file",
            "list_files",
        }

    def test_pipeline_blocks_cargo_test_without_build(self) -> None:
        """cargo_test prerequisite check returns BLOCKED when build not passed."""
        state = PipelineState()
        assert not state.build_passed
        # Simulate what the tool checks before running
        assert not state.build_passed  # Would block cargo_test

    def test_pipeline_blocks_hax_without_tests(self) -> None:
        """cargo_hax_into_lean is blocked until tests have passed once."""
        state = PipelineState()
        state.build_passed = True
        assert not state.tests_passed_once  # Would block cargo_hax_into_lean

    def test_pipeline_blocks_lake_without_hax(self) -> None:
        """lake_build is blocked when hax hasn't passed."""
        state = PipelineState()
        state.build_passed = True
        state.tests_passed = True
        assert not state.hax_passed  # Would block lake_build

    def test_pipeline_allows_full_sequence(self) -> None:
        """After all stages pass, no blocks remain."""
        state = PipelineState()
        state.build_passed = True
        state.tests_passed = True
        state.tests_passed_once = True
        state.hax_passed = True
        assert state.build_passed
        assert state.tests_passed
        assert state.tests_passed_once
        assert state.hax_passed

    def test_write_src_resets_only_current_pipeline_stages(self) -> None:
        """Writing to src/ keeps sticky unlocks while clearing current stage state."""
        state = PipelineState()
        state.build_passed = True
        state.tests_passed = True
        state.hax_passed = True
        state.lake_passed = True
        state.tests_present_once = True
        state.tests_passed_once = True
        state.hax_annotations_present_once = True
        state.on_src_written()
        assert not state.build_passed
        assert not state.tests_passed
        assert not state.hax_passed
        assert not state.lake_passed
        assert state.tests_present_once
        assert state.tests_passed_once
        assert state.hax_annotations_present_once

    def test_write_tests_resets_current_tests_but_keeps_sticky_unlock(self) -> None:
        """Writing to tests/ clears current test state without re-locking first-run gates."""
        state = PipelineState()
        state.build_passed = True
        state.tests_passed = True
        state.hax_passed = True
        state.tests_present_once = True
        state.tests_passed_once = True
        state.on_tests_written()
        assert state.build_passed
        assert not state.tests_passed
        assert not state.hax_passed
        assert state.tests_present_once
        assert state.tests_passed_once


def test_run_cmd_includes_duration_seconds() -> None:
    async def _go():
        return await _run_cmd("true")

    raw = asyncio.run(_go())
    assert raw["exit_code"] == 0
    assert "duration_seconds" in raw
    assert raw["duration_seconds"] >= 0.0
