"""Verification-method selector widget."""

from textual.widgets import Select


class VerificationMethodSelect(Select[str]):
    def __init__(self) -> None:
        super().__init__(
            [],
            prompt="Method",
            id="verification-method-select",
            disabled=True,
            tooltip="Verification mode",
        )
