"""Cargo test validator."""

import asyncio
import logging
import shutil
import time
from pathlib import Path

from src.benchmarks.task_types import ValidationStatus
from src.validators.base import ValidatorBase, ValidationResult

logger = logging.getLogger(__name__)


class CargoValidator(ValidatorBase):
    """Validator that runs cargo test."""
    
    def __init__(self):
        """Initialize cargo validator."""
        super().__init__("cargo_test")
    
    async def validate(self, workspace: Path) -> ValidationResult:
        """
        Run cargo test on the workspace.
        
        Args:
            workspace: Path to the Rust project workspace
            
        Returns:
            ValidationResult with test results
        """
        start_time = time.time()
        
        # Check if cargo is available
        if not shutil.which("cargo"):
            logger.warning("cargo not found in PATH")
            return self._create_result(
                status=ValidationStatus.SKIPPED,
                execution_time=time.time() - start_time,
                error_message="cargo not found in PATH",
            )
        
        try:
            # Run cargo test
            process = await asyncio.create_subprocess_exec(
                "cargo",
                "test",
                "--manifest-path",
                str(workspace / "Cargo.toml"),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            
            stdout_bytes, stderr_bytes = await process.communicate()
            stdout = stdout_bytes.decode("utf-8", errors="replace")
            stderr = stderr_bytes.decode("utf-8", errors="replace")
            
            execution_time = time.time() - start_time
            
            if process.returncode == 0:
                logger.info("Cargo tests passed")
                return self._create_result(
                    status=ValidationStatus.PASSED,
                    execution_time=execution_time,
                    stdout=stdout,
                    stderr=stderr,
                )
            else:
                logger.warning(f"Cargo tests failed with code {process.returncode}")
                return self._create_result(
                    status=ValidationStatus.FAILED,
                    execution_time=execution_time,
                    stdout=stdout,
                    stderr=stderr,
                    error_message=f"Tests failed with exit code {process.returncode}",
                )
        
        except Exception as e:
            logger.error(f"Error running cargo test: {e}")
            return self._create_result(
                status=ValidationStatus.ERROR,
                execution_time=time.time() - start_time,
                error_message=str(e),
            )
