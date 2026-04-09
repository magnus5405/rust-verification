
from __future__ import annotations


from pydantic import BaseModel, Field

from src.models.tooldefs.helpers import safe_resolve
from src.models.tools import ToolRuntime




class ListFilesParams(BaseModel):
    """Parameters for listing files in the workspace."""

    path: str = Field(
        default=".",
        description="Relative directory path within the workspace to list",
    )


async def list_files(runtime: ToolRuntime, params: ListFilesParams) -> dict:
    target = safe_resolve(runtime.ws, params.path)
    if not target.is_dir():
        return {"error": f"Not a directory: {params.path}"}
    entries = []
    for child in sorted(target.iterdir()):
        name = child.name + ("/" if child.is_dir() else "")
        entries.append(name)
    return {"path": params.path, "entries": entries}

