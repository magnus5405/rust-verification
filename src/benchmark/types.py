"""Data structures for benchmark tasks and results."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional


class ValidationStatus(str, Enum):
    """Validation result status."""

    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ERROR = "error"


@dataclass
class ValidationResult:
    """Result from a single validator."""

    validator_name: str
    status: ValidationStatus
    execution_time: float
    stdout: str = ""
    stderr: str = ""
    error_message: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        """Convert status to enum if needed."""
        if isinstance(self.status, str):
            self.status = ValidationStatus(self.status)


@dataclass
class BenchmarkConfig:
    """Typed representation of a benchmark's ``config.yaml``."""

    name: str
    input_type: str = "rust_code"
    input_file: str = "input.rs"
    task_id: Optional[str] = None
    task_source_path: Optional[str] = None
    verina_id: Optional[str] = None
    generate_tests: bool = True
    generate_specs: bool = True
    generate_proofs: bool = True
    max_retries_per_step: int = 3
    backends: list[str] = field(default_factory=lambda: ["lean"])
    hax_timeout: int = 120
    lean_timeout: int = 600
    save_logs: bool = True
    save_metrics: bool = True
    verification_method: str = "aeneas"
    metrics_file: str = "results/metrics.json"
    log_file: str = "results/pipeline.log"


@dataclass
class VerinaEntry:
    """A single entry from the ``examples/verina/`` dataset."""

    id: str
    difficulty: str
    description: str
    signature: Dict[str, Any]
    lean_code_skeleton: str
    tests: Any
    reject_inputs: Any
    metadata: Dict[str, Any]
