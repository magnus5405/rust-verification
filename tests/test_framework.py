"""Tests for the benchmarking framework."""

import asyncio
import json
import tempfile
from pathlib import Path

import pytest

from src.benchmarks.task_runner import TaskRunner, load_task_from_json
from src.benchmarks.task_types import BenchmarkTask, Difficulty
from src.copilot.client import CopilotClient
from src.validators.aeneas import AeneasValidator


class TestTaskTypes:
    """Test task type data structures."""
    
    def test_benchmark_task_creation(self):
        """Test creating a BenchmarkTask."""
        task = BenchmarkTask(
            id="test_task",
            problem_statement="Test problem",
            difficulty=Difficulty.EASY,
            expected_properties=["prop1", "prop2"],
            language="rust",
        )
        
        assert task.id == "test_task"
        assert task.difficulty == Difficulty.EASY
        assert len(task.expected_properties) == 2
    
    def test_benchmark_task_from_string_difficulty(self):
        """Test creating a BenchmarkTask with string difficulty."""
        task = BenchmarkTask(
            id="test_task",
            problem_statement="Test problem",
            difficulty="medium",
            expected_properties=["prop1"],
        )
        
        assert task.difficulty == Difficulty.MEDIUM
    
    def test_load_task_from_json(self):
        """Test loading a task from JSON file."""
        # Create a temporary JSON file
        task_data = {
            "id": "json_task",
            "problem_statement": "Test from JSON",
            "difficulty": "hard",
            "expected_properties": ["property1"],
            "language": "rust",
        }
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump(task_data, f)
            temp_path = f.name
        
        try:
            task = load_task_from_json(Path(temp_path))
            assert task.id == "json_task"
            assert task.difficulty == Difficulty.HARD
        finally:
            Path(temp_path).unlink()


class TestCopilotClient:
    """Test Copilot client."""
    
    @pytest.mark.asyncio
    async def test_generate_code(self):
        """Test code generation."""
        client = CopilotClient(model_name="test-model")
        code = await client.generate_code("Write a simple function")
        
        assert isinstance(code, str)
        assert len(code) > 0
        assert "fn" in code.lower() or "function" in code.lower()
    
    @pytest.mark.asyncio
    async def test_token_usage(self):
        """Test token usage tracking."""
        client = CopilotClient()
        
        await client.generate_code("test prompt")
        usage = client.get_token_usage()
        
        assert usage is not None
        assert "prompt_tokens" in usage
        assert "completion_tokens" in usage
        assert usage["total_tokens"] > 0


class TestValidators:
    """Test validators."""
    
    @pytest.mark.asyncio
    async def test_aeneas_validator_skips(self):
        """Test that Aeneas validator skips (placeholder)."""
        validator = AeneasValidator()
        
        with tempfile.TemporaryDirectory() as tmpdir:
            result = await validator.validate(Path(tmpdir))
            
            assert result.validator_name == "aeneas"
            assert result.status.value == "skipped"


class TestTaskRunner:
    """Test task runner."""
    
    @pytest.mark.asyncio
    async def test_run_task_basic(self):
        """Test running a basic task."""
        task = BenchmarkTask(
            id="test_run",
            problem_statement="Simple test",
            difficulty=Difficulty.EASY,
            expected_properties=["works"],
        )
        
        model = CopilotClient(model_name="test")
        runner = TaskRunner(model=model, validators=[AeneasValidator()])
        
        result = await runner.run_task(task)
        
        assert result.task_id == "test_run"
        assert result.model_name == "test"
        assert result.artifacts is not None
        assert len(result.validation_results) == 1
    
    @pytest.mark.asyncio
    async def test_task_runner_generates_artifacts(self):
        """Test that task runner generates all artifacts."""
        task = BenchmarkTask(
            id="artifact_test",
            problem_statement="Generate artifacts",
            difficulty=Difficulty.MEDIUM,
            expected_properties=["complete"],
        )
        
        model = CopilotClient()
        runner = TaskRunner(model=model, validators=[])
        
        result = await runner.run_task(task)
        
        assert result.artifacts.rust_implementation
        assert result.artifacts.tests
        assert result.artifacts.specification
        assert result.artifacts.proof
        assert result.artifacts.generation_time >= 0
