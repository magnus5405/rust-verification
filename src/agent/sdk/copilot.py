"""GitHub Copilot SDK client wrapper.

Loads model configuration from config.yaml, authenticates via GITHUB_TOKEN,
and exposes task-specific generation methods through a shared model interface.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from copilot import CopilotClient as SdkClient, PermissionHandler
from copilot.generated.session_events import SessionEventType

from src.agent.config import load_config
from src.agent.log import log_to_file as _log_to_file
from src.models.model_interface import ModelInterface, ModelSelectionOption

logger = logging.getLogger(__name__)


def _load_copilot_config() -> Dict[str, Any]:
    """Load model config persisted by the config TUI."""
    cfg = load_config()
    sdk = cfg.get("sdk")
    if sdk not in (None, "copilot"):
        return {}
    return cfg


def _get_github_token() -> str:
    """Resolve GITHUB_TOKEN from .env / environment."""
    try:
        from dotenv import load_dotenv

        load_dotenv(str(Path(__file__).resolve().parents[3] / ".env"))
    except ImportError:
        pass
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        raise EnvironmentError("GITHUB_TOKEN not set. Add it to .env in the project root.")
    return token


@dataclass
class InteractionRecord:
    """Metadata captured for a single AI interaction."""

    agent: str
    started_at: float
    finished_at: float
    elapsed_seconds: float
    input_tokens: int = 0
    output_tokens: int = 0
    response_length: int = 0
    model: str = ""
    reasoning_effort: Optional[str] = None
    error: Optional[str] = None


class CopilotClient(ModelInterface):
    """Copilot SDK model client implementing the generic model interface."""

    def __init__(
        self,
        model_name: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
    ):
        cfg = _load_copilot_config()
        resolved_model = model_name or cfg.get("model", "gpt-4")
        super().__init__(resolved_model, config)

        self._reasoning_effort: Optional[str] = (config or {}).get("reasoning_effort") or cfg.get(
            "reasoning_effort"
        )
        self._sdk: Optional[SdkClient] = None
        self._started = False
        self._token_usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }
        self._interactions: List[InteractionRecord] = []
        logger.info(
            "CopilotClient configured - model=%s reasoning=%s",
            resolved_model,
            self._reasoning_effort,
        )

    async def start(self) -> None:
        """Start the underlying SDK process and authenticate."""
        if self._started:
            return
        token = _get_github_token()
        self._sdk = SdkClient(
            {
                "use_logged_in_user": False,
                "github_token": token,
            }
        )
        await self._sdk.start()
        auth = await self._sdk.get_auth_status()
        if not auth.isAuthenticated:
            raise RuntimeError("Copilot authentication failed. Check GITHUB_TOKEN.")
        self._started = True
        logger.info("Copilot SDK started and authenticated.")
        _log_to_file(
            {
                "event": "client_started",
                "model": self.model_name,
                "reasoning_effort": self._reasoning_effort,
            },
            source="client",
        )

    async def stop(self) -> None:
        """Shut down the SDK process."""
        if self._sdk:
            try:
                await self._sdk.stop()
            except Exception:
                pass
            self._sdk = None
            self._started = False
            logger.info("Copilot SDK stopped.")
            _log_to_file(
                {
                    "event": "client_stopped",
                    "summary": self.get_session_summary(),
                },
                source="client",
            )

    async def _ensure_started(self) -> None:
        if not self._started:
            await self.start()

    async def create_session(self, config: Dict[str, Any]):
        """Create a new SDK session with custom configuration."""
        await self._ensure_started()
        assert self._sdk is not None
        return await self._sdk.create_session(config)  # type: ignore[arg-type]

    async def list_models(self) -> List[ModelSelectionOption]:
        """Return enabled model metadata from the SDK."""
        await self._ensure_started()
        assert self._sdk is not None

        models = await self._sdk.list_models()
        options: List[ModelSelectionOption] = []
        for model in models:
            policy = getattr(model, "policy", None)
            if policy and getattr(policy, "state", None) == "disabled":
                continue
            options.append(
                ModelSelectionOption(
                    id=str(getattr(model, "id", "")),
                    name=str(getattr(model, "name", "")),
                    supported_reasoning_efforts=list(
                        getattr(model, "supported_reasoning_efforts", []) or []
                    ),
                    default_reasoning_effort=getattr(model, "default_reasoning_effort", None),
                )
            )
        return options

    async def _run_agent(
        self,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        """Run one SDK-backed agent invocation and capture metadata."""
        await self._ensure_started()
        assert self._sdk is not None

        session_cfg: Dict[str, Any] = {
            "model": self.model_name,
            "streaming": True,
            "system_prompt": system_prompt,
            "on_permission_request": PermissionHandler.approve_all,
        }
        if self._reasoning_effort:
            session_cfg["reasoning_effort"] = self._reasoning_effort

        session = await self._sdk.create_session(session_cfg)  # type: ignore[arg-type]

        response_parts: List[str] = []
        input_tokens = 0
        output_tokens = 0

        def _on_event(event: Any) -> None:
            nonlocal input_tokens, output_tokens
            if event.type == SessionEventType.ASSISTANT_MESSAGE_DELTA:
                response_parts.append(event.data.delta_content)
            elif event.type == SessionEventType.ASSISTANT_USAGE:
                input_tokens += getattr(event.data, "input_tokens", 0)
                output_tokens += getattr(event.data, "output_tokens", 0)

        session.on(_on_event)

        t0 = time.monotonic()
        error: Optional[str] = None
        response_text = ""
        try:
            await session.send_and_wait({"prompt": user_prompt})
            response_text = "".join(response_parts)
            return response_text
        except Exception as exc:
            error = str(exc)
            logger.error("Agent %s failed: %s", agent_name, error)
            raise
        finally:
            t1 = time.monotonic()
            if not response_text:
                response_text = "".join(response_parts)

            record = InteractionRecord(
                agent=agent_name,
                started_at=t0,
                finished_at=t1,
                elapsed_seconds=round(t1 - t0, 3),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                response_length=len(response_text),
                model=self.model_name,
                reasoning_effort=self._reasoning_effort,
                error=error,
            )
            self._interactions.append(record)

            self._token_usage["prompt_tokens"] += input_tokens
            self._token_usage["completion_tokens"] += output_tokens
            self._token_usage["total_tokens"] += input_tokens + output_tokens

            logger.info(
                "Agent %-12s  tokens=%d+%d  time=%.1fs  len=%d",
                agent_name,
                input_tokens,
                output_tokens,
                record.elapsed_seconds,
                record.response_length,
            )

            _log_to_file({"event": "interaction", **asdict(record)}, source="client")

    async def generate(self, prompt: str) -> str:
        """Generate text output from a single prompt."""
        system_prompt = (
            "You are an expert Rust and formal verification assistant. "
            "Follow the prompt exactly and return only the requested artifact."
        )
        return await self._run_agent("generate", system_prompt, prompt)

    async def generate_code(self, prompt: str) -> str:
        """Generate Rust code for the given task prompt."""
        system_prompt = (
            "You are an expert Rust developer. "
            "Return only Rust code implementing the requested task."
        )
        return await self._run_agent("code", system_prompt, prompt)

    async def generate_spec(self, code: str, expected_properties: str) -> str:
        """Generate a formal specification for Rust code and expected properties."""
        system_prompt = (
            "You are an expert in formal methods. " "Produce a concise, checkable specification."
        )
        user_prompt = (
            "Given this Rust code:\n"
            f"```rust\n{code}\n```\n\n"
            "Expected properties:\n"
            f"{expected_properties}"
        )
        return await self._run_agent("spec", system_prompt, user_prompt)

    async def generate_tests(self, code: str, requirements: str) -> str:
        """Generate Rust tests for the provided code and test requirements."""
        system_prompt = "You are an expert Rust test engineer. " "Return Rust tests only."
        user_prompt = (
            "Write tests for this Rust code:\n"
            f"```rust\n{code}\n```\n\n"
            "Test requirements:\n"
            f"{requirements}"
        )
        return await self._run_agent("tests", system_prompt, user_prompt)

    async def generate_proof(self, code: str, spec: str, requirements: str) -> str:
        """Generate a Lean proof artifact from Rust code and specification."""
        system_prompt = (
            "You are an expert in Lean and Rust verification. "
            "Produce proof-oriented Lean code or proof guidance as requested."
        )
        user_prompt = (
            "Rust implementation:\n"
            f"```rust\n{code}\n```\n\n"
            "Specification:\n"
            f"{spec}\n\n"
            "Proof requirements:\n"
            f"{requirements}"
        )
        return await self._run_agent("proof", system_prompt, user_prompt)

    def get_token_usage(self) -> Optional[Dict[str, int]]:
        """Cumulative token usage across all interactions."""
        return self._token_usage.copy()

    def get_interactions(self) -> List[Dict[str, Any]]:
        """Return all recorded interaction metadata as serializable dicts."""
        return [
            {
                "agent": r.agent,
                "started_at": r.started_at,
                "finished_at": r.finished_at,
                "elapsed_seconds": r.elapsed_seconds,
                "input_tokens": r.input_tokens,
                "output_tokens": r.output_tokens,
                "response_length": r.response_length,
                "model": r.model,
                "reasoning_effort": r.reasoning_effort,
                "error": r.error,
            }
            for r in self._interactions
        ]

    def get_session_summary(self) -> Dict[str, Any]:
        """Aggregate summary of all interactions in this client session."""
        total_input = sum(r.input_tokens for r in self._interactions)
        total_output = sum(r.output_tokens for r in self._interactions)
        total_time = sum(r.elapsed_seconds for r in self._interactions)
        return {
            "model": self.model_name,
            "reasoning_effort": self._reasoning_effort,
            "interaction_count": len(self._interactions),
            "total_input_tokens": total_input,
            "total_output_tokens": total_output,
            "total_tokens": total_input + total_output,
            "total_elapsed_seconds": round(total_time, 3),
            "interactions": self.get_interactions(),
        }


__all__ = ["CopilotClient", "InteractionRecord", "_get_github_token", "_load_copilot_config"]
