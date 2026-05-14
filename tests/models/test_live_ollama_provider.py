from __future__ import annotations

from dataclasses import asdict, is_dataclass
import json
import os
import re
from typing import Any, cast
import urllib.request

import pytest
from pydantic import BaseModel

from src.models.model_interface import (
    SessionConfiguration,
    ToolRequest,
    ToolRequestHandler,
    ToolRequestResult,
    ToolRequestResultKind,
)
from src.models.provider_profiles import copilot_provider_config_for_provider, ollama_native_base_url
from src.tui.config.services.provider_models import discover_ollama_models
from src.tui.models import ResolvedProviderConfig

pytestmark = pytest.mark.live_ollama

OLLAMA_BASE_URL = "http://100.69.63.98:11434/v1"
OLLAMA_MODEL = "gpt-oss:20b"
OLLAMA_CAPABILITIES_MODEL = "deepseek-v4-pro:cloud"
OLLAMA_CAPABILITIES_CONTEXT_WINDOW = 1_048_576


def _skip_unless_enabled() -> None:
    if os.environ.get("RUN_LIVE_OLLAMA") != "1":
        pytest.skip("set RUN_LIVE_OLLAMA=1 to run live Ollama integration tests")


def _ollama_provider() -> ResolvedProviderConfig:
    return ResolvedProviderConfig(
        provider_id="ollama",
        type="ollama",
        base_url=os.environ.get("OLLAMA_BASE_URL", OLLAMA_BASE_URL),
        model=os.environ.get("OLLAMA_MODEL", OLLAMA_MODEL),
        wire_api="completions",
    )


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    return int(raw.replace("_", "").replace(",", ""))


def _ollama_show(base_url: str, model: str) -> dict[str, Any]:
    body = json.dumps({"model": model}).encode("utf-8")
    request = urllib.request.Request(
        f"{ollama_native_base_url(base_url)}/api/show",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read())
    return payload if isinstance(payload, dict) else {}


