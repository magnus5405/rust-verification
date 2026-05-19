"""Fetch and parse Ollama cloud usage limits from the settings page."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx

# Regex to extract usage percentages from the settings page HTML.
# The page renders progress bars like:
#   <span class="text-sm ">Session usage</span>
#   ...
#   <div class="h-full rounded-full bg-neutral-300" style="width: 39.1%"></div>
# preceded by a label like "Session usage" or "Weekly usage".
_USAGE_BAR_RE = re.compile(
    r'<span\s+class="text-sm\s*">(Session usage|Weekly usage)</span>'
    r'.*?'
    r'style="width:\s*([\d.]+)%"',
    re.DOTALL,
)


@dataclass
class OllamaUsage:
    """Ollama cloud usage as fractions between 0 and 1."""

    session: float
    weekly: float


def _load_cookie() -> Optional[str]:
    """Load the Ollama web UI cookie from the environment or ``.env``.

    Checks ``OLLAMA_WEBUI_COOKIE`` in ``os.environ`` first, then falls back
    to the project-root ``.env`` file.  Returns ``None`` if not set.
    """
    if "OLLAMA_WEBUI_COOKIE" in os.environ:
        cookie = os.environ["OLLAMA_WEBUI_COOKIE"].strip().strip('"').strip("'")
        return cookie or None

    env_path = Path(__file__).resolve().parents[3] / ".env"
    if not env_path.is_file():
        return None
    with open(env_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line.startswith("OLLAMA_WEBUI_COOKIE="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


async def fetch_ollama_usage(
    *,
    cookie: Optional[str] = None,
    timeout: float = 30.0,
) -> OllamaUsage:
    """Fetch the Ollama settings page and parse session/weekly usage.

    Args:
        cookie: The ``__Secure-session`` cookie value.  If ``None``, loaded
            from ``OLLAMA_WEBUI_COOKIE`` in the project-root ``.env`` file.
        timeout: HTTP request timeout in seconds.

    Returns:
        An :class:`OllamaUsage` with ``session`` and ``weekly`` as floats
        in ``[0, 1]``.

    Raises:
        RuntimeError: If the cookie is not available.
        httpx.HTTPError: On network or HTTP errors.
        ValueError: If the usage values cannot be parsed from the HTML.
    """
    cookie = cookie or _load_cookie()
    if not cookie:
        raise RuntimeError(
            "OLLAMA_WEBUI_COOKIE not set in .env and no cookie argument provided"
        )

    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.get(
            "https://ollama.com/settings",
            headers={"Cookie": f"__Secure-session={cookie}"},
        )
        response.raise_for_status()

    html = response.text
    matches = _USAGE_BAR_RE.findall(html)

    usage: dict[str, float] = {}
    for label, pct_str in matches:
        usage[label.lower().replace(" ", "_")] = float(pct_str) / 100.0

    if "session_usage" not in usage or "weekly_usage" not in usage:
        raise ValueError(
            f"Could not parse usage values from settings page. "
            f"Found: {list(usage.keys())}"
        )

    return OllamaUsage(
        session=usage["session_usage"],
        weekly=usage["weekly_usage"],
    )
