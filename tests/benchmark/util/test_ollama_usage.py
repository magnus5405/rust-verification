"""Tests for ollama_usage.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.benchmark.util.ollama_usage import (
    OllamaUsage,
    _USAGE_BAR_RE,
    _load_cookie,
    fetch_ollama_usage,
)

# ---------------------------------------------------------------------------
# Sample HTML matching the real ollama.com/settings page structure
# ---------------------------------------------------------------------------

_SAMPLE_HTML = """\
<div class="flex flex-col space-y-6">
  <h2 class="text-xl font-medium flex items-center space-x-2">
    <span>Cloud Usage</span>
    <span class="text-xs font-normal px-2 py-0.5 rounded-full bg-neutral-100 text-neutral-600 capitalize">max</span>
  </h2>
  <p class="text-xs text-neutral-500 mb-4">
    Cloud models and capabilities such as web search contribute to session and weekly limits.
  </p>
  <div>
    <div class="flex justify-between mb-2">
      <span class="text-sm">Session usage</span>
      <span class="text-sm">39.1% used</span>
    </div>
    <div class="w-full border border-1 border-neutral-200 rounded-full h-2 overflow-hidden">
      <div class="h-full rounded-full bg-neutral-300" style="width: 39.1%"></div>
    </div>
  </div>
  <div>
    <div class="flex justify-between mb-2">
      <span class="text-sm">Weekly usage</span>
      <span class="text-sm">20% used</span>
    </div>
    <div class="w-full border border-1 border-neutral-200 rounded-full h-2 overflow-hidden">
      <div class="h-full rounded-full bg-neutral-300" style="width: 20%"></div>
    </div>
  </div>
</div>"""


# ---------------------------------------------------------------------------
# Unit tests (always run)
# ---------------------------------------------------------------------------


class TestUsageBarRegex:
    def test_parses_session_and_weekly(self) -> None:
        matches = _USAGE_BAR_RE.findall(_SAMPLE_HTML)
        assert matches == [("Session usage", "39.1"), ("Weekly usage", "20")]

    def test_parses_zero_percent(self) -> None:
        html = _SAMPLE_HTML.replace("39.1%", "0%").replace('width: 39.1%', 'width: 0%')
        matches = _USAGE_BAR_RE.findall(html)
        assert ("Session usage", "0") in matches

    def test_parses_one_hundred_percent(self) -> None:
        html = _SAMPLE_HTML.replace("39.1%", "100%").replace('width: 39.1%', 'width: 100%')
        matches = _USAGE_BAR_RE.findall(html)
        assert ("Session usage", "100") in matches

    def test_returns_empty_on_no_match(self) -> None:
        assert _USAGE_BAR_RE.findall("<div>no usage here</div>") == []


class TestLoadCookie:
    def test_returns_none_when_env_var_empty(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("OLLAMA_WEBUI_COOKIE", "")
        assert _load_cookie() is None

    def test_returns_cookie_from_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("OLLAMA_WEBUI_COOKIE", "my-test-cookie")
        assert _load_cookie() == "my-test-cookie"

    def test_strips_quotes_from_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("OLLAMA_WEBUI_COOKIE", '"quoted-cookie"')
        assert _load_cookie() == "quoted-cookie"


class TestFetchOllamaUsage:
    @pytest.mark.asyncio
    async def test_parses_sample_html(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Simulate an HTTP response with the sample HTML."""

        class FakeResponse:
            @property
            def text(self) -> str:
                return _SAMPLE_HTML

            def raise_for_status(self) -> None:
                pass

        class FakeClient:
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *args: object) -> None:
                pass

            async def get(self, url: str, headers: dict[str, str]) -> FakeResponse:
                return FakeResponse()

        monkeypatch.setattr(
            "src.benchmark.util.ollama_usage.httpx.AsyncClient", FakeClient
        )

        usage = await fetch_ollama_usage(cookie="fake-cookie")
        assert usage.session == pytest.approx(0.391)
        assert usage.weekly == pytest.approx(0.20)

    @pytest.mark.asyncio
    async def test_raises_when_no_cookie(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("OLLAMA_WEBUI_COOKIE", raising=False)
        # Also prevent fallback to .env
        import src.benchmark.util.ollama_usage as mod

        monkeypatch.setattr(mod, "_load_cookie", lambda: None)
        with pytest.raises(RuntimeError, match="OLLAMA_WEBUI_COOKIE not set"):
            await fetch_ollama_usage(cookie="")

    @pytest.mark.asyncio
    async def test_raises_on_unparseable_html(self, monkeypatch: pytest.MonkeyPatch) -> None:
        class FakeResponse:
            @property
            def text(self) -> str:
                return "<div>no usage data</div>"

            def raise_for_status(self) -> None:
                pass

        class FakeClient:
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *args: object) -> None:
                pass

            async def get(self, url: str, headers: dict[str, str]) -> FakeResponse:
                return FakeResponse()

        monkeypatch.setattr(
            "src.benchmark.util.ollama_usage.httpx.AsyncClient", FakeClient
        )

        with pytest.raises(ValueError, match="Could not parse usage values"):
            await fetch_ollama_usage(cookie="fake-cookie")


# ---------------------------------------------------------------------------
# Live integration tests (only run when OLLAMA_WEBUI_COOKIE is set)
# ---------------------------------------------------------------------------


def _cookie_is_set() -> bool:
    """Check whether the live cookie is available."""
    cookie = _load_cookie()
    return bool(cookie)


@pytest.mark.skipif(not _cookie_is_set(), reason="OLLAMA_WEBUI_COOKIE not set in .env")
class TestFetchOllamaUsageLive:
    @pytest.mark.asyncio
    async def test_fetches_real_usage(self) -> None:
        """Fetch real usage from ollama.com and verify values are in [0, 1]."""
        usage = await fetch_ollama_usage()
        assert isinstance(usage, OllamaUsage)
        assert 0.0 <= usage.session <= 1.0, f"session={usage.session}"
        assert 0.0 <= usage.weekly <= 1.0, f"weekly={usage.weekly}"

    @pytest.mark.asyncio
    async def test_fetches_usage_with_explicit_cookie(self) -> None:
        """Fetch with an explicitly loaded cookie."""
        cookie = _load_cookie()
        assert cookie, "Cookie should be set for this test"
        usage = await fetch_ollama_usage(cookie=cookie)
        assert 0.0 <= usage.session <= 1.0
        assert 0.0 <= usage.weekly <= 1.0
