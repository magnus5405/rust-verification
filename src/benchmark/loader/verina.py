"""Loader for the Verina benchmark dataset.

Reads the pre-existing ``examples/verina/`` folder structure and provides
helpers to enumerate, load, and prepare workspaces from Verina entries.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from src.benchmark.types import BenchmarkConfig, VerinaEntry

# Default location of the verina dataset.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
VERINA_DIR = _REPO_ROOT / "examples" / "verina"
LEGACY_VERINA_DIR = _REPO_ROOT / "benchmarks" / "verina"


def _resolve_default_verina_dir() -> Path:
    """Resolve dataset location, preferring examples and supporting legacy layout."""
    if VERINA_DIR.is_dir():
        return VERINA_DIR
    if LEGACY_VERINA_DIR.is_dir():
        return LEGACY_VERINA_DIR
    return VERINA_DIR


class VerinaLoader:
    """Read-only loader for the ``examples/verina/`` dataset."""

    def __init__(self, verina_dir: Optional[Path] = None) -> None:
        self.verina_dir = (verina_dir or _resolve_default_verina_dir()).resolve()

    # ------------------------------------------------------------------
    # Enumeration
    # ------------------------------------------------------------------

    def list_benchmarks(
        self, difficulty: Optional[str] = None
    ) -> List[VerinaEntry]:
        """Return all verina entries, optionally filtered by difficulty."""
        entries: List[VerinaEntry] = []
        if not self.verina_dir.is_dir():
            return entries
        for child in sorted(self.verina_dir.iterdir()):
            if not child.is_dir() or not (child / "id.txt").exists():
                continue
            entry = self._load_dir(child)
            if difficulty and entry.difficulty != difficulty:
                continue
            entries.append(entry)
        return entries

    def list_ids(self, difficulty: Optional[str] = None) -> List[str]:
        """Return just the benchmark IDs (lightweight)."""
        ids: List[str] = []
        if not self.verina_dir.is_dir():
            return ids
        for child in sorted(self.verina_dir.iterdir()):
            if not child.is_dir() or not (child / "id.txt").exists():
                continue
            bid = (child / "id.txt").read_text(encoding="utf-8").strip()
            if difficulty:
                diff = (child / "difficulty.txt").read_text(encoding="utf-8").strip()
                if diff != difficulty:
                    continue
            ids.append(bid)
        return ids

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load(self, benchmark_id: str) -> VerinaEntry:
        """Load a single benchmark by its ID string (e.g. ``verina_advanced_1``)."""
        # The folder name matches the ID.
        candidate = self.verina_dir / benchmark_id
        if candidate.is_dir() and (candidate / "id.txt").exists():
            return self._load_dir(candidate)
        # Fallback: scan all folders.
        for child in self.verina_dir.iterdir():
            if not child.is_dir() or not (child / "id.txt").exists():
                continue
            bid = (child / "id.txt").read_text(encoding="utf-8").strip()
            if bid == benchmark_id:
                return self._load_dir(child)
        raise FileNotFoundError(f"Verina benchmark not found: {benchmark_id}")

    @staticmethod
    def _load_dir(d: Path) -> VerinaEntry:
        """Parse a single verina subfolder into a ``VerinaEntry``."""
        bid = (d / "id.txt").read_text(encoding="utf-8").strip()
        description = (d / "description.txt").read_text(encoding="utf-8").strip()
        difficulty = (d / "difficulty.txt").read_text(encoding="utf-8").strip()
        signature = json.loads((d / "signature.json").read_text(encoding="utf-8"))
        lean_code = (d / "lean_code.lean").read_text(encoding="utf-8")
        tests = json.loads((d / "tests.json").read_text(encoding="utf-8"))
        reject = json.loads((d / "reject_inputs.json").read_text(encoding="utf-8"))
        metadata = json.loads((d / "metadata.json").read_text(encoding="utf-8"))
        return VerinaEntry(
            id=bid,
            difficulty=difficulty,
            description=description,
            signature=signature,
            lean_code_skeleton=lean_code,
            tests=tests,
            reject_inputs=reject,
            metadata=metadata,
        )

    # ------------------------------------------------------------------
    # Workspace population
    # ------------------------------------------------------------------

    @staticmethod
    def to_workspace(entry: VerinaEntry, workspace: Path) -> None:
        """Populate *workspace* with files derived from a ``VerinaEntry``.

        After calling this the workspace will contain:
        - ``input.rs`` - description as doc-comment stub with signature
        - ``proofs/lean_code.lean`` - the Lean skeleton for the AI to fill in
        - ``tests/tests.json`` - test cases for reference
        - ``config.yaml`` - updated to ``input.type: verina``
        """
        workspace.mkdir(parents=True, exist_ok=True)

        # input.rs - description + signature for reference
        sig = entry.signature
        params_list = sig.get("parameters", {})
        param_names = params_list.get("param_name", [])
        param_types = params_list.get("param_type", [])
        params_str = ", ".join(
            f"{n}: {t}" for n, t in zip(param_names, param_types)
        )
        input_text = (
            f"// Verina benchmark: {entry.id}\n"
            f"// Difficulty: {entry.difficulty}\n"
            f"//\n"
            f"// {entry.description.replace(chr(10), chr(10) + '// ')}\n"
            f"//\n"
            f"// Lean 4 signature: {sig.get('name', '?')}({params_str}) -> {sig.get('return_type', '?')}\n"
        )
        (workspace / "input.rs").write_text(input_text, encoding="utf-8")

        # proofs/lean_code.lean
        proofs_dir = workspace / "proofs"
        proofs_dir.mkdir(parents=True, exist_ok=True)
        (proofs_dir / "lean_code.lean").write_text(
            entry.lean_code_skeleton, encoding="utf-8"
        )

        # tests/tests.json
        tests_dir = workspace / "tests"
        tests_dir.mkdir(parents=True, exist_ok=True)
        with open(tests_dir / "tests.json", "w", encoding="utf-8") as fh:
            json.dump(entry.tests, fh, indent=2)

        # config.yaml
        cfg = BenchmarkConfig(
            name=entry.id,
            input_type="verina",
            input_file="input.rs",
            generate_tests=False,
            generate_specs=False,
            generate_proofs=True,
            backends=["lean"],
        )
        cfg_data: Dict[str, Any] = {
            "name": cfg.name,
            "input": {
                "type": cfg.input_type,
                "file": cfg.input_file,
                "verina_id": entry.id,
            },
            "generator": {
                "generate_tests": cfg.generate_tests,
                "generate_specs": cfg.generate_specs,
                "generate_proofs": cfg.generate_proofs,
                "max_retries_per_step": cfg.max_retries_per_step,
            },
            "verifier": {
                "backends": cfg.backends,
                "lean_timeout_seconds": cfg.lean_timeout,
            },
            "reporting": {
                "save_logs": cfg.save_logs,
                "save_metrics": cfg.save_metrics,
                "metrics_file": cfg.metrics_file,
                "log_file": cfg.log_file,
            },
        }
        with open(workspace / "config.yaml", "w", encoding="utf-8") as fh:
            yaml.dump(cfg_data, fh, default_flow_style=False, sort_keys=False)

        # Create other canonical dirs if missing
        for sub in ("specs", "results", "graphs"):
            (workspace / sub).mkdir(exist_ok=True)