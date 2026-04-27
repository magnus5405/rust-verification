from pathlib import Path

from src.benchmark.aeneas_util import _copy_cached_aeneas_packages


def test_copy_cached_aeneas_packages_populates_proofs_lake_packages(tmp_path: Path) -> None:
    cache_pkg_dir = tmp_path / ".cache" / "aeneas" / "packages" / "Aeneas"
    cache_pkg_dir.mkdir(parents=True)
    (cache_pkg_dir / "lakefile.toml").write_text('name = "Aeneas"\n', encoding="utf-8")

    _copy_cached_aeneas_packages(tmp_path)

    copied_lakefile = tmp_path / "proofs" / ".lake" / "packages" / "Aeneas" / "lakefile.toml"
    assert copied_lakefile.exists()
    assert copied_lakefile.read_text(encoding="utf-8") == 'name = "Aeneas"\n'


def test_copy_cached_aeneas_packages_noops_when_cache_missing(tmp_path: Path) -> None:
    _copy_cached_aeneas_packages(tmp_path)

    assert not (tmp_path / "proofs" / ".lake" / "packages").exists()