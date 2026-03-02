"""Lean theorem prover validator."""

import asyncio
import logging
import shutil
import time
from pathlib import Path

from src.benchmarks.task_types import ValidationStatus
from src.validators.base import ValidatorBase, ValidationResult

logger = logging.getLogger(__name__)


class LeanValidator(ValidatorBase):
    """Validator that checks Lean proofs."""
    
    def __init__(self):
        """Initialize Lean validator."""
        super().__init__("lean")
    
    async def validate(self, workspace: Path) -> ValidationResult:
        """
        Run Lean verification on proof files.
        
        Args:
            workspace: Path to workspace with Lean files
            
        Returns:
            ValidationResult with verification results
        """
        start_time = time.time()
        
        # Check if lean is available
        if not shutil.which("lean"):
            logger.warning("lean not found in PATH")
            return self._create_result(
                status=ValidationStatus.SKIPPED,
                execution_time=time.time() - start_time,
                error_message="lean not found in PATH",
            )
        
        # Look for Lean files
        lean_files = list(workspace.glob("**/*.lean"))
        if not lean_files:
            logger.info("No Lean files found, skipping validation")
            return self._create_result(
                status=ValidationStatus.SKIPPED,
                execution_time=time.time() - start_time,
                error_message="No Lean files found",
            )
        
        try:
            # Run lean on each file
            all_passed = True
            stdout_parts = []
            stderr_parts = []
            
            for lean_file in lean_files:
                process = await asyncio.create_subprocess_exec(
                    "lean",
                    str(lean_file),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                
                stdout_bytes, stderr_bytes = await process.communicate()
                stdout_parts.append(stdout_bytes.decode("utf-8", errors="replace"))
                stderr_parts.append(stderr_bytes.decode("utf-8", errors="replace"))
                
                if process.returncode != 0:
                    all_passed = False
            
            execution_time = time.time() - start_time
            stdout = "\n".join(stdout_parts)
            stderr = "\n".join(stderr_parts)
            
            if all_passed:
                logger.info("Lean verification passed")
                return self._create_result(
                    status=ValidationStatus.PASSED,
                    execution_time=execution_time,
                    stdout=stdout,
                    stderr=stderr,
                )
            else:
                logger.warning("Lean verification failed")
                return self._create_result(
                    status=ValidationStatus.FAILED,
                    execution_time=execution_time,
                    stdout=stdout,
                    stderr=stderr,
                    error_message="Lean verification failed",
                )
        
        except Exception as e:
            logger.error(f"Error running Lean: {e}")
            return self._create_result(
                status=ValidationStatus.ERROR,
                execution_time=time.time() - start_time,
                error_message=str(e),
            )
