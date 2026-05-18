import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from src.benchmark.aeneas_util import (
    _copy_cached_aeneas_packages,
    aeneas_init,
    create_file_structure_aeneas,
    ensure_aeneas_mcp_project_shell,
)


def _make_aeneas_cache(root: Path, *packages: str) -> Path:
    cache = root / "cache" / "packages"
    for package in packages:
        package_dir = cache / package
        package_dir.mkdir(parents=True)
        (package_dir / "lakefile.lean").write_text(f"-- {package}\n", encoding="utf-8")
    return cache


def test_copy_cached_aeneas_packages_links_package_dirs(tmp_path: Path) -> None:
    cache = _make_aeneas_cache(tmp_path, "mathlib", "Qq")
    project = tmp_path / "bench"
    output: list[str] = []

    with patch("src.benchmark.aeneas_util.AENEAS_LAKE_PACKAGES_CACHE", cache):
        status = _copy_cached_aeneas_packages(project, output.append)

    packages_dir = project / "proofs" / ".lake" / "packages"
    assert (packages_dir / "mathlib" / "lakefile.lean").read_text(encoding="utf-8") == (
        "-- mathlib\n"
    )
    assert (packages_dir / "Qq" / "lakefile.lean").read_text(encoding="utf-8") == "-- Qq\n"
    assert status["cache_available"] is True
    assert set(status["package_modes"]) == {"mathlib", "Qq"}
    assert all(
        mode in {"symlinked", "junction", "copied"} for mode in status["package_modes"].values()
    )
    assert any("Aeneas package cache ready" in line for line in output)


def test_copy_cached_aeneas_packages_copies_when_link_unavailable(tmp_path: Path) -> None:
    cache = _make_aeneas_cache(tmp_path, "mathlib")
    project = tmp_path / "bench"

    with (
        patch("src.benchmark.aeneas_util.AENEAS_LAKE_PACKAGES_CACHE", cache),
        patch("src.benchmark.aeneas_util._try_link_directory", return_value=None),
    ):
        status = _copy_cached_aeneas_packages(project, None)

    package_dir = project / "proofs" / ".lake" / "packages" / "mathlib"
    assert (package_dir / "lakefile.lean").exists()
    assert status["package_modes"]["mathlib"] == "copied"


def test_aeneas_init_populates_cached_packages(tmp_path: Path) -> None:
    cache = _make_aeneas_cache(tmp_path, "mathlib")
    toolchain_dir = tmp_path / "toolchain" / "backends" / "lean"
    toolchain_dir.mkdir(parents=True)
    (toolchain_dir / "lean-toolchain").write_text(
        "leanprover/lean4:v4.28.0-rc1\n", encoding="utf-8"
    )

    async def fake_run_cmd(*_args: object, **_kwargs: object) -> dict[str, object]:
        return {"exit_code": 0, "stdout": "", "stderr": ""}

    with (
        patch("src.benchmark.aeneas_util.AENEAS_LAKE_PACKAGES_CACHE", cache),
        patch("src.benchmark.aeneas_util.AENEAS_TOOLCHAIN_DIR", str(tmp_path / "toolchain") + "/"),
        patch("src.benchmark.aeneas_util.cargo_crate_name", return_value="Prime"),
        patch("src.benchmark.aeneas_util.run_cmd", fake_run_cmd),
    ):
        asyncio.run(aeneas_init(tmp_path, lambda _line: None))

    assert (tmp_path / "proofs" / ".lake" / "packages" / "mathlib").exists()
    assert (tmp_path / "proofs" / "lean-toolchain").exists()
    manifest = json.loads((tmp_path / "proofs" / "lake-manifest.json").read_text())
    assert manifest["name"] == "Prime"
    assert manifest["packages"][0]["name"] == "aeneas"
    assert manifest["packages"][0]["type"] == "path"


def test_create_file_structure_aeneas_writes_matching_path_manifest(tmp_path: Path) -> None:
    toolchain = tmp_path / "toolchain"
    lean_dir = toolchain / "backends" / "lean"
    lean_dir.mkdir(parents=True)
    (lean_dir / "lean-toolchain").write_text("leanprover/lean4:v4.28.0-rc1\n", encoding="utf-8")
    (lean_dir / "lake-manifest.json").write_text(
        json.dumps(
            {
                "version": "1.1.0",
                "packagesDir": ".lake/packages",
                "packages": [
                    {
                        "url": "https://github.com/leanprover-community/mathlib4.git",
                        "type": "git",
                        "subDir": None,
                        "scope": "",
                        "rev": "abc123",
                        "name": "mathlib",
                        "manifestFile": "lake-manifest.json",
                        "inputRev": "v4.28.0-rc1",
                        "inherited": False,
                        "configFile": "lakefile.lean",
                    }
                ],
                "name": "aeneas",
                "lakeDir": ".lake",
            }
        ),
        encoding="utf-8",
    )

    with patch("src.benchmark.aeneas_util.AENEAS_TOOLCHAIN_DIR", str(toolchain) + "/"):
        create_file_structure_aeneas("demo_crate", tmp_path)

    manifest = json.loads((tmp_path / "proofs" / "lake-manifest.json").read_text())
    assert manifest["name"] == "demo_crate"
    assert manifest["packages"][0] == {
        "type": "path",
        "scope": "",
        "name": "aeneas",
        "manifestFile": "lake-manifest.json",
        "inherited": False,
        "dir": str(lean_dir.resolve(strict=False)),
        "configFile": "lakefile.lean",
    }
    assert manifest["packages"][1]["name"] == "mathlib"
    assert manifest["packages"][1]["inherited"] is True


def test_ensure_aeneas_mcp_project_shell_creates_minimal_project(tmp_path: Path) -> None:
    toolchain = tmp_path / "toolchain"
    lean_dir = toolchain / "backends" / "lean"
    lean_dir.mkdir(parents=True)
    (lean_dir / "lean-toolchain").write_text("leanprover/lean4:v4.28.0-rc1\n", encoding="utf-8")

    workspace = tmp_path / "bench"
    workspace.mkdir()
    (workspace / "Cargo.toml").write_text(
        '[package]\nname = "demo-crate"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )

    with patch("src.benchmark.aeneas_util.AENEAS_TOOLCHAIN_DIR", str(toolchain) + "/"):
        ensure_aeneas_mcp_project_shell(workspace)

    proofs = workspace / "proofs"
    assert (proofs / "lean-toolchain").read_text(encoding="utf-8") == (
        "leanprover/lean4:v4.28.0-rc1\n"
    )
    assert 'require aeneas from "' in (proofs / "lakefile.lean").read_text(encoding="utf-8")
    assert (
        (proofs / "demo_crate.lean")
        .read_text(encoding="utf-8")
        .startswith("-- Aeneas workspace prewarm")
    )
    manifest = json.loads((proofs / "lake-manifest.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "demo_crate"
