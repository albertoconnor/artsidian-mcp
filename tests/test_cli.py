"""Tests for artsidian_mcp.cli."""

from __future__ import annotations

import pytest

from artsidian_mcp import __version__
from artsidian_mcp.cli import main


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert f"artsidian-mcp {__version__}" in captured.out
    assert captured.err == ""


def test_cli_missing_env_writes_only_to_stderr_and_never_leaks_token(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret = "art_cli_secret_value"
    monkeypatch.delenv("ARTSIDIAN_URL", raising=False)
    monkeypatch.setenv("ARTSIDIAN_TOKEN", secret)

    exit_code = main([])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "ARTSIDIAN_URL" in captured.err
    assert secret not in captured.err
