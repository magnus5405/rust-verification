import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable


from src.benchmark.workspace import _REPO_ROOT
from src.models.tooldefs.helpers import cargo_crate_name, format_result, run_cmd

AENEAS_TOOLCHAIN_DIR = "/aeneas_workspace/aeneas/"
# Keep the warmed Aeneas Lake package cache off /workspaces, which may be a
# Docker Desktop bind mount on Windows.
AENEAS_LAKE_CACHE_ROOT = Path(
    os.environ.get("AENEAS_LAKE_CACHE_ROOT", "/tmp/rust-verification-aeneas-cache")
).resolve()
AENEAS_LAKE_PACKAGES_CACHE = AENEAS_LAKE_CACHE_ROOT / "packages"


def _tool_binary(name: str) -> str:
    """Resolve Aeneas toolchain binaries even when they are not on PATH."""
    path = shutil.which(name)
    if path is not None:
        return path

    bundled = {
        "charon": Path(AENEAS_TOOLCHAIN_DIR) / "charon" / "bin" / "charon",
        "aeneas": Path(AENEAS_TOOLCHAIN_DIR) / "bin" / "aeneas",
    }.get(name)
    if bundled is not None and bundled.exists():
        return str(bundled)
    return name


def _try_link_directory(src: Path, dst: Path) -> str | None:
    """Create a directory link from *dst* to *src* when the filesystem allows it."""
    try:
        dst.symlink_to(src, target_is_directory=True)
        return "symlinked"
    except OSError:
        pass

    if os.name != "nt":
        return None

    try:
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(dst), str(src)],
            check=True,
            capture_output=True,
            text=True,
        )
        return "junction"
    except (OSError, subprocess.CalledProcessError):
        return None


def _link_or_copy_cached_package(src: Path, dst: Path) -> str:
    """Make one cached Lake package available at *dst* with a fast link when possible."""
    if dst.is_symlink():
        try:
            if dst.resolve(strict=True) == src.resolve(strict=True):
                return "existing_symlink"
        except OSError:
            pass
        dst.unlink()

    if dst.exists():
        try:
            if dst.samefile(src):
                return "existing_link"
        except OSError:
            pass
        return "existing_directory" if dst.is_dir() else "blocked_existing_file"

    link_mode = _try_link_directory(src, dst)
    if link_mode is not None:
        return link_mode

    shutil.copytree(src, dst, symlinks=False)
    return "copied"


def _copy_cached_aeneas_packages(
    project_root: Path,
    on_output: Callable[[Any], Any] | None,
) -> dict[str, Any]:
    """Populate ``proofs/.lake/packages`` from the Aeneas cache when available."""
    status: dict[str, Any] = {
        "cache_available": False,
        "cache_packages_dir": "",
        "package_modes": {},
    }
    candidates = [
        AENEAS_LAKE_PACKAGES_CACHE,
        project_root / ".cache" / "aeneas" / "packages",
        _REPO_ROOT / ".cache" / "aeneas" / "packages",
        _REPO_ROOT / ".cache" / "aeneas" / "cache" / "packages",
    ]

    cache_packages_dir = next((path for path in candidates if path.is_dir()), None)
    if cache_packages_dir is None:
        if on_output is not None:
            on_output("No cached Aeneas packages found; skipping package copy.")
        return status

    proofs_packages_dir = project_root / "proofs" / ".lake" / "packages"
    proofs_packages_dir.mkdir(parents=True, exist_ok=True)
    package_dirs = sorted(
        (path for path in cache_packages_dir.iterdir() if path.is_dir()),
        key=lambda path: path.name.lower(),
    )
    status["cache_available"] = True
    status["cache_packages_dir"] = str(cache_packages_dir)

    if on_output is not None:
        on_output(
            "Preparing cached Aeneas packages from {} in {}".format(
                cache_packages_dir, proofs_packages_dir
            )
        )

    for package_dir in package_dirs:
        mode = _link_or_copy_cached_package(package_dir, proofs_packages_dir / package_dir.name)
        status["package_modes"][package_dir.name] = mode

    if on_output is not None:
        mode_counts: dict[str, int] = {}
        for mode in status["package_modes"].values():
            mode_counts[mode] = mode_counts.get(mode, 0) + 1
        summary = ", ".join(f"{mode}={count}" for mode, count in sorted(mode_counts.items()))
        on_output(f"Aeneas package cache ready ({summary or 'no packages'}).")

    return status


