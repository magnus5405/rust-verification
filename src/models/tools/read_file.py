
from __future__ import annotations

import time

from pydantic import BaseModel, Field


from src.models.tools.helpers import *

class ReadFileParams(BaseModel):
    """Parameters for reading a file inside the workspace."""

    path: str = Field(description="Relative path within the workspace (e.g. src/lib.rs)")

async def read_file(params: ReadFileParams) -> dict:
    read_t0 = time.monotonic()
    target = safe_resolve(ws, path)
    if not target.exists():
        if metrics is not None:
            metrics.add_read_time(time.monotonic() - read_t0)
        return {"error": f"File not found: {path}"}
    content = target.read_text(encoding="utf-8", errors="replace")
    if metrics is not None:
        metrics.add_read_time(time.monotonic() - read_t0)
    return {"content": content, "path": params.path}