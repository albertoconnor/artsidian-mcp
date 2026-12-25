"""CLI entrypoint for running artsidian-mcp over stdio."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from artsidian_mcp import __version__
from artsidian_mcp.config import ArtsidianConfigError, load_config
from artsidian_mcp.server import create_server


def _configure_logging() -> None:
    """Route library logs to stderr at WARNING+ so stdout stays strictly JSON-RPC."""
    handler = logging.StreamHandler(sys.stderr)
    for logger_name in ("httpx", "httpcore"):
        logger = logging.getLogger(logger_name)
        logger.setLevel(logging.WARNING)
        logger.handlers = [handler]
        logger.propagate = False


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Artsidian stdio MCP server."""
    parser = argparse.ArgumentParser(
        prog="artsidian-mcp",
        description="Thin local stdio MCP client for Artsidian's /api/v1/ REST API.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.parse_args(argv)

    _configure_logging()

    try:
        config = load_config()
    except ArtsidianConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    server = create_server(config)
    server.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
