"""Benchmark workspace creation and management.

Each benchmark lives in its own folder under ``benchmarks/`` at the repo root.
This module handles creating the canonical folder layout, writing config, and
persisting results.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from src.benchmark.pipeline import Pipeline
from src.benchmark.types import BenchmarkConfig

# Location of the benchmarks root (repo-level, not inside src/).
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BENCHMARKS_ROOT = _REPO_ROOT / "benchmarks"

# Minimal Cargo.toml template.
_CARGO_TOML_TEMPLATE = """\
[package]
name = "{name}"
version = "0.1.0"
edition = "2021"

[dev-dependencies]
proptest = "1.11.0"
cargo-llvm-cov = "0.8.5"
"""


def ensure_benchmark_dev_dependencies(cargo_toml: Path) -> None:
    """Ensure benchmark tooling dev-dependencies are present in a Cargo manifest."""

    text = cargo_toml.read_text(encoding="utf-8")
    lines = text.splitlines()
    section_start: int | None = None
    section_end = len(lines)

    for index, line in enumerate(lines):
        if line.strip() == "[dev-dependencies]":
            section_start = index
            break

    if section_start is None:
        updated = list(lines)
        if updated and updated[-1].strip():
            updated.append("")
        updated.append("[dev-dependencies]")
        for name, version in BENCHMARK_DEV_DEPENDENCIES.items():
            updated.append(f'{name} = "{version}"')
        cargo_toml.write_text("\n".join(updated) + "\n", encoding="utf-8")
        return

    for index in range(section_start + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section_end = index
            break

    seen: set[str] = set()
    updated = list(lines[: section_start + 1])
    for line in lines[section_start + 1 : section_end]:
        stripped = line.strip()
        dep_name = stripped.split("=", 1)[0].strip() if "=" in stripped else ""
        if dep_name in BENCHMARK_DEV_DEPENDENCIES and not stripped.startswith("#"):
            seen.add(dep_name)
            updated.append(f'{dep_name} = "{BENCHMARK_DEV_DEPENDENCIES[dep_name]}"')
        else:
            updated.append(line)

    for name, version in BENCHMARK_DEV_DEPENDENCIES.items():
        if name not in seen:
            updated.append(f'{name} = "{version}"')

    updated.extend(lines[section_end:])
    cargo_toml.write_text("\n".join(updated) + "\n", encoding="utf-8")


def _is_cargo_package_start(character: str) -> bool:
    return character == "_" or character.isidentifier()


def _is_cargo_package_continue(character: str) -> bool:
    return character in {"_", "-"} or f"_{character}".isidentifier()


def benchmark_name_validation_error(name: str) -> str | None:
    """Return a user-facing error when *name* is not a valid Cargo package name."""
    if not name:
        return "Enter a benchmark name."

    first_character = name[0]
    if first_character.isdigit():
        return "Benchmark name cannot start with a number."
    if not _is_cargo_package_start(first_character):
        return "Benchmark name must start with a letter or underscore."
    if any(not _is_cargo_package_continue(character) for character in name[1:]):
        return "Benchmark name can only contain letters, numbers, hyphens, or underscores."
    return None


def validate_benchmark_name(name: str) -> None:
    error = benchmark_name_validation_error(name)
    if error:
        raise ValueError(error)


class BenchmarkWorkspace:
    """Create, load, and manage benchmark workspace folders."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self.base_dir = (base_dir or BENCHMARKS_ROOT).resolve()

    # ------------------------------------------------------------------
    # Create
    # ------------------------------------------------------------------

    def create(
        self,
        name: str,
        input_type: str = "rust_code",
        verification_method: str = "aeneas",
        *,
        overwrite: bool = False,
    ) -> Path:
        """Create the canonical folder layout for a new benchmark.

        Returns the workspace ``Path``.
        """
        validate_benchmark_name(name)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        ws = self.base_dir / name
        if ws.exists():
            if not overwrite:
                raise FileExistsError(
                    f"Benchmark folder already exists: {ws}. " "Pass overwrite=True to replace it."
                )
            shutil.rmtree(ws)

        ws.mkdir(parents=True)
        (ws / "src").mkdir()
        for sub in ("specs", "tests", "proofs", "results", "graphs", "agent"):
            (ws / sub).mkdir()

        # Cargo project skeleton
        slug = name.replace("-", "_").replace(" ", "_")
        cargo_toml = _CARGO_TOML_TEMPLATE.format(name=slug)
        if verification_method == "hax":
            cargo_toml += (
                "\n[dependencies]\n"
                'hax-lib = { git = "https://github.com/hacspec/hax", branch = "main" }\n'
            )
        (ws / "Cargo.toml").write_text(cargo_toml, encoding="utf-8")
        (ws / "src" / "lib.rs").write_text(_LIB_RS_STUB.format(name=name), encoding="utf-8")

        # input.rs placeholder
        (ws / "input.rs").write_text("", encoding="utf-8")

        # config.yaml
        cfg = BenchmarkConfig(name=name, input_type=input_type, verification_method=verification_method)
        BenchmarkWorkspace.write_config(ws, cfg)

        return ws

    # ------------------------------------------------------------------
    # Config helpers
    # ------------------------------------------------------------------

    @staticmethod
    def write_config(ws: Path, cfg: BenchmarkConfig) -> None:
        """Write ``config.yaml`` for an existing workspace."""
        BenchmarkWorkspace._write_config(ws, cfg)

    @staticmethod
    def _write_config(ws: Path, cfg: BenchmarkConfig) -> None:
        inp: Dict[str, Any] = {
            "type": cfg.input_type,
            "file": cfg.input_file,
        }
        if cfg.task_id:
            inp["task_id"] = cfg.task_id
        if cfg.task_source_path:
            inp["task_source_path"] = cfg.task_source_path

        data: Dict[str, Any] = {
            "name": cfg.name,
            "input": inp,
            "generator": {
                "generate_tests": cfg.generate_tests,
                "generate_specs": cfg.generate_specs,
                "generate_proofs": cfg.generate_proofs,
                "max_retries_per_step": cfg.max_retries_per_step,
            },
            "verifier": {
                "backends": cfg.backends,
                "verification_method": cfg.verification_method,
                "hax_timeout_seconds": cfg.hax_timeout,
                "lean_timeout_seconds": cfg.lean_timeout,
            },
            "reporting": {
                "save_logs": cfg.save_logs,
                "save_metrics": cfg.save_metrics,
                "metrics_file": cfg.metrics_file,
                "log_file": cfg.log_file,
            },
        }
        with open(ws / "config.yaml", "w", encoding="utf-8") as fh:
            yaml.dump(data, fh, default_flow_style=False, sort_keys=False)

    @staticmethod
    def load_config(ws: Path) -> BenchmarkConfig:
        """Read ``config.yaml`` from *ws* and return a typed config."""
        cfg_path = ws / "config.yaml"
        if not cfg_path.exists():
            raise FileNotFoundError(f"No config.yaml in {ws}")
        with open(cfg_path, encoding="utf-8") as fh:
            raw = yaml.safe_load(fh) or {}

        inp = raw.get("input", {})
        gen = raw.get("generator", {})
        ver = raw.get("verifier", {})
        rep = raw.get("reporting", {})
        return BenchmarkConfig(
            name=raw.get("name", ws.name),
            input_type=inp.get("type", "rust_code"),
            input_file=inp.get("file", "input.rs"),
            task_id=inp.get("task_id"),
            task_source_path=inp.get("task_source_path"),
            generate_tests=gen.get("generate_tests", True),
            generate_specs=gen.get("generate_specs", True),
            generate_proofs=gen.get("generate_proofs", True),
            verification_method=ver.get("verification_method"),
            max_retries_per_step=gen.get("max_retries_per_step", 3),
            backends=ver.get("backends", ["lean"]),
            hax_timeout=ver.get("hax_timeout_seconds", 120),
            lean_timeout=ver.get("lean_timeout_seconds", 600),
            save_logs=rep.get("save_logs", True),
            save_metrics=rep.get("save_metrics", True),
            metrics_file=rep.get("metrics_file", "results/metrics.json"),
            log_file=rep.get("log_file", "results/pipeline.log"),
        )

    # ------------------------------------------------------------------
    # Results
    # ------------------------------------------------------------------

    @staticmethod
    def save_result(ws: Path, result: Dict[str, Any]) -> None:
        """Write *result* to ``results/metrics.json`` and append a log line."""
        results_dir = ws / "results"
        results_dir.mkdir(parents=True, exist_ok=True)

        metrics_path = results_dir / "metrics.json"
        with open(metrics_path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2, default=str)

        log_path = results_dir / "pipeline.log"
        ts = datetime.now(timezone.utc).isoformat()
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"_ts": ts, **result}, default=str) + "\n")

    @staticmethod
    def save_pipeline_log(ws: Path, state: Pipeline) -> None:
        """Write the full pipeline execution log to ``results/pipeline_stages.json``."""
        results_dir = ws / "results"
        results_dir.mkdir(parents=True, exist_ok=True)

        log_path = results_dir / "pipeline_stages.json"
        stages_data = []
        for record in state.log:
            row: Dict[str, Any] = {
                "stage": record.stage,
                "exit_code": record.exit_code,
                "tool_name": record.tool_name,
                
            }
            if record.duration_seconds is not None:
                row["duration_seconds"] = record.duration_seconds
            stages_data.append(row)

        data = {
            # "summary": state.summary(),
            "stages": stages_data,
        }
        with open(log_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, default=str)

    # ------------------------------------------------------------------
    # Listing / cleanup
    # ------------------------------------------------------------------

    def list_workspaces(self) -> list[Path]:
        """Return all benchmark folders that contain a config.yaml."""
        return sorted(p.parent for p in self.base_dir.glob("*/config.yaml"))

    @staticmethod
    def cleanup(ws: Path) -> None:
        """Remove a workspace directory entirely."""
        if ws.exists():
            shutil.rmtree(ws)

    
