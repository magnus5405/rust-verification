"""Data structures for benchmark tasks and results."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class Difficulty(str, Enum):
    """Task difficulty levels."""
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"
    EXPERT = "expert"


class ValidationStatus(str, Enum):
    """Validation result status."""
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ERROR = "error"


@dataclass
class BenchmarkTask:
    """Represents a benchmark task definition."""
    
    id: str
    problem_statement: str
    difficulty: Difficulty
    expected_properties: List[str]
    language: str = "rust"
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def __post_init__(self):
        """Validate task fields."""
        if self.language.lower() != "rust":
            raise ValueError(f"Only Rust is supported, got: {self.language}")
        if isinstance(self.difficulty, str):
            self.difficulty = Difficulty(self.difficulty)


@dataclass
class GenerationArtifacts:
    """Contains all generated artifacts from the model."""
    
    rust_implementation: str
    tests: str
    specification: str
    proof: str
    generation_time: float
    token_usage: Optional[Dict[str, int]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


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
class BenchmarkRunResult:
    """Complete result from a benchmark run."""
    
    task_id: str
    model_name: str
    timestamp: datetime
    artifacts: GenerationArtifacts
    validation_results: List[ValidationResult]
    total_time: float
    success: bool
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "task_id": self.task_id,
            "model_name": self.model_name,
            "timestamp": self.timestamp.isoformat(),
            "artifacts": {
                "rust_implementation": self.artifacts.rust_implementation,
                "tests": self.artifacts.tests,
                "specification": self.artifacts.specification,
                "proof": self.artifacts.proof,
                "generation_time": self.artifacts.generation_time,
                "token_usage": self.artifacts.token_usage,
                "metadata": self.artifacts.metadata,
            },
            "validation_results": [
                {
                    "validator_name": vr.validator_name,
                    "status": vr.status.value,
                    "execution_time": vr.execution_time,
                    "stdout": vr.stdout,
                    "stderr": vr.stderr,
                    "error_message": vr.error_message,
                    "metadata": vr.metadata,
                }
                for vr in self.validation_results
            ],
            "total_time": self.total_time,
            "success": self.success,
            "error": self.error,
            "metadata": self.metadata,
        }
