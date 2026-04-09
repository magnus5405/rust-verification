

from typing import Any, Awaitable, Callable

from src.models.tools import ToolRuntime


class ToolDef():
    def __init__(self,
            name: str,
            description: str,
            runtime: ToolRuntime,
            callable: Callable[..., Awaitable[dict[str, Any]]]):
        self.name = name
        self.description = description
        self.runtime = runtime
        self.callable = callable