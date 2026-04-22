"""Report generation log widget."""

from src.tui.common.log_view import LogView


class GenerationLog(LogView):
    def __init__(self) -> None:
        super().__init__(id="log-panel", highlight=True, markup=True)
