

from typing import Any, Awaitable, Callable

from pydantic import BaseModel

from src.models.tools import ToolRuntime


class ToolDef():
    def __init__(self,
            name: str,
            description: str,
            runtime: ToolRuntime,
            callable: Callable[..., Awaitable[dict[str, Any]]],
            paramtypes: type[BaseModel]) -> None:
        self.name = name
        self.description = description
        self.runtime = runtime
        self.callable = callable
        #Pydantic BaseModel type for the tool's parameters
        self.paramtypes = paramtypes