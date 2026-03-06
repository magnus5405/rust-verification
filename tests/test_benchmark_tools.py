"""Tests for benchmark tool helpers."""

from pathlib import Path

from src.benchmarks.tools import _default_lake_dir, _ensure_hax_lakefile


def test_default_lake_dir_prefers_hax_output(tmp_path: Path) -> None:
    """lake build should default to proofs/lean when Hax output exists there."""
    hax_dir = tmp_path / "proofs" / "lean" / "extraction"
    hax_dir.mkdir(parents=True)

    assert _default_lake_dir(tmp_path, "proofs") == tmp_path / "proofs" / "lean"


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
        'defaultTargets = ["demo_crate"]\n\n'
        '[[lean_lib]]\n'
        'name = "demo_crate"\n\n'
        '[[require]]\n'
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