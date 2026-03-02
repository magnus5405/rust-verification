"""Example of creating a custom validator."""

import asyncio
import time
from pathlib import Path

from src.benchmarks.task_types import ValidationStatus
from src.validators.base import ValidatorBase, ValidationResult

#wjhe
class CustomValidator(ValidatorBase):
    """
    Example custom validator implementation.
    
    This demonstrates how to create a new validator that can be integrated
    into the benchmarking framework.
    """
    
    def __init__(self, config: dict = None):
        """
        Initialize the custom validator.
        
        Args:
            config: Optional configuration dictionary
        """
        super().__init__("custom_validator")
        self.config = config or {}
    
    async def validate(self, workspace: Path) -> ValidationResult:
        """
        Run custom validation logic.
        
        Args:
            workspace: Path to the workspace containing generated artifacts
            
        Returns:
            ValidationResult with the validation outcome
        """
        start_time = time.time()
        
        try:
            # Example: Check if required files exist
            required_files = ["src/lib.rs", "Cargo.toml"]
            missing_files = []
            
            for file in required_files:
                if not (workspace / file).exists():
                    missing_files.append(file)
            
            if missing_files:
                return self._create_result(
                    status=ValidationStatus.FAILED,
                    execution_time=time.time() - start_time,
                    error_message=f"Missing required files: {', '.join(missing_files)}",
                )
            
            # Example: Run a custom command
            process = await asyncio.create_subprocess_exec(
                "echo",
                "Custom validation passed",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            
            stdout_bytes, stderr_bytes = await process.communicate()
            stdout = stdout_bytes.decode("utf-8")
            stderr = stderr_bytes.decode("utf-8")
            
            execution_time = time.time() - start_time
            
            if process.returncode == 0:
                return self._create_result(
                    status=ValidationStatus.PASSED,
                    execution_time=execution_time,
                    stdout=stdout,
                    stderr=stderr,
                )
            else:
                return self._create_result(
                    status=ValidationStatus.FAILED,
                    execution_time=execution_time,
                    stdout=stdout,
                    stderr=stderr,
                    error_message=f"Command failed with code {process.returncode}",
                )
        
        except Exception as e:
            return self._create_result(
                status=ValidationStatus.ERROR,
                execution_time=time.time() - start_time,
                error_message=str(e),
            )


# Example usage:
# from examples.custom_validator import CustomValidator
# validator = CustomValidator(config={"option": "value"})
# result = await validator.validate(workspace_path)
