"""Hax Rust to proof translation validator."""

import asyncio
import logging
import shutil
import time
from pathlib import Path

from src.benchmarks.task_types import ValidationStatus
from src.validators.base import ValidatorBase, ValidationResult

logger = logging.getLogger(__name__)


class HaxValidator(ValidatorBase):
    """Validator that runs Hax translation pipeline."""
    
    def __init__(self):
        """Initialize Hax validator."""
        super().__init__("hax")
    
    async def validate(self, workspace: Path) -> ValidationResult:
        """
        Run Hax translation on Rust code.
        
        Args:
            workspace: Path to workspace with Rust files
            
        Returns:
            ValidationResult with translation results
        """
        start_time = time.time()
        
        # Check if hax is available
        if not shutil.which("cargo-hax"):
            logger.warning("cargo-hax not found in PATH")
            return self._create_result(
                status=ValidationStatus.SKIPPED,
                execution_time=time.time() - start_time,
                error_message="cargo-hax not found in PATH",
            )
        
        # Check for Cargo.toml
        cargo_toml = workspace / "Cargo.toml"
        if not cargo_toml.exists():
            logger.info("No Cargo.toml found, skipping Hax validation")
            return self._create_result(
                status=ValidationStatus.SKIPPED,
                execution_time=time.time() - start_time,
                error_message="No Cargo.toml found",
            )
        
        try:
            # Run cargo hax
            process = await asyncio.create_subprocess_exec(
                "cargo",
                "hax",
                "into",
                "fstar",
                "--manifest-path",
                str(cargo_toml),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            
            stdout_bytes, stderr_bytes = await process.communicate()
            stdout = stdout_bytes.decode("utf-8", errors="replace")
            stderr = stderr_bytes.decode("utf-8", errors="replace")
            
            execution_time = time.time() - start_time
            
            if process.returncode == 0:
                logger.info("Hax translation passed")
                return self._create_result(
                    status=ValidationStatus.PASSED,
                    execution_time=execution_time,
                    stdout=stdout,
                    stderr=stderr,
                )
            else:
                logger.warning(f"Hax translation failed with code {process.returncode}")
                return self._create_result(
                    status=ValidationStatus.FAILED,
                    execution_time=execution_time,
                    stdout=stdout,
                    stderr=stderr,
                    error_message=f"Translation failed with exit code {process.returncode}",
                )
        
        except Exception as e:
            logger.error(f"Error running Hax: {e}")
            return self._create_result(
                status=ValidationStatus.ERROR,
                execution_time=time.time() - start_time,
                error_message=str(e),
            )
