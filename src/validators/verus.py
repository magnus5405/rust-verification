"""Verus Rust verifier validator."""

import asyncio
import logging
import shutil
import time
from pathlib import Path

from src.benchmarks.task_types import ValidationStatus
from src.validators.base import ValidatorBase, ValidationResult

logger = logging.getLogger(__name__)


class VerusValidator(ValidatorBase):
    """Validator that runs Verus verification."""
    
    def __init__(self):
        """Initialize Verus validator."""
        super().__init__("verus")
    
    async def validate(self, workspace: Path) -> ValidationResult:
        """
        Run Verus verification on Rust code.
        
        Args:
            workspace: Path to workspace with Rust files
            
        Returns:
            ValidationResult with verification results
        """
        start_time = time.time()
        
        # Check if verus is available
        if not shutil.which("verus"):
            logger.warning("verus not found in PATH")
            return self._create_result(
                status=ValidationStatus.SKIPPED,
                execution_time=time.time() - start_time,
                error_message="verus not found in PATH",
            )
        
        # Look for Rust files with Verus annotations
        rust_files = list(workspace.glob("**/*.rs"))
        if not rust_files:
            logger.info("No Rust files found, skipping validation")
            return self._create_result(
                status=ValidationStatus.SKIPPED,
                execution_time=time.time() - start_time,
                error_message="No Rust files found",
            )
        
        try:
            # Run verus on files
            process = await asyncio.create_subprocess_exec(
                "verus",
                *[str(f) for f in rust_files],
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            
            stdout_bytes, stderr_bytes = await process.communicate()
            stdout = stdout_bytes.decode("utf-8", errors="replace")
            stderr = stderr_bytes.decode("utf-8", errors="replace")
            
            execution_time = time.time() - start_time
            
            if process.returncode == 0:
                logger.info("Verus verification passed")
                return self._create_result(
                    status=ValidationStatus.PASSED,
                    execution_time=execution_time,
                    stdout=stdout,
                    stderr=stderr,
                )
            else:
                logger.warning(f"Verus verification failed with code {process.returncode}")
                return self._create_result(
                    status=ValidationStatus.FAILED,
                    execution_time=execution_time,
                    stdout=stdout,
                    stderr=stderr,
                    error_message=f"Verification failed with exit code {process.returncode}",
                )
        
        except Exception as e:
            logger.error(f"Error running Verus: {e}")
            return self._create_result(
                status=ValidationStatus.ERROR,
                execution_time=time.time() - start_time,
                error_message=str(e),
            )
