"""Task runner for executing benchmarks."""

import asyncio
import json
import logging
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from src.benchmarks.task_types import (
    BenchmarkRunResult,
    BenchmarkTask,
    GenerationArtifacts,
)
from src.models.model_interface import ModelInterface
from src.validators.base import ValidatorBase

logger = logging.getLogger(__name__)


class TaskRunner:
    """Orchestrates benchmark execution."""
    
    def __init__(
        self,
        model: ModelInterface,
        validators: List[ValidatorBase],
        workspace_dir: Optional[Path] = None,
    ):
        """
        Initialize task runner.
        
        Args:
            model: The AI model to use for generation
            validators: List of validators to run
            workspace_dir: Optional persistent workspace directory
        """
        self.model = model
        self.validators = validators
        self.workspace_dir = workspace_dir
    
    async def run_task(self, task: BenchmarkTask) -> BenchmarkRunResult:
        """
        Run a complete benchmark task.
        
        Args:
            task: The benchmark task to execute
            
        Returns:
            BenchmarkRunResult with complete results
        """
        logger.info(f"Running task: {task.id}")
        start_time = time.time()
        
        try:
            # Create temporary workspace
            workspace = self._create_workspace(task)
            
            # Generate artifacts
            artifacts = await self._generate_artifacts(task, workspace)
            
            # Run validators
            validation_results = await self._run_validators(workspace)
            
            # Calculate overall success
            success = all(
                vr.status.value in ["passed", "skipped"]
                for vr in validation_results
            )
            
            total_time = time.time() - start_time
            
            return BenchmarkRunResult(
                task_id=task.id,
                model_name=self.model.model_name,
                timestamp=datetime.now(),
                artifacts=artifacts,
                validation_results=validation_results,
                total_time=total_time,
                success=success,
            )
        
        except Exception as e:
            logger.error(f"Error running task: {e}", exc_info=True)
            return BenchmarkRunResult(
                task_id=task.id,
                model_name=self.model.model_name,
                timestamp=datetime.now(),
                artifacts=GenerationArtifacts(
                    rust_implementation="",
                    tests="",
                    specification="",
                    proof="",
                    generation_time=0.0,
                ),
                validation_results=[],
                total_time=time.time() - start_time,
                success=False,
                error=str(e),
            )
    
    def _create_workspace(self, task: BenchmarkTask) -> Path:
        """Create a workspace directory for the task."""
        if self.workspace_dir:
            workspace = self.workspace_dir / task.id
            workspace.mkdir(parents=True, exist_ok=True)
        else:
            workspace = Path(tempfile.mkdtemp(prefix=f"bench_{task.id}_"))
        
        logger.info(f"Created workspace: {workspace}")
        return workspace
    
    async def _generate_artifacts(
        self, task: BenchmarkTask, workspace: Path
    ) -> GenerationArtifacts:
        """Generate all artifacts using the model."""
        logger.info("Generating artifacts...")
        gen_start = time.time()
        
        # Generate code
        code_prompt = self._build_code_prompt(task)
        rust_code = await self.model.generate_code(code_prompt)
        
        # Generate tests
        test_prompt = self._build_test_prompt(task)
        tests = await self.model.generate_tests(rust_code, test_prompt)
        
        # Generate specification
        spec_prompt = self._build_spec_prompt(task)
        spec = await self.model.generate_spec(rust_code, spec_prompt)
        
        # Generate proof
        proof_prompt = self._build_proof_prompt(task)
        proof = await self.model.generate_proof(rust_code, spec, proof_prompt)
        
        generation_time = time.time() - gen_start
        
        # Write artifacts to workspace
        self._write_artifacts(workspace, rust_code, tests, spec, proof)
        
        return GenerationArtifacts(
            rust_implementation=rust_code,
            tests=tests,
            specification=spec,
            proof=proof,
            generation_time=generation_time,
            token_usage=self.model.get_token_usage(),
        )
    
    def _build_code_prompt(self, task: BenchmarkTask) -> str:
        """Build prompt for code generation."""
        return f"""Generate Rust code for the following problem:

Problem: {task.problem_statement}

Difficulty: {task.difficulty.value}

Expected Properties:
{chr(10).join(f"- {prop}" for prop in task.expected_properties)}

Provide a complete, working Rust implementation.
"""
    
    def _build_test_prompt(self, task: BenchmarkTask) -> str:
        """Build prompt for test generation."""
        return f"""Generate comprehensive tests for this implementation.

Expected Properties to test:
{chr(10).join(f"- {prop}" for prop in task.expected_properties)}
"""
    
    def _build_spec_prompt(self, task: BenchmarkTask) -> str:
        """Build prompt for specification generation."""
        return f"""Generate a formal specification for this implementation.

Properties to specify:
{chr(10).join(f"- {prop}" for prop in task.expected_properties)}
"""
    
    def _build_proof_prompt(self, task: BenchmarkTask) -> str:
        """Build prompt for proof generation."""
        return f"""Generate a formal proof that the implementation satisfies the specification.

Properties to prove:
{chr(10).join(f"- {prop}" for prop in task.expected_properties)}
"""
    
    def _write_artifacts(
        self,
        workspace: Path,
        code: str,
        tests: str,
        spec: str,
        proof: str,
    ) -> None:
        """Write generated artifacts to the workspace."""
        # Create Cargo project structure
        src_dir = workspace / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        
        # Write main code
        (src_dir / "lib.rs").write_text(code + "\n\n" + tests)
        
        # Write Cargo.toml
        cargo_toml = workspace / "Cargo.toml"
        cargo_toml.write_text("""[package]
name = "benchmark"
version = "0.1.0"
edition = "2021"

[dependencies]
""")
        
        # Write specification (as a separate file)
        (workspace / "specification.txt").write_text(spec)
        
        # Write proof (as a Lean file if it looks like Lean)
        if "theorem" in proof.lower() or "lemma" in proof.lower():
            (workspace / "proof.lean").write_text(proof)
        else:
            (workspace / "proof.txt").write_text(proof)
        
        logger.info(f"Wrote artifacts to {workspace}")
    
    async def _run_validators(self, workspace: Path) -> List:
        """Run all validators on the workspace."""
        logger.info(f"Running {len(self.validators)} validators...")
        
        # Run validators concurrently
        tasks = [validator.validate(workspace) for validator in self.validators]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Handle any exceptions
        validation_results = []
        for result in results:
            if isinstance(result, Exception):
                logger.error(f"Validator raised exception: {result}")
                # Create error result (would need to know which validator failed)
                continue
            validation_results.append(result)
        
        return validation_results


def load_task_from_json(json_path: Path) -> BenchmarkTask:
    """
    Load a benchmark task from a JSON file.
    
    Args:
        json_path: Path to the JSON task definition
        
    Returns:
        BenchmarkTask object
    """
    with open(json_path, "r") as f:
        data = json.load(f)
    
    return BenchmarkTask(
        id=data["id"],
        problem_statement=data["problem_statement"],
        difficulty=data["difficulty"],
        expected_properties=data["expected_properties"],
        language=data.get("language", "rust"),
        metadata=data.get("metadata", {}),
    )