def _coerce_context_window(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        normalized = value.strip().replace("_", "").replace(",", "")
        if normalized.isdigit():
            return int(normalized)
    return None


def _context_key_matches(key: str) -> bool:
    normalized = re.sub(r"(?<!^)([A-Z])", r"_\1", key).replace(".", "_").lower()
    return normalized in {
        "context_length",
        "context_window",
        "context_window_tokens",
        "max_context_window_tokens",
        "num_ctx",
    } or normalized.endswith("_context_length")


def _context_window_tokens(payload: Any) -> int | None:
    if is_dataclass(payload) and not isinstance(payload, type):
        payload = asdict(payload)
    elif hasattr(payload, "to_dict") and callable(payload.to_dict):
        payload = payload.to_dict()

    candidates: list[int] = []
    stack: list[Any] = [payload]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for key, value in current.items():
                if isinstance(key, str) and _context_key_matches(key):
                    candidate = _coerce_context_window(value)
                    if candidate is not None:
                        candidates.append(candidate)
                if isinstance(value, dict | list):
                    stack.append(value)
            continue
        if isinstance(current, list):
            stack.extend(current)
            continue
        if isinstance(current, str):
            for match in re.finditer(r"(?m)^\s*(?:num_ctx|context_length)\s+(\d+)\s*$", current):
                candidates.append(int(match.group(1)))
    return max(candidates) if candidates else None


def _model_option_context_window_tokens(model: Any) -> int | None:
    for attr in ("context_window_tokens", "context_window", "max_context_window_tokens"):
        candidate = _coerce_context_window(getattr(model, attr, None))
        if candidate is not None:
            return candidate
    capabilities = getattr(model, "capabilities", None)
    if capabilities is not None:
        candidate = _context_window_tokens(capabilities)
        if candidate is not None:
            return candidate
    extra = getattr(model, "extra", None)
    if isinstance(extra, dict):
        return _context_window_tokens(extra)
    return _context_window_tokens(model)


def _copilot_session_classes() -> tuple[type[Any], type[Any]]:
    from src.models.adapters import _CopilotClientAdapterImpl
    from src.models.sdk.copilot import CopilotClientImpl

    return _CopilotClientAdapterImpl, CopilotClientImpl


class AllowAllRequestHandler(ToolRequestHandler):
    def handle_request(self, request: ToolRequest) -> ToolRequestResult:
        del request
        result = ToolRequestResult()
        result.kind = ToolRequestResultKind.ALLOWED_REQUEST
        return result


class EchoArgs(BaseModel):
    text: str


async def echo_tool(text: str) -> dict[str, str]:
    return {"echo": text}


def test_live_ollama_discovers_tool_capable_gpt_oss() -> None:
    _skip_unless_enabled()

    models = discover_ollama_models(_ollama_provider().base_url)

    assert OLLAMA_MODEL in {model.id for model in models}


def test_live_ollama_reports_deepseek_cloud_context_window_capability_to_tui() -> None:
    _skip_unless_enabled()

    provider = _ollama_provider()
    model_id = os.environ.get("OLLAMA_CAPABILITIES_MODEL", OLLAMA_CAPABILITIES_MODEL)
    expected_context_window = _env_int(
        "OLLAMA_CAPABILITIES_CONTEXT_WINDOW",
        OLLAMA_CAPABILITIES_CONTEXT_WINDOW,
    )

    ollama_details = _ollama_show(provider.base_url, model_id)
    assert _context_window_tokens(ollama_details) == expected_context_window

    models = discover_ollama_models(provider.base_url)
    discovered = next((model for model in models if model.id == model_id), None)

    assert discovered is not None, f"{model_id} was not returned by Ollama discovery."
    assert _model_option_context_window_tokens(discovered) == expected_context_window, (
        f"{model_id} should expose {expected_context_window:,} context tokens to the TUI; "
        f"got {_model_option_context_window_tokens(discovered)!r} from {discovered!r}."
    )


@pytest.mark.asyncio
async def test_live_ollama_creates_copilot_sdk_session_and_streams_chat() -> None:
    _skip_unless_enabled()

    provider = _ollama_provider()
    model_id = os.environ.get("OLLAMA_CAPABILITIES_MODEL", OLLAMA_CAPABILITIES_MODEL)
    expected_context_window = _env_int(
        "OLLAMA_CAPABILITIES_CONTEXT_WINDOW",
        OLLAMA_CAPABILITIES_CONTEXT_WINDOW,
    )
    discovered = next(
        (model for model in discover_ollama_models(provider.base_url) if model.id == model_id),
        None,
    )
    assert discovered is not None, f"{model_id} was not returned by Ollama discovery."
    assert _model_option_context_window_tokens(discovered) == expected_context_window

    CopilotClientAdapterImpl, CopilotClientImpl = _copilot_session_classes()
    client = CopilotClientImpl()
    adapter = CopilotClientAdapterImpl(client, logger=lambda _msg: None)
    session = None
    try:
        session = await adapter.create_session(
            SessionConfiguration(
                client="copilot",
                provider_id=provider.provider_id,
                provider_config=copilot_provider_config_for_provider(provider),
                model=model_id,
                model_capabilities=getattr(discovered, "capabilities", None),
                streaming=True,
                permission_handler=AllowAllRequestHandler(),
            )
        )
        seen: list[Any] = []
        session.on(seen.append)
        await session.send_and_wait({"prompt": "Reply with the single word ok.", "timeout": 120})
        assert getattr(session, "session_id", "")
        assert seen
    finally:
        await adapter.stop()


@pytest.mark.asyncio
async def test_live_ollama_session_accepts_custom_tools_mcp_and_skills_shape() -> None:
    _skip_unless_enabled()

    provider = _ollama_provider()
    from src.models.tools import ToolDef

    CopilotClientAdapterImpl, CopilotClientImpl = _copilot_session_classes()
    client = CopilotClientImpl()
    adapter = CopilotClientAdapterImpl(client, logger=lambda _msg: None)
    tool = ToolDef(
        name="echo_tool",
        description="Echo text back to the caller.",
        runtime=cast(Any, None),
        callable=echo_tool,
        paramtypes=EchoArgs,
    )
    try:
        session = await adapter.create_session(
            SessionConfiguration(
                client="copilot",
                provider_id=provider.provider_id,
                provider_config=copilot_provider_config_for_provider(provider),
                model=provider.model,
                streaming=True,
                tools=[tool],
                mcp_servers={},
                skill_directories=[],
                permission_handler=AllowAllRequestHandler(),
            )
        )
        assert getattr(session, "session_id", "")
    finally:
        await adapter.stop()
