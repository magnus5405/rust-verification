"""Model interface for AI code generation."""

from abc import ABC, abstractmethod
from typing import Dict, Optional


class ModelInterface(ABC):
    """Abstract interface for AI models."""
    
    def __init__(self, model_name: str, config: Optional[Dict] = None):
        """
        Initialize the model.
        
        Args:
            model_name: Name/identifier of the model
            config: Optional configuration dictionary
        """
        self.model_name = model_name
        self.config = config or {}
    
    @abstractmethod
    async def generate_code(self, prompt: str) -> str:
        """
        Generate code based on the prompt.
        
        Args:
            prompt: The prompt describing what code to generate
            
        Returns:
            Generated code as a string
        """
        pass
    
    @abstractmethod
    async def generate_spec(self, code: str, prompt: str) -> str:
        """
        Generate formal specification for the code.
        
        Args:
            code: The code to generate a specification for
            prompt: Additional context/requirements
            
        Returns:
            Generated specification as a string
        """
        pass
    
    @abstractmethod
    async def generate_tests(self, code: str, prompt: str) -> str:
        """
        Generate tests for the code.
        
        Args:
            code: The code to generate tests for
            prompt: Additional test requirements
            
        Returns:
            Generated tests as a string
        """
        pass
    
    @abstractmethod
    async def generate_proof(self, code: str, spec: str, prompt: str) -> str:
        """
        Generate a formal proof for the code and specification.
        
        Args:
            code: The implementation code
            spec: The formal specification
            prompt: Additional proof requirements
            
        Returns:
            Generated proof as a string
        """
        pass
    
    def get_token_usage(self) -> Optional[Dict[str, int]]:
        """
        Get token usage statistics if available.
        
        Returns:
            Dictionary with token usage info or None
        """
        return None
