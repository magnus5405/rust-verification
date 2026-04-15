"""SDK registry for the configuration TUI."""

from __future__ import annotations

from src.models.model_interface import (
    ConfigModelInterface,
    ConfigProviderRegistryInterface,
    SdkSelectionOption,
)
from src.tui.config.services.auth import (
    CopilotConfigModelProvider,
    UnavailableConfigModelProvider,
)


class AgentConfigProviderRegistry(ConfigProviderRegistryInterface):
    """Registry exposing available SDK-backed config providers."""

    _SDK_OPTIONS = [
        SdkSelectionOption(id="copilot", name="GitHub Copilot SDK"),
        SdkSelectionOption(id="opencode", name="OpenCode SDK"),
    ]

    def list_sdks(self) -> list[SdkSelectionOption]:
        return list(self._SDK_OPTIONS)

    def create_provider(self, sdk_id: str) -> ConfigModelInterface:
        if sdk_id == "copilot":
            return CopilotConfigModelProvider()
        if sdk_id == "opencode":
            return UnavailableConfigModelProvider(
                "OpenCode settings are reserved in the schema, but this config flow is not wired yet."
            )
        return UnavailableConfigModelProvider(f"Unsupported SDK: {sdk_id}")