def _aeneas_lean_dir() -> Path:
    """Return the Lean package directory from the configured Aeneas toolchain."""
    return Path(AENEAS_TOOLCHAIN_DIR) / "backends" / "lean"


def _aeneas_lake_manifest(crate_name: str) -> dict[str, Any]:
    """Build a benchmark root manifest matching the generated Aeneas lakefile."""
    aeneas_lean_dir = _aeneas_lean_dir().resolve(strict=False)
    packages: list[dict[str, Any]] = [
        {
            "type": "path",
            "scope": "",
            "name": "aeneas",
            "manifestFile": "lake-manifest.json",
            "inherited": False,
            "dir": str(aeneas_lean_dir),
            "configFile": "lakefile.lean",
        }
    ]

    source_manifest = aeneas_lean_dir / "lake-manifest.json"
    if source_manifest.is_file():
        try:
            manifest = json.loads(source_manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            manifest = {}
        for package in manifest.get("packages", []):
            if not isinstance(package, dict):
                continue
            inherited_package = dict(package)
            inherited_package["inherited"] = True
            packages.append(inherited_package)

    return {
        "version": "1.1.0",
        "packagesDir": ".lake/packages",
        "packages": packages,
        "name": crate_name,
        "lakeDir": ".lake",
    }


def write_aeneas_lake_manifest(crate_name: str, proofs_dir: Path) -> None:
    """Write lake-manifest.json for the generated benchmark Aeneas project."""
    manifest = _aeneas_lake_manifest(crate_name)
    proofs_dir.mkdir(parents=True, exist_ok=True)
    (proofs_dir / "lake-manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=False) + "\n",
        encoding="utf-8",
    )


def _copy_aeneas_lean_toolchain(root: Path) -> None:
    """Copy the Aeneas Lean toolchain into ``root/proofs``."""
    aeneas_lean_toolchain_src = _aeneas_lean_dir() / "lean-toolchain"
    aeneas_lean_toolchain_dest = root / "proofs" / "lean-toolchain"
    aeneas_lean_toolchain_dest.parent.mkdir(parents=True, exist_ok=True)
    if aeneas_lean_toolchain_dest.is_symlink() or aeneas_lean_toolchain_dest.is_file():
        aeneas_lean_toolchain_dest.unlink()
    elif aeneas_lean_toolchain_dest.exists():
        shutil.rmtree(aeneas_lean_toolchain_dest)
    shutil.copy(aeneas_lean_toolchain_src, aeneas_lean_toolchain_dest)


def ensure_aeneas_mcp_project_shell(project_root: Path) -> None:
    """Create the minimal Lean project files needed to configure Aeneas MCP tools.

    The real Charon/Aeneas extraction can then finish in the background before
    the agent reaches the proof stage. This shell is intentionally tiny and is
    overwritten by :func:`aeneas_init` once generated files are available.
    """
    crate_name = cargo_crate_name(project_root)
    proofs_dir = project_root / "proofs"
    proofs_dir.mkdir(parents=True, exist_ok=True)

    _copy_aeneas_lean_toolchain(project_root)
    (proofs_dir / "lakefile.lean").write_text(
        f"""import Lake
open Lake DSL

require aeneas from "{AENEAS_TOOLCHAIN_DIR}backends/lean"

package {crate_name} {r"{}"}

@[default_target]
lean_lib {crate_name}""",
        encoding="utf-8",
    )
    write_aeneas_lake_manifest(crate_name, proofs_dir)

    root_module = proofs_dir / f"{crate_name}.lean"
    if not root_module.exists():
        root_module.write_text("-- Aeneas workspace prewarm is still running.\n", encoding="utf-8")


async def aeneas_init(project_root: Path, on_output: Callable[[Any], Any]) -> dict[str, Any]:
    crate_name = cargo_crate_name(project_root)

    # Build charon command, adding --exclude for each entry in the exclusion list
    charon_args: list[str] = [
        _tool_binary("charon"),
        "cargo",
        "--preset=aeneas",
        "--dest-file={}".format(project_root / f"{crate_name}.llbc"),
    ]

    exclusions_path = project_root / "specs" / "aeneas_exclusions.txt"
    if exclusions_path.is_file():
        exclusions_text = exclusions_path.read_text(encoding="utf-8").strip()
        if exclusions_text:
            for line in exclusions_text.splitlines():
                entry = line.strip()
                if entry:
                    charon_args.append(f"--exclude={entry}")
            on_output(
                f"Charon exclusion list detected at {exclusions_path}; "
                f"adding --exclude flags."
            )

    _ = await run_cmd(
        *charon_args,
        cwd=project_root,
        timeout=120,
        on_output=on_output,
    )

    # aeneas -backend lean my_crate.llbc -dest proofs -subdir /MyCrate/Code -split-files -namespace MyCrate
    aeneas_raw = await run_cmd(
        _tool_binary("aeneas"),
        "-backend",
        "lean",
        f"{crate_name}.llbc",
        "-dest",
        "proofs",
        "-subdir",
        f"/{crate_name}/Code",
        "-split-files",
        "-namespace",
        crate_name,
        cwd=project_root,
        timeout=120,
        on_output=on_output,
    )

    # if /{crate_name}/Code/TypesExtpernal_template.lean is generated, move it to TypesExternal.lean
    if (project_root / "proofs" / crate_name / "Code" / "TypesExternal_Template.lean").exists():
        (project_root / "proofs" / crate_name / "Code" / "TypesExternal_Template.lean").rename(
            project_root / "proofs" / crate_name / "Code" / "TypesExternal.lean"
        )

    if (project_root / "proofs" / crate_name / "Code" / "FunsExternal_Template.lean").exists():
        (project_root / "proofs" / crate_name / "Code" / "FunsExternal_Template.lean").rename(
            project_root / "proofs" / crate_name / "Code" / "FunsExternal.lean"
        )

    # call the helper function to generate the Lean files
    create_file_structure_aeneas(crate_name=crate_name, workspace=project_root)

    _copy_cached_aeneas_packages(project_root, on_output)

    return format_result(aeneas_raw)


def create_file_structure_aeneas(crate_name: str, workspace: Path) -> None:
    """Create an Aeneas-style Lean project scaffold."""

    # Only import TypesExternal and FunsExternal if they are generated
    funs_external_exists: bool = (
        workspace / "proofs" / crate_name / "Code" / "FunsExternal.lean"
    ).exists()
    if funs_external_exists:
        funs_external_import = f"import {crate_name}.Code.FunsExternal"
    else:
        funs_external_import = ""

    types_external_exists: bool = (
        workspace / "proofs" / crate_name / "Code" / "TypesExternal.lean"
    ).exists()

    if types_external_exists:
        types_external_import = f"import {crate_name}.Code.TypesExternal"
    else:
        types_external_import = ""

    lakefile_text = f"""import Lake
open Lake DSL

require aeneas from "{AENEAS_TOOLCHAIN_DIR}backends/lean"

package {crate_name} {r"{}"}

@[default_target]
lean_lib {crate_name}"""

    properties_basic_lean_text = f"""import Aeneas
import {crate_name}.Code.Funs
import {crate_name}.Code.Types
{funs_external_import}
{types_external_import}

open {crate_name}

#setup_aeneas_simps

                        """

    spec_basic_lean_text = f"""import Aeneas
import {crate_name}.Code.Funs
import {crate_name}.Code.Types
{funs_external_import}
{types_external_import}

open {crate_name}

#setup_aeneas_simps


                        """

    crate_lean_text = f"""import {crate_name}.Code.Funs
import {crate_name}.Code.Types
{funs_external_import}
{types_external_import}"""

    root = workspace
    root.mkdir(parents=True, exist_ok=True)

    _copy_aeneas_lean_toolchain(root)

    # create ./crate_name/lakefile.lean
    (root / "proofs" / "lakefile.lean").write_text(lakefile_text, encoding="utf-8")
    write_aeneas_lake_manifest(crate_name, root / "proofs")

    # create ./proofs/crate_name.lean
    (root / "proofs" / f"{crate_name}.lean").write_text(crate_lean_text, encoding="utf-8")

    # create ./crate_name/Properties/Basic.lean
    properties_dir = root / "proofs" / crate_name / "Properties"
    properties_dir.mkdir(parents=True, exist_ok=True)
    (properties_dir / "Basic.lean").write_text(properties_basic_lean_text, encoding="utf-8")

    # create ./crate_name/Spec/Basic.lean
    spec_dir = root / "proofs" / crate_name / "Spec"
    spec_dir.mkdir(parents=True, exist_ok=True)
    (spec_dir / "Basic.lean").write_text(spec_basic_lean_text, encoding="utf-8")
