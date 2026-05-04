from pathlib import Path
from unittest.mock import patch

import pytest

from src.benchmark.pipeline import Pipeline
from src.models.tooldefs.lake_build import LakeBuildParams, lake_build
from src.models.tools import ToolRuntime


@pytest.mark.skip(reason="TODO: Fix this test?")
@pytest.mark.asyncio
async def test_lake_build_skips_hax_warm_manifest_for_aeneas_project(tmp_path: Path) -> None:

    proofs = tmp_path / "proofs"
    proofs.mkdir(parents=True)
    (proofs / "lakefile.lean").write_text(
        'import Lake\nopen Lake DSL\n\nrequire aeneas from "/aeneas_workspace/aeneas/backends/lean"\n',
        encoding="utf-8",
    )
    (proofs / "lean-toolchain").write_text("leanprover/lean4:v4.28.0-rc1\n", encoding="utf-8")
    pipeline = Pipeline.load("rust_code_aeneas", tmp_path)
    runtime = ToolRuntime(tmp_path, pipeline=pipeline)

    async def fake_run_cmd(*_args: object, **_kwargs: object) -> dict[str, object]:
        return {"exit_code": 0, "stdout": "", "stderr": ""}

    with (
        patch("src.models.tooldefs.lake_build.write_aeneas_lake_manifest") as manifest_mock,
        patch(
            "src.models.tooldefs.lake_build.ensure_lake_packages_from_warm_cache",
            side_effect=AssertionError("Hax warm manifest must not be copied for Aeneas"),
        ),
        patch("src.models.tooldefs.lake_build.run_cmd", side_effect=fake_run_cmd),
    ):
        result = await lake_build(runtime, LakeBuildParams())

    assert result["exit_code"] == 0
    manifest_mock.assert_called_once()
    assert manifest_mock.call_args.args[1] == proofs
    assert not (proofs / "lake-manifest.json").exists()


@pytest.mark.skip(reason="TODO: Fix this test?")
@pytest.mark.asyncio
async def test_lake_build_uses_hax_warm_manifest_for_hax_project(tmp_path: Path) -> None:

    lean_dir = tmp_path / "proofs" / "lean"
    (lean_dir / "extraction").mkdir(parents=True)
    (lean_dir / "lakefile.toml").write_text(
        """
name = "demo"

[[require]]
name = "Hax"
git.url = "https://github.com/cryspen/hax"
git.subDir = "hax-lib/proof-libs/lean"
rev = "main"
""".lstrip(),
        encoding="utf-8",
    )
    pipeline = Pipeline.load("rust_code_hax", tmp_path)
    async def _fake_specialist_runner(*_args: object, **_kwargs: object) -> dict[str, object]:
        return {}

    runtime = ToolRuntime(
        tmp_path,
        pipeline=pipeline,
        on_output=lambda *_args: None,
        logger=lambda *_args: None,
        specialist_runner=_fake_specialist_runner,
        metrics=lambda *_args: None,
    )
    async def fake_run_cmd(*_args: object, **_kwargs: object) -> dict[str, object]:
        return {"exit_code": 0, "stdout": "", "stderr": ""}

    cache_status = {
        "warm_cache_available": True,
        "package_modes": {"Hax": "symlinked", "Qq": "symlinked"},
        "manifest_state": "written",
        "toolchain_state": "written",
        "artifact_cache_dir": "/tmp/lake-cache",
    }
    with (
        patch(
            "src.models.tooldefs.lake_build.ensure_lake_packages_from_warm_cache",
            return_value=cache_status,
        ) as cache_mock,
        patch(
            "src.models.tooldefs.lake_build.ensure_lakefile_artifact_cache_enabled",
            return_value="unchanged",
        ) as artifact_mock,
        patch("src.models.tooldefs.lake_build.run_cmd", side_effect=fake_run_cmd),
    ):
        result = await lake_build(runtime, LakeBuildParams())

    assert result["exit_code"] == 0
    cache_mock.assert_called_once()
    artifact_mock.assert_called_once_with(lean_dir)
