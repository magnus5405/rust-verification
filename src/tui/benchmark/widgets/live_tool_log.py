"""Live subprocess/tool log widget."""

from src.tui.common.log_view import LogView


class LiveToolLog(LogView):
    def __init__(self) -> None:
        super().__init__(id="tool-log", highlight=True, markup=True)
