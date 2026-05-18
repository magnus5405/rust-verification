"""GitHub Copilot SDK client wrapper backed by shared TUI settings resolution."""

from __future__ import annotations
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, cast

from copilot import CopilotClient, CopilotSession
from copilot.session import SessionConfig as CopilotSessionConfig
from copilot.client import SubprocessConfig as CopilotSubprocessConfig


from src.models.config.config import ModelConfiguration, SettingsManager
from src.models.config.log import log_to_file as _log_to_file
from src.models.model_interface import ModelSelectionOption
from src.models.provider_profiles import normalize_base_url, normalize_provider_type

# Built-in tools for Copilot SDK
BUILTIN_COPILOT_TOOLS = ["apply_patch",
                                   "bash",
                                   "glob",
                                   "list_agents", 
                                   "list_bash",
                                   "read_agent",
                                   "read_bash",
                                   "report_intent",
                                   "rg",
                                   "skill",
                                   "sql",
                                   "stop_bash",
                                   "task",
                                   "view",
                                   "web_fetch",
                                   "write_bash"]

from src.models.tools import GLOBAL_ALLOWED_TOOLS

# We exclude all built-in tools unless they are explicitly allowed in the global config
EXCLUDED_COPILOT_TOOLS = [tool for tool in BUILTIN_COPILOT_TOOLS if tool not in GLOBAL_ALLOWED_TOOLS]



logger = logging.getLogger(__name__)

# Backward-compatible name used by tests and older call sites.
SdkClient = CopilotClient

def _copilot_client_config(token: str | None) -> CopilotSubprocessConfig:
    """Build the SDK client config across Copilot SDK releases."""
    return CopilotSubprocessConfig(
        use_logged_in_user = False,
        github_token = token,
        session_idle_timeout_seconds = 60,
        log_level = "debug",
    )


async def _call_create_session(sdk: CopilotClient, config: CopilotSessionConfig) -> CopilotSession:
    permission_handler = config.get("on_permission_request")
    if permission_handler is None:
        raise ValueError("on_permission_request handler is required in session config.")
    config_any = cast(Mapping[str, Any], config)

    kwargs: dict[str, Any] = {
        "session_id": config.get("session_id", None),
        "client_name": config.get("client_name", None),
        "model": config.get("model", None),
        "reasoning_effort": config.get("reasoning_effort", None),
        "tools": config.get("tools", None),
        "system_message": config.get("system_message", None),
        "available_tools": config.get("available_tools", None),
        "on_permission_request": permission_handler,
        "on_user_input_request": config.get("on_user_input_request", None),
        "hooks": config.get("hooks", None),
        "working_directory": config.get("working_directory", None),
        "provider": config.get("provider", None),
        "streaming": config.get("streaming", False),
        "mcp_servers": config.get("mcp_servers", {}),
        "custom_agents": config.get("custom_agents", []),
        "default_agent": config.get("default_agent", None),
        "include_sub_agent_streaming_events": config.get(
            "include_sub_agent_streaming_events",
            None,
        ),
        "agent": config.get("agent", None),
        "config_dir": config.get("config_dir", None),
        "skill_directories": config.get("skill_directories", []),
        "disabled_skills": config.get("disabled_skills", []),
        "infinite_sessions": config.get("infinite_sessions", None),
        "github_token": config_any.get("github_token", None),
        "on_event": config.get("on_event", None),
        "commands": config.get("commands", None),
        "on_elicitation_request": config.get("on_elicitation_request", None),
        "create_session_fs_handler": config.get("create_session_fs_handler", None),
    }
    model_capabilities = config_any.get("model_capabilities", None)
    if model_capabilities is not None:
        kwargs["model_capabilities"] = model_capabilities

    return await sdk.create_session(**kwargs)



def _validate_created_session(
    session: CopilotSession,
    *,
    require_workspace_path: bool = False,
) -> None:
    """Validate the SDK returned a session object with the metadata we rely on."""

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


def _requires_sdk_workspace_path(config: Mapping[str, Any]) -> bool:
    """Return whether the SDK response must include its own workspace path."""
    if "infinite_sessions" not in config:
        return False
    infinite_sessions = config.get("infinite_sessions")
    if infinite_sessions is None:
        return False
    if isinstance(infinite_sessions, dict):
        return infinite_sessions.get("enabled", True) is not False
    return bool(infinite_sessions)


def _provider_kind_value(value: Any) -> str:
    if isinstance(value, Enum):
        return str(value.value)
    return str(value or "")


def _provider_uses_optional_github_auth(config: Mapping[str, Any]) -> bool:
    """Return True when a provider session can run without GitHub auth."""

    raw_provider_kind = (
        config.get("_provider_kind")
        or config.get("_provider_type")
        or config.get("provider_kind")
        or config.get("provider_type")
    )
    raw_provider_kind_text = _provider_kind_value(raw_provider_kind)
    provider_kind = (
        normalize_provider_type(raw_provider_kind_text) if raw_provider_kind_text else ""
    )
    if provider_kind in {"ollama", "openai-compatible"}:
        return True
    if provider_kind in {"copilot", "github-copilot", "openai", "anthropic"}:
        return False

    provider = config.get("provider")
    if not isinstance(provider, Mapping):
        return False

    provider_type = normalize_provider_type(str(provider.get("type") or ""))
    if provider_type != "openai":
        return False

    base_url = str(provider.get("base_url") or "")
    if not base_url:
        return False
    return "api.openai.com" not in normalize_base_url(base_url)


def _requires_github_auth_for_session_config(config: Mapping[str, Any]) -> bool:
    """Return whether creating a session requires a GitHub-authenticated SDK host."""

    return not _provider_uses_optional_github_auth(config)



