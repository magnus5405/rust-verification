"""Config compatibility helpers and legacy config assets for model backends."""

from src.models.config.config import (
    AgentConfigProviderRegistry,
    CONFIG_PATH,
    DEFAULT_CONFIG_PATH,
    LEGACY_CONFIG_PATH,
    _fetch_github_user,
    _get_github_token,
    load_config,
    save_config,
)
from src.models.config.log import log_to_file

__all__ = [
    "AgentConfigProviderRegistry",
    "CONFIG_PATH",
    "DEFAULT_CONFIG_PATH",
    "LEGACY_CONFIG_PATH",
    "_fetch_github_user",
    "_get_github_token",
    "load_config",
    "log_to_file",
    "save_config",
]
