"""Thin local stdio MCP client for Artsidian's /api/v1/ REST API."""

from importlib.metadata import PackageNotFoundError, version

from artsidian_mcp.client import ArtsidianClient
from artsidian_mcp.config import ArtsidianConfig, ArtsidianConfigError, load_config
from artsidian_mcp.core import (
    ArtsidianAPIError,
    ArtsidianConnectionError,
    ArtsidianError,
    StorageScope,
)
from artsidian_mcp.server import create_server

try:
    __version__ = version("artsidian-mcp")
except PackageNotFoundError:
    __version__ = "0.0.0+unknown"

__all__ = [
    "ArtsidianAPIError",
    "ArtsidianClient",
    "ArtsidianConfig",
    "ArtsidianConfigError",
    "ArtsidianConnectionError",
    "ArtsidianError",
    "StorageScope",
    "__version__",
    "create_server",
    "load_config",
]
