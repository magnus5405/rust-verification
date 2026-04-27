"""GitHub Copilot SDK client wrapper backed by shared TUI settings resolution."""

from __future__ import annotations

import logging
from dataclasses import dataclass
import inspect
from typing import Any, Dict, List, Optional

try:
    from copilot.types import SessionConfig as CopilotSessionConfig
except ImportError:
    from copilot.session import SessionConfig as CopilotSessionConfig
from copilot import CopilotClient, CopilotSession
try:
    from copilot.client import SubprocessConfig as CopilotSubprocessConfig
except ImportError:
    CopilotSubprocessConfig = None

from src.models.config import _get_github_token as _shared_get_github_token, load_config
from src.models.config.log import log_to_file as _log_to_file
from src.models.model_interface import ModelSelectionOption

logger = logging.getLogger(__name__)

# Backward-compatible name used by tests and older call sites.
SdkClient = CopilotClient


def _copilot_client_config(token: str) -> Any:
    """Build the SDK client config across Copilot SDK releases."""
    config = {
        "use_logged_in_user": False,
        "github_token": token,
    }
    if CopilotSubprocessConfig is None:
        return config
    try:
        return CopilotSubprocessConfig(**config)
    except TypeError:
        return config


async def _call_create_session(sdk: CopilotClient, config: CopilotSessionConfig) -> CopilotSession:
    """Call create_session across SDK releases that accept either config or kwargs."""
    create_session = sdk.create_session
    try:
        signature = inspect.signature(create_session)
    except (TypeError, ValueError):
        signature = None

    if signature is not None:
        parameters = list(signature.parameters.values())
        if any(param.kind is inspect.Parameter.VAR_KEYWORD for param in parameters):
            return await create_session(**config)
        positional = [
            param
            for param in parameters
            if param.kind
            in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        keyword_names = {
            param.name
            for param in parameters
            if param.kind
            in (
                inspect.Parameter.KEYWORD_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
        }
        if not positional:
            return await create_session(
                **{key: value for key, value in config.items() if key in keyword_names}
            )
        if len(positional) == 1 and positional[0].name not in config:
            return await create_session(config)

    try:
        return await create_session(**config)
    except TypeError as keyword_error:
        try:
            return await create_session(config)
        except TypeError as positional_error:
            raise keyword_error from positional_error


def _validate_created_session(
    session: Any,
    *,
    require_workspace_path: bool = False,
) -> None:
    """Validate the SDK returned a session object with the metadata we rely on."""
    if session is None:
        raise RuntimeError("Copilot SDK create_session returned None.")

    session_id = getattr(session, "session_id", None)
    if not isinstance(session_id, str) or not session_id:
        raise RuntimeError(
            "Invalid Copilot SDK create_session response: missing non-empty session_id "
            f"on {type(session).__name__}."
        )

    if require_workspace_path:
        workspace_path = getattr(session, "workspace_path", None)
        if workspace_path is None or str(workspace_path) == "":
            raise RuntimeError(
                "Invalid Copilot SDK create_session response: missing workspace_path "
                "for a session configuration that requires one."
            )


def _requires_sdk_workspace_path(config: CopilotSessionConfig) -> bool:
    """Return whether the SDK response must include its own workspace path."""
    if "infinite_sessions" not in config:
        return False
    infinite_sessions = config.get("infinite_sessions")
    if infinite_sessions is None:
        return False
    if isinstance(infinite_sessions, dict):
        return infinite_sessions.get("enabled", True) is not False
    return bool(infinite_sessions)


def _load_copilot_config() -> Dict[str, Any]:
    """Load model config persisted by the config TUI."""
    cfg = load_config()
    sdk = cfg.get("selected_sdk")
    if sdk not in (None, "copilot"):
        return {}
    return cfg


def _get_github_token() -> str:
    """Resolve the Copilot token from shared persisted settings or env fallback."""
    return _shared_get_github_token()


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


class CopilotClientImpl:
    """Implementation of the Copilot SDK Client"""

    def __init__(
        self,
        model_name: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
    ):
        cfg = _load_copilot_config()
        resolved_model = model_name or cfg.get("copilot_model") or cfg.get("model") or "gpt-4"
        self.model_name = resolved_model
        self.config = config or {}

        self._reasoning_effort: Optional[str] = (config or {}).get("reasoning_effort") or (
            cfg.get("copilot_reasoning_effort") or cfg.get("reasoning_effort")
        )
        self._sdk: Optional[CopilotClient] = None
        self._started = False
        self._auth_login: str | None = None
        self._token_usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }
        self._interactions: List[InteractionRecord] = []
        logger.debug(
            "CopilotClient configured - default_model=%s default_reasoning=%s",
            resolved_model,
            self._reasoning_effort,
        )

    async def start(self) -> None:
        """Start the underlying SDK process and authenticate."""
        if self._started:
            return
        token = _get_github_token()
        self._sdk = SdkClient(_copilot_client_config(token))
        await self._sdk.start()
        auth = await self._sdk.get_auth_status()
        if not auth.isAuthenticated:
            raise RuntimeError("Copilot authentication failed. Check GITHUB_TOKEN.")
        self._auth_login = auth.login if isinstance(auth.login, str) else None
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
            self._auth_login = None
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

    async def create_session(
        self,
        copilot_config: CopilotSessionConfig
    ) -> CopilotSession:
        """Create a new SDK session with custom configuration."""
        await self._ensure_started()
        assert self._sdk is not None
        on_permission_request = copilot_config.get("on_permission_request")
        assert on_permission_request is not None, "Permission handler is required in config"
        session_config: CopilotSessionConfig = {
            "on_permission_request": on_permission_request,
            "tools": copilot_config.get("tools", None),
            "model": copilot_config.get("model", None),
            "streaming": copilot_config.get("streaming", False),
            "skill_directories": copilot_config.get("skill_directories", []),
            "system_message": copilot_config.get("system_message", None),
            "reasoning_effort": copilot_config.get("reasoning_effort", None),
            "mcp_servers": copilot_config.get("mcp_servers", {}),
            "custom_agents": copilot_config.get("custom_agents", []),
            "config_dir": copilot_config.get("config_dir", None),
            "working_directory": copilot_config.get("working_directory", None),
            "available_tools": copilot_config.get("available_tools", None),
            "excluded_tools": copilot_config.get("excluded_tools", None),
        }
        if "infinite_sessions" in copilot_config:
            session_config["infinite_sessions"] = copilot_config.get("infinite_sessions")
        logger.info(
            "Creating Copilot session - model=%s reasoning=%s",
            session_config.get("model") or self.model_name,
            session_config.get("reasoning_effort") or self._reasoning_effort,
        )
        session = await _call_create_session(self._sdk, session_config)
        _validate_created_session(
            session,
            require_workspace_path=_requires_sdk_workspace_path(session_config),
        )
        return session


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

    async def get_authenticated_user(self) -> str | None:
        """Return the authenticated user reported by the SDK when available."""
        await self._ensure_started()
        if self._auth_login:
            return self._auth_login
        assert self._sdk is not None
        auth = await self._sdk.get_auth_status()
        login = getattr(auth, "login", None)
        self._auth_login = login if isinstance(login, str) else None
        return self._auth_login

    async def _run_agent(
        self,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        raise NotImplementedError(
            "Use create_session and manage interactions manually for CopilotClient."
        )

    async def generate(self, prompt: str) -> str:
        raise NotImplementedError(
            "Use create_session and manage interactions manually for CopilotClient."
        )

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


__all__ = [
    "CopilotClient",
    "SdkClient",
    "InteractionRecord",
    "_get_github_token",
    "_load_copilot_config",
]
