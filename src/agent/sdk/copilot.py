"""GitHub Copilot SDK client wrapper.

Loads model configuration from config.yaml, authenticates via GITHUB_TOKEN,
and exposes task-specific generation methods through a shared model interface.
"""

from __future__ import annotations

from json import tool
import logging
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from copilot import CopilotClient as SdkClient, PermissionHandler
from copilot.generated.session_events import SessionEventType

from copilot.types import PermissionRequest
from copilot.types import PermissionRequestResult

from src.agent.config import load_config
from src.agent.log import log_to_file as _log_to_file
from src.models.model_interface import ModelInterface, ToolRequest, ToolRequestResult, ToolRequestHandler, ModelConfiguration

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

def CopilotRequestHandler(requestHandler: ToolRequestHandler) -> Callable[[PermissionRequest, dict[str, str]], PermissionRequestResult]:
    """Adapter to convert a generic ToolRequestHandler into a Copilot permission request handler."""
    def _handler(
        copilot_request: PermissionRequest,
        context: dict[str, str],
    ) -> PermissionRequestResult:
        #Get field values from the Copilot request and convert to our generic ToolRequest format
        tool_request = ToolRequest(
            name=copilot_request.tool_name,
            tool_call_id=copilot_request.tool_call_id,
            arguments=copilot_request.args,
            intention_summary=copilot_request.intention,
            tool_title=copilot_request.full_command_text,
        )
        #Call the provided request handler and convert the result back to Copilot format
        result: ToolRequestResult = requestHandler.handle_request(tool_request)
        copilot_result = PermissionRequestResult(
            kind=result.get_kind(),
            rules=result.get_rules(),
            feedback=result.get_feedback(),
            message=result.get_message(),
            path=result.get_path(),
        )
        return copilot_result
        
    return _handler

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

    async def create_session(self, config: ModelConfiguration):
        """Create a new SDK session with custom configuration."""

        copilotRequestHandler = CopilotRequestHandler(config.get_permission_handler())

        configuration_dict: Dict[str, Any] = {
            "model": config.get_model_id(),
            "streaming": config.get_streaming_enabled(),
            "system_prompt": config.get_system_prompt(),
            "on_permission_request": copilotRequestHandler,
        }

        if config.get_reasoning_effort() != "":
            configuration_dict["reasoning_effort"] = config.get_reasoning_effort()

        await self._ensure_started()
        assert self._sdk is not None
        return await self._sdk.create_session(configuration_dict)  # type: ignore[arg-type]

    async def _run_agent(
        self,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        raise NotImplementedError("Use create_session and manage interactions manually for CopilotClient.")

    async def generate(self, prompt: str) -> str:
        raise NotImplementedError("Use create_session and manage interactions manually for CopilotClient.")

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
