
from __future__ import annotations

import time

from pydantic import BaseModel, Field

from src.models.tooldefs.helpers import safe_resolve
from src.models.tools import ToolRuntime


class ReadFileParams(BaseModel):
    """Parameters for reading a file inside the workspace."""

    path: str = Field(description="Relative path within the workspace (e.g. src/lib.rs)")

async def read_file(runtime: ToolRuntime, params: ReadFileParams) -> dict:
    read_t0 = time.monotonic()
    target = safe_resolve(runtime.ws, params.path)
    if not target.exists():
        if runtime.metrics is not None:
            runtime.metrics.add_read_time(time.monotonic() - read_t0)
        return {"error": f"File not found: {params.path}"}
    content = target.read_text(encoding="utf-8", errors="replace")
    if runtime.metrics is not None:
        runtime.metrics.add_read_time(time.monotonic() - read_t0)
    return {"content": content, "path": params.path}