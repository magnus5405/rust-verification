"""Example of creating a custom model implementation."""

from typing import Dict, Optional

from src.models.model_interface import ModelInterface


class CustomModel(ModelInterface):
    """
    Example custom model implementation.
    
    This demonstrates how to create a new model that can be used
    with the benchmarking framework. Replace the placeholder implementations
    with actual API calls to your model service.
    """
    
    def __init__(self, model_name: str = "custom-model", config: Optional[Dict] = None):
        """
        Initialize the custom model.
        
        Args:
            model_name: Name/identifier of the model
            config: Configuration dictionary (e.g., API keys, endpoints, parameters)
        """
        super().__init__(model_name, config)
        
        # Extract configuration
        self.api_key = config.get("api_key", "") if config else ""
        self.api_endpoint = config.get("api_endpoint", "https://api.example.com") if config else "https://api.example.com"
        self.temperature = config.get("temperature", 0.7) if config else 0.7
        
        # Track token usage
        self._token_usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0
        }
    
    async def generate_code(self, prompt: str) -> str:
        """
        Generate Rust code based on the prompt.
        
        Args:
            prompt: The problem description and requirements
            
        Returns:
            Generated Rust code as a string
        """
        # TODO: Replace with actual API call
        # Example:
        # response = await self._call_api({
        #     "prompt": prompt,
        #     "task": "code_generation",
        #     "language": "rust"
        # })
        # return response["code"]
        
        # Placeholder implementation
        code = """pub fn example_function(n: i32) -> i32 {
    // Generated implementation
    n * 2
}
"""
        self._update_token_usage(len(prompt), len(code))
        return code
    
    async def generate_spec(self, code: str, prompt: str) -> str:
        """
        Generate formal specification for the code.
        
        Args:
            code: The Rust code to generate a specification for
            prompt: Additional requirements and context
            
        Returns:
            Generated specification as a string
        """
        # TODO: Replace with actual API call
        spec = """// Specification:
// Precondition: n is a valid i32
// Postcondition: Returns n * 2
"""
        self._update_token_usage(len(code) + len(prompt), len(spec))
        return spec
    
    async def generate_tests(self, code: str, prompt: str) -> str:
        """
        Generate tests for the code.
        
        Args:
            code: The Rust code to test
            prompt: Test requirements
            
        Returns:
            Generated test code as a string
        """
        # TODO: Replace with actual API call
        tests = """#[cfg(test)]
mod tests {
    use super::*;
    
    #[test]
    fn test_example() {
        assert_eq!(example_function(5), 10);
    }
    
    #[test]
    fn test_zero() {
        assert_eq!(example_function(0), 0);
    }
}
"""
        self._update_token_usage(len(code) + len(prompt), len(tests))
        return tests
    
    async def generate_proof(self, code: str, spec: str, prompt: str) -> str:
        """
        Generate a formal proof for the code and specification.
        
        Args:
            code: The implementation
            spec: The formal specification
            prompt: Additional proof requirements
            
        Returns:
            Generated proof as a string
        """
        # TODO: Replace with actual API call
        proof = """theorem example_correct:
  ∀ n : ℤ, example_function n = n * 2
"""
        self._update_token_usage(len(code) + len(spec) + len(prompt), len(proof))
        return proof
    
    def get_token_usage(self) -> Optional[Dict[str, int]]:
        """
        Get token usage statistics.
        
        Returns:
            Dictionary with token counts
        """
        return self._token_usage.copy()
    
    def _update_token_usage(self, input_length: int, output_length: int):
        """
        Update token usage statistics.
        
        Args:
            input_length: Length of input text
            output_length: Length of output text
        """
        # Rough estimate: 1 token ≈ 4 characters
        prompt_tokens = input_length // 4
        completion_tokens = output_length // 4
        
        self._token_usage["prompt_tokens"] += prompt_tokens
        self._token_usage["completion_tokens"] += completion_tokens
        self._token_usage["total_tokens"] += prompt_tokens + completion_tokens
    
    async def _call_api(self, payload: Dict) -> Dict:
        """
        Make an API call to the model service.
        
        Args:
            payload: Request payload
            
        Returns:
            API response as dictionary
        """
        # TODO: Implement actual API call
        # Example using httpx:
        # import httpx
        # async with httpx.AsyncClient() as client:
        #     response = await client.post(
        #         self.api_endpoint,
        #         json=payload,
        #         headers={"Authorization": f"Bearer {self.api_key}"}
        #     )
        #     return response.json()
        
        raise NotImplementedError("API call not implemented")


# Example usage:
# from examples.custom_model import CustomModel
# 
# model = CustomModel(
#     model_name="my-custom-model",
#     config={
#         "api_key": "your-api-key",
#         "api_endpoint": "https://api.example.com/v1/generate",
#         "temperature": 0.7
#     }
# )
# 
# code = await model.generate_code("Implement a function that...")
