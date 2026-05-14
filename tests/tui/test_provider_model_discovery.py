from __future__ import annotations

from typing import Any

import pytest

from src.tui.config.services import provider_models
from src.tui.config.services.provider_models import discover_ollama_models


def test_ollama_discovery_filters_models_without_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_json_request(
        url: str,
        *,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        body: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        del headers, timeout
        if url.endswith("/api/tags"):
            return {
                "models": [
                    {"name": "gpt-oss:20b", "model": "gpt-oss:20b"},
                    {"name": "plain:7b", "model": "plain:7b"},
                ]
            }
        assert method == "POST"
        assert body is not None
        if body["model"] == "gpt-oss:20b":
            return {
                "capabilities": ["completion", "tools", "thinking"],
                "model_info": {"gptoss.context_length": 1048576},
            }
        return {"capabilities": ["completion"]}

    monkeypatch.setattr(provider_models, "_json_request", fake_json_request)

    models = discover_ollama_models("http://100.90.196.94:11434")

    assert [model.id for model in models] == ["gpt-oss:20b"]
    assert models[0].capabilities is not None
    assert models[0].capabilities.limits is not None
    assert models[0].capabilities.limits.max_context_window_tokens == 1048576


def test_ollama_discovery_falls_back_to_openai_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_json_request(
        url: str,
        *,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        body: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        del method, headers, body, timeout
        if url.endswith("/api/tags"):
            raise OSError("native tags unavailable")
        assert url.endswith("/v1/models")
        return {"data": [{"id": "gpt-oss:20b"}, {"id": "gemma4:26b"}]}

    monkeypatch.setattr(provider_models, "_json_request", fake_json_request)

    models = discover_ollama_models("http://100.90.196.94:11434")

    assert [model.id for model in models] == ["gpt-oss:20b", "gemma4:26b"]