def _get_github_token() -> str:
    """Backward-compatible token resolver used by tests and old call sites."""

    return SettingsManager.get_github_token()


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
        config: Optional[ModelConfiguration] = None,
    ):
        if config is not None:
            self.model_name = config.model_name
            self._reasoning_effort = config.reasoning_effort
        else:
            self.model_name = "default"
            self._reasoning_effort = None

        self._sdk: Optional[CopilotClient] = None
        self._started = False
        self._github_auth_enabled = False
        self._auth_login: str | None = None
        self._token_usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }
        self._interactions: List[InteractionRecord] = []
        logger.debug(
            "CopilotClient configured - default_model=%s default_reasoning=%s",
            self.model_name,
            self._reasoning_effort,
        )

    async def start(self) -> None:
        """Start the underlying SDK process and authenticate."""
        await self._start(require_github_auth=True)

    async def _start(self, *, require_github_auth: bool) -> None:
        """Start the SDK process, optionally without GitHub authentication."""
        if self._started:
            if require_github_auth and not self._github_auth_enabled:
                await self.stop()
            else:
                return
        token = _get_github_token() if require_github_auth else None
        self._sdk = SdkClient(_copilot_client_config(token))
        await self._sdk.start()
        if require_github_auth:
            auth = await self._sdk.get_auth_status()
            if not auth.isAuthenticated:
                raise RuntimeError("Copilot authentication failed. Check GITHUB_TOKEN.")
            self._auth_login = auth.login if isinstance(auth.login, str) else None
        else:
            self._auth_login = None
        self._started = True
        self._github_auth_enabled = require_github_auth
        logger.info(
            "Copilot SDK started%s.",
            " and authenticated" if require_github_auth else " for custom provider",
        )
        _log_to_file(
            {
                "event": "client_started",
                "model": self.model_name,
                "reasoning_effort": self._reasoning_effort,
                "github_auth": require_github_auth,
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
            self._github_auth_enabled = False
            self._auth_login = None
            logger.info("Copilot SDK stopped.")
            _log_to_file(
                {
                    "event": "client_stopped",
                    "summary": self.get_session_summary(),
                },
                source="client",
            )

    async def _ensure_started(self, *, require_github_auth: bool = True) -> None:
        if not self._started:
            await self._start(require_github_auth=require_github_auth)
        elif require_github_auth and not self._github_auth_enabled:
            await self._start(require_github_auth=True)

    async def create_session(
        self,
        copilot_config: CopilotSessionConfig
    ) -> CopilotSession:
        """Create a new SDK session with custom configuration."""
        config_mapping = cast(Mapping[str, Any], copilot_config)
        await self._ensure_started(
            require_github_auth=_requires_github_auth_for_session_config(config_mapping)
        )
        assert self._sdk is not None
        on_permission_request = copilot_config.get("on_permission_request")
        assert on_permission_request is not None, "Permission handler is required in config"

        
        session_config: CopilotSessionConfig = {
            "on_permission_request": on_permission_request,
            "streaming": copilot_config.get("streaming", False),
            "skill_directories": copilot_config.get("skill_directories", []),
            "mcp_servers": copilot_config.get("mcp_servers", {}),
            "custom_agents": copilot_config.get("custom_agents", []),
            "include_sub_agent_streaming_events": copilot_config.get(
                "include_sub_agent_streaming_events",
                True,
            ),
            "excluded_tools": EXCLUDED_COPILOT_TOOLS,
        }

        tools = copilot_config.get("tools", None)
        if tools is not None:
            session_config["tools"] = tools

        model = copilot_config.get("model", None)
        if model is not None:
            session_config["model"] = model

        provider = copilot_config.get("provider", None)
        if provider is not None:
            session_config["provider"] = provider

        model_capabilities = cast(Mapping[str, Any], copilot_config).get(
            "model_capabilities",
            None,
        )
        if model_capabilities is not None:
            cast(dict[str, Any], session_config)["model_capabilities"] = model_capabilities

        default_agent = copilot_config.get("default_agent", None)
        if default_agent is not None:
            session_config["default_agent"] = default_agent

        github_token = copilot_config.get("github_token", None)
        if github_token is not None:
            cast(dict[str, Any], session_config)["github_token"] = github_token

        available_tools = copilot_config.get("available_tools", None)
        if available_tools is not None:
            session_config["available_tools"] = available_tools

        config_dir = copilot_config.get("config_dir", None)
        if config_dir is not None:
            session_config["config_dir"] = config_dir

        working_directory = copilot_config.get("working_directory", None)
        if working_directory is not None:
            session_config["working_directory"] = working_directory

        reasoning_effort = copilot_config.get("reasoning_effort")
        if reasoning_effort is not None:
            session_config["reasoning_effort"] = reasoning_effort

        tools = copilot_config.get("tools", None)
        if tools is not None:
            session_config["tools"] = tools

        model = copilot_config.get("model", None)
        if model is not None:
            session_config["model"] = model

        config_dir = copilot_config.get("config_dir", None)
        if config_dir is not None:
            session_config["config_dir"] = config_dir

        working_directory = copilot_config.get("working_directory", None)
        if working_directory is not None:
            session_config["working_directory"] = working_directory

        reasoning_effort = copilot_config.get("reasoning_effort")
        if reasoning_effort is not None:
            session_config["reasoning_effort"] = reasoning_effort

        infinite_sessions = copilot_config.get("infinite_sessions")
        if infinite_sessions is not None:
            session_config["infinite_sessions"] = infinite_sessions

        system_message = copilot_config.get("system_message", None)
        if system_message is not None:
            session_config["system_message"] = system_message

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
                    capabilities=getattr(model, "capabilities", None),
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
]
