"""Environment configuration loading and validation for artsidian-mcp."""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlparse


class ArtsidianConfigError(ValueError):
    """Raised when required environment configuration is missing or invalid."""


def _validate_base_url(raw_url: str) -> str:
    cleaned = raw_url.strip()
    if not cleaned:
        raise ArtsidianConfigError(
            "ARTSIDIAN_URL is required. Set it to your Artsidian base URL "
            "(for example, https://artsidian.<tailnet>.ts.net or http://localhost:8088)."
        )

    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ArtsidianConfigError(
            "ARTSIDIAN_URL must be a valid http:// or https:// URL with a hostname."
        )
    if parsed.username is not None or parsed.password is not None:
        raise ArtsidianConfigError(
            "ARTSIDIAN_URL must not contain embedded username or password credentials."
        )
    if parsed.query or parsed.fragment:
        raise ArtsidianConfigError("ARTSIDIAN_URL must not include a query string or fragment.")

    normalized = cleaned.rstrip("/")
    if normalized.endswith("/api/v1"):
        normalized = normalized.removesuffix("/api/v1").rstrip("/")
    return normalized


def _validate_token(raw_token: str) -> str:
    token = raw_token.strip()
    if not token:
        raise ArtsidianConfigError(
            "ARTSIDIAN_TOKEN is required. Create a scoped Bearer token (art_...) "
            "in Artsidian at /settings/tokens/."
        )
    return token


def _validate_timeout(timeout: float) -> float:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ArtsidianConfigError("ARTSIDIAN_TIMEOUT must be a finite number greater than 0.")
    return timeout


@dataclass(frozen=True, slots=True)
class ArtsidianConfig:
    """Validated runtime configuration for the Artsidian API client."""

    base_url: str
    token: str
    timeout: float = 30.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "base_url", _validate_base_url(self.base_url))
        object.__setattr__(self, "token", _validate_token(self.token))
        object.__setattr__(self, "timeout", _validate_timeout(self.timeout))

    @property
    def api_base_url(self) -> str:
        """Return the base URL for Artsidian's /api/v1 endpoints."""
        return f"{self.base_url}/api/v1"

    def __repr__(self) -> str:
        return f"ArtsidianConfig(base_url={self.base_url!r}, token='***', timeout={self.timeout!r})"

    def __str__(self) -> str:
        return self.__repr__()


def load_config(environ: Mapping[str, str] | None = None) -> ArtsidianConfig:
    """Load and validate configuration from environment variables."""
    env = os.environ if environ is None else environ

    raw_url = env.get("ARTSIDIAN_URL", "")
    raw_token = env.get("ARTSIDIAN_TOKEN", "")
    raw_timeout = env.get("ARTSIDIAN_TIMEOUT", "").strip()

    if not raw_timeout:
        timeout = 30.0
    else:
        try:
            timeout = float(raw_timeout)
        except ValueError as exc:
            raise ArtsidianConfigError(
                "ARTSIDIAN_TIMEOUT must be a positive number of seconds."
            ) from exc

    return ArtsidianConfig(base_url=raw_url, token=raw_token, timeout=timeout)
