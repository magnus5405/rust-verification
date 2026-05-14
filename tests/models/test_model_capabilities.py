from __future__ import annotations

from src.models.model_capabilities import (
    model_capabilities_from_ollama_show,
    ollama_context_window_tokens,
)


def test_ollama_context_window_reads_architecture_context_length() -> None:
    assert (
        ollama_context_window_tokens(
            {
                "model_info": {
                    "deepseek4.context_length": 1_048_576,
                    "deepseek4.embedding_length": 4096,
                }
            }
        )
        == 1_048_576
    )


def test_ollama_context_window_reads_num_ctx_parameter_text() -> None:
    assert ollama_context_window_tokens({"parameters": "PARAMETER num_ctx 262144\n"}) == 262144


def test_ollama_context_window_becomes_copilot_capability_override() -> None:
    capabilities = model_capabilities_from_ollama_show(
        {"model_info": {"deepseek4.context_length": 1_048_576}}
    )

    assert capabilities is not None
    assert capabilities.limits is not None
    assert capabilities.limits.max_context_window_tokens == 1_048_576
