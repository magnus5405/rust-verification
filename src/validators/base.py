"""Base validator interface."""

import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from src.benchmarks.task_types import ValidationResult, ValidationStatus

logger = logging.getLogger(__name__)


class ValidatorBase(ABC):
    """Base class for all validators."""
    
    def __init__(self, name: str):
        """
        Initialize validator.
        
        Args:
            name: Name of the validator
        """
        self.name = name
    
    @abstractmethod
    async def validate(self, workspace: Path) -> ValidationResult:
        """
        Run validation on the workspace.
        
        Args:
            workspace: Path to the workspace containing generated artifacts
            
        Returns:
            ValidationResult with status and details
        """
        pass
    
    def _create_result(
        self,
        status: ValidationStatus,
        execution_time: float,
        stdout: str = "",
        stderr: str = "",
        error_message: Optional[str] = None,
    ) -> ValidationResult:
        """
        Create a standardized validation result.
        
        Args:
            status: Validation status
            execution_time: Time taken for validation
            stdout: Standard output
            stderr: Standard error
            error_message: Optional error message
            
        Returns:
            ValidationResult object
        """
        return ValidationResult(
            validator_name=self.name,
            status=status,
            execution_time=execution_time,
            stdout=stdout,
            stderr=stderr,
            error_message=error_message,
        )
