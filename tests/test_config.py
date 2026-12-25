"""Tests for artsidian_mcp.config."""

from __future__ import annotations

import pytest

from artsidian_mcp.config import ArtsidianConfig, ArtsidianConfigError, load_config


def test_load_config_valid_and_strips_trailing_slash() -> None:
    config = load_config(
        {
            "ARTSIDIAN_URL": "https://artsidian.tail123.ts.net///",
            "ARTSIDIAN_TOKEN": "  art_test_secret_123  ",
        }
    )
    assert config.base_url == "https://artsidian.tail123.ts.net"
    assert config.api_base_url == "https://artsidian.tail123.ts.net/api/v1"
    assert config.token == "art_test_secret_123"
    assert config.timeout == 30.0


def test_load_config_custom_timeout_and_subpath() -> None:
    config = load_config(
        {
            "ARTSIDIAN_URL": "http://localhost:8088/artsidian/",
            "ARTSIDIAN_TOKEN": "art_local_123",
            "ARTSIDIAN_TIMEOUT": "12.5",
        }
    )
    assert config.base_url == "http://localhost:8088/artsidian"
    assert config.api_base_url == "http://localhost:8088/artsidian/api/v1"
    assert config.timeout == 12.5


def test_config_redacts_token_in_repr_and_str() -> None:
    secret = "art_super_secret_token_999"
    config = ArtsidianConfig(base_url="http://localhost:8088", token=secret)
    assert secret not in repr(config)
    assert secret not in str(config)
    assert "token='***'" in repr(config)


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"ARTSIDIAN_URL": "   ", "ARTSIDIAN_TOKEN": "art_123"},
        {"ARTSIDIAN_URL": "ftp://example.com", "ARTSIDIAN_TOKEN": "art_123"},
        {"ARTSIDIAN_URL": "https://", "ARTSIDIAN_TOKEN": "art_123"},
    ],
)
def test_load_config_invalid_url(env: dict[str, str]) -> None:
    with pytest.raises(ArtsidianConfigError, match="ARTSIDIAN_URL"):
        load_config(env)


@pytest.mark.parametrize(
    "env",
    [
        {"ARTSIDIAN_URL": "http://localhost:8088"},
        {"ARTSIDIAN_URL": "http://localhost:8088", "ARTSIDIAN_TOKEN": "   "},
    ],
)
def test_load_config_missing_token(env: dict[str, str]) -> None:
    with pytest.raises(ArtsidianConfigError, match="/settings/tokens/"):
        load_config(env)


@pytest.mark.parametrize("bad_timeout", ["abc", "0", "-5", "nan", "inf"])
def test_load_config_invalid_timeout(bad_timeout: str) -> None:
    with pytest.raises(ArtsidianConfigError, match="ARTSIDIAN_TIMEOUT"):
        load_config(
            {
                "ARTSIDIAN_URL": "http://localhost:8088",
                "ARTSIDIAN_TOKEN": "art_123",
                "ARTSIDIAN_TIMEOUT": bad_timeout,
            }
        )


def test_load_config_strips_accidental_api_v1_suffix() -> None:
    config = load_config(
        {
            "ARTSIDIAN_URL": "https://artsidian.tail123.ts.net/api/v1/",
            "ARTSIDIAN_TOKEN": "art_123",
        }
    )
    assert config.base_url == "https://artsidian.tail123.ts.net"
    assert config.api_base_url == "https://artsidian.tail123.ts.net/api/v1"


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://artsidian.example.ts.net/?foo=bar",
        "https://artsidian.example.ts.net/#section",
    ],
)
def test_load_config_rejects_query_and_fragment(bad_url: str) -> None:
    with pytest.raises(ArtsidianConfigError, match="query string or fragment"):
        load_config({"ARTSIDIAN_URL": bad_url, "ARTSIDIAN_TOKEN": "art_123"})


def test_load_config_rejects_embedded_credentials_without_echoing() -> None:
    with pytest.raises(ArtsidianConfigError, match="credentials") as exc_info:
        load_config(
            {
                "ARTSIDIAN_URL": "https://alice:supersecretpass@artsidian.example.ts.net",
                "ARTSIDIAN_TOKEN": "art_123",
            }
        )
    assert "supersecretpass" not in str(exc_info.value)


def test_direct_config_instantiation_validates_and_normalizes() -> None:
    config = ArtsidianConfig(base_url="https://host.ts.net/", token="  art_direct  ")
    assert config.base_url == "https://host.ts.net"
    assert config.token == "art_direct"

    with pytest.raises(ArtsidianConfigError, match="ARTSIDIAN_TOKEN"):
        ArtsidianConfig(base_url="https://host.ts.net", token="   ")
