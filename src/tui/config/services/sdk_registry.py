"""SDK registry for the configuration TUI."""
# mypy: ignore-errors

from __future__ import annotations

from src.models.adapters import ClientLoader
from src.models.model_interface import (
    ConfigModelInterface,
    ConfigProviderRegistryInterface,
    SdkSelectionOption,
)
from src.models.provider_profiles import provider_display_name
from src.tui.config.services.auth import (
    SdkConfigModelProvider,
    UnavailableConfigModelProvider,
)
from src.tui.models import ResolvedProviderConfig
from src.tui.settings import resolve_runtime_settings


class AgentConfigProviderRegistry(ConfigProviderRegistryInterface):
    """Registry exposing Copilot SDK-backed provider profiles."""

    def __init__(self) -> None:
        self._client_loader = ClientLoader(logger=lambda _msg: None)

    def list_sdks(self) -> list[SdkSelectionOption]:
        resolved = resolve_runtime_settings()
        return [
            SdkSelectionOption(
                id=provider_id,
                name=provider_display_name(provider_id, provider.type),
            )
            for provider_id, provider in sorted(resolved.providers.items())
        ]

    def create_provider(self, sdk_id: str) -> ConfigModelInterface:
        resolved = resolve_runtime_settings()
        provider = resolved.providers.get(sdk_id)
        if provider is None:
            provider = ResolvedProviderConfig(provider_id=sdk_id, type=sdk_id)
        return self.create_provider_from_config(sdk_id, provider)

    def create_provider_from_config(
        self,
        provider_id: str,
        provider: ResolvedProviderConfig,
    ) -> ConfigModelInterface:
        client = self._client_loader.get_clients().get("copilot")
        if client is None:
            return UnavailableConfigModelProvider("GitHub Copilot SDK client is not available.")
        return SdkConfigModelProvider(
            "copilot",
            client,
            provider_id=provider_id,
            provider=provider,
        )
