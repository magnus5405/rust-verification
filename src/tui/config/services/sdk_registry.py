"""SDK registry for the configuration TUI."""

from __future__ import annotations

from src.models.adapters import ClientLoader
from src.models.model_interface import (
    ConfigModelInterface,
    ConfigProviderRegistryInterface,
    SdkSelectionOption,
)
from src.tui.config.services.auth import (
    SdkConfigModelProvider,
    UnavailableConfigModelProvider,
)


class AgentConfigProviderRegistry(ConfigProviderRegistryInterface):
    """Registry exposing available SDK-backed config providers."""

    _SDK_OPTIONS = [
        SdkSelectionOption(id="copilot", name="GitHub Copilot SDK"),
        SdkSelectionOption(id="opencode", name="OpenCode SDK"),
        SdkSelectionOption(id="claude", name="Anthropic Claude SDK"),
    ]

    def __init__(self) -> None:
        self._client_loader = ClientLoader(logger=lambda _msg: None)

    def list_sdks(self) -> list[SdkSelectionOption]:
        return list(self._SDK_OPTIONS)

    def create_provider(self, sdk_id: str) -> ConfigModelInterface:
        client = self._client_loader.get_clients().get(sdk_id)
        if client is not None:
            return SdkConfigModelProvider(sdk_id, client)
        if sdk_id == "opencode":
            return UnavailableConfigModelProvider(
                "OpenCode settings are reserved in the schema, but this config flow is not wired yet."
            )
        if sdk_id == "claude":
            return UnavailableConfigModelProvider(
                "Claude settings are reserved in the schema, but this config flow is not wired yet."
            )
        return UnavailableConfigModelProvider(f"Unsupported SDK: {sdk_id}")
