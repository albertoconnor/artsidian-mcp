"""MCPServer stdio adapter exposing Artsidian's 13 /api/v1/ tools."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from artsidian_mcp.client import ArtsidianClient
from artsidian_mcp.config import ArtsidianConfig, load_config
from artsidian_mcp.core import ArtsidianError, StorageScope

_READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)
_CREATE_OR_MOVE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)
_IDEMPOTENT_WRITE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)

SERVER_INSTRUCTIONS = """Artsidian MCP client for self-hosted Markdown notes and HTML artifacts.

Key rules:
1. Read before write: Always read a note or artifact first to obtain its `sha256`,
   then pass `expected_sha256` to `update_note` or `update_artifact`. Avoid `force=True`
   unless intentionally overwriting a conflict.
2. Create vs update: Use `create_note` / `create_artifact` for new items, and
   `update_note` / `update_artifact` for existing items. There are no delete tools.
3. Authoring interactive HTML artifacts:
   - Write self-contained HTML5 (`<!DOCTYPE html>`) with inline `<style>` and `<script>`.
   - Make zero external network calls (`connect-src 'none'`; no CDN scripts or fetch calls).
   - Artifacts run in `<iframe sandbox="allow-scripts allow-forms">` without
     `allow-same-origin`, so `localStorage` and `sessionStorage` are unavailable.
   - Persist state via the injected async `window.artifactStorage` API:
     `await window.artifactStorage.get(key)`
     `await window.artifactStorage.set(key, value)`
     `await window.artifactStorage.delete(key)`
     `await window.artifactStorage.list()`
   - Use `storage_scope="user"` for personal state or `storage_scope="shared"` for
     collaborative state across Space members.
4. Token errors: On 401 token errors, surface both the error message and the
   `renew_url` link to the user."""


async def _call_client[T](coro_factory: Callable[[], Awaitable[T]]) -> T:
    try:
        return await coro_factory()
    except (ArtsidianError, ValueError) as exc:
        raise ToolError(str(exc)) from exc


def create_server(
    config: ArtsidianConfig | None = None,
    *,
    client: ArtsidianClient | None = None,
) -> MCPServer:
    """Create and configure the MCPServer instance for Artsidian."""
    if client is None and config is None:
        config = load_config()

    owns_client = client is None
    if client is not None:
        active_client = client
    else:
        assert config is not None
        active_client = ArtsidianClient(config)

    @asynccontextmanager
    async def lifespan(_server: MCPServer) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            if owns_client:
                await active_client.aclose()

    mcp = MCPServer(
        name="artsidian",
        instructions=SERVER_INSTRUCTIONS,
        log_level="WARNING",
        lifespan=lifespan,
    )

    @mcp.tool(annotations=_READ_ONLY)
    async def list_spaces() -> list[dict[str, Any]]:
        """List all Artsidian Spaces accessible to the configured token."""
        return await _call_client(active_client.list_spaces)

    @mcp.tool(annotations=_READ_ONLY)
    async def get_space_tree(space_slug: str) -> dict[str, Any]:
        """Get the full directory and file tree for an Artsidian Space."""
        return await _call_client(lambda: active_client.get_space_tree(space_slug))

    @mcp.tool(annotations=_CREATE_OR_MOVE)
    async def create_folder(
        space_slug: str,
        name: str,
        parent_rel_path: str = "",
    ) -> dict[str, Any]:
        """Create a new folder in a Space (optionally nested under parent_rel_path)."""
        return await _call_client(
            lambda: active_client.create_folder(
                space_slug=space_slug,
                name=name,
                parent_rel_path=parent_rel_path,
            )
        )

    @mcp.tool(annotations=_CREATE_OR_MOVE)
    async def rename_item(
        space_slug: str,
        old_rel_path: str,
        new_rel_path: str,
    ) -> dict[str, Any]:
        """Rename or move a note, artifact, or folder within a Space."""
        return await _call_client(
            lambda: active_client.rename_item(
                space_slug=space_slug,
                old_rel_path=old_rel_path,
                new_rel_path=new_rel_path,
            )
        )

    @mcp.tool(annotations=_READ_ONLY)
    async def read_note(space_slug: str, rel_path: str) -> dict[str, Any]:
        """Read a Markdown note's content, frontmatter, and sha256 hash."""
        return await _call_client(lambda: active_client.read_note(space_slug, rel_path))

    @mcp.tool(annotations=_CREATE_OR_MOVE)
    async def create_note(
        space_slug: str,
        name: str,
        content: str = "",
        parent_rel_path: str = "",
    ) -> dict[str, Any]:
        """Create a new Markdown note (fails with 409 if it already exists)."""
        return await _call_client(
            lambda: active_client.create_note(
                space_slug=space_slug,
                name=name,
                content=content,
                parent_rel_path=parent_rel_path,
            )
        )

    @mcp.tool(annotations=_IDEMPOTENT_WRITE)
    async def update_note(
        space_slug: str,
        rel_path: str,
        content: str,
        expected_sha256: str = "",
        force: bool = False,
    ) -> dict[str, Any]:
        """Update an existing Markdown note. Pass expected_sha256 from read_note."""
        return await _call_client(
            lambda: active_client.update_note(
                space_slug=space_slug,
                rel_path=rel_path,
                content=content,
                expected_sha256=expected_sha256,
                force=force,
            )
        )

    @mcp.tool(annotations=_READ_ONLY)
    async def read_artifact(space_slug: str, rel_path: str) -> dict[str, Any]:
        """Read an HTML artifact's title, storage_scope, html, sessions, and sha256."""
        return await _call_client(lambda: active_client.read_artifact(space_slug, rel_path))

    @mcp.tool(annotations=_CREATE_OR_MOVE)
    async def create_artifact(
        space_slug: str,
        name: str,
        html: str,
        title: str = "",
        storage_scope: StorageScope = "user",
        parent_rel_path: str = "",
    ) -> dict[str, Any]:
        """Create a self-contained HTML5 artifact using window.artifactStorage for state.

        Write complete HTML5 (`<!DOCTYPE html>`) with inline `<style>` and `<script>` and
        zero external network calls (`connect-src 'none'`). Because artifacts run in a
        sandboxed iframe without `allow-same-origin`, `localStorage` is unavailable; use
        `await window.artifactStorage.get/set/delete/list` instead. Set `storage_scope`
        to `"user"` for personal state or `"shared"` for collaborative Space state.
        """
        return await _call_client(
            lambda: active_client.create_artifact(
                space_slug=space_slug,
                name=name,
                html=html,
                title=title,
                storage_scope=storage_scope,
                parent_rel_path=parent_rel_path,
            )
        )

    @mcp.tool(annotations=_IDEMPOTENT_WRITE)
    async def update_artifact(
        space_slug: str,
        rel_path: str,
        html: str,
        expected_sha256: str = "",
        title: str | None = None,
        storage_scope: StorageScope | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Update an existing HTML5 artifact. Pass expected_sha256 from read_artifact.

        Keep HTML5 self-contained with inline `<style>`/`<script>`, no external requests,
        and `window.artifactStorage` for persistence instead of `localStorage`.
        """
        return await _call_client(
            lambda: active_client.update_artifact(
                space_slug=space_slug,
                rel_path=rel_path,
                html=html,
                expected_sha256=expected_sha256,
                title=title,
                storage_scope=storage_scope,
                force=force,
            )
        )

    @mcp.tool(annotations=_READ_ONLY)
    async def get_artifact_storage(
        space_slug: str,
        rel_path: str,
        session: str = "default",
    ) -> dict[str, Any]:
        """Read persisted JSON state for an artifact storage session."""
        return await _call_client(
            lambda: active_client.get_artifact_storage(
                space_slug=space_slug,
                rel_path=rel_path,
                session=session,
            )
        )

    @mcp.tool(annotations=_IDEMPOTENT_WRITE)
    async def set_artifact_storage(
        space_slug: str,
        rel_path: str,
        key: str,
        value: Any,
        session: str = "default",
    ) -> dict[str, Any]:
        """Write a JSON key-value entry into an artifact's storage session."""
        return await _call_client(
            lambda: active_client.set_artifact_storage(
                space_slug=space_slug,
                rel_path=rel_path,
                key=key,
                value=value,
                session=session,
            )
        )

    @mcp.tool(annotations=_CREATE_OR_MOVE)
    async def create_artifact_session(
        space_slug: str,
        rel_path: str,
        session: str,
    ) -> dict[str, Any]:
        """Create a named storage session for an artifact."""
        return await _call_client(
            lambda: active_client.create_artifact_session(
                space_slug=space_slug,
                rel_path=rel_path,
                session=session,
            )
        )

    @mcp.prompt()
    def artifact_authoring_guide() -> str:
        """Return guidelines for authoring self-contained Artsidian HTML5 artifacts."""
        return (
            "Artsidian HTML5 Artifact Authoring Guide:\n"
            "1. Start with `<!DOCTYPE html>` and keep CSS/JS inline (`<style>`, `<script>`).\n"
            "2. Make zero external requests (`connect-src 'none'`; no CDNs or APIs).\n"
            '3. Artifacts run inside `<iframe sandbox="allow-scripts allow-forms">` without '
            "`allow-same-origin`, so `localStorage` and `sessionStorage` are unavailable.\n"
            "4. Use the injected async `window.artifactStorage` API for persistence:\n"
            "   - `await window.artifactStorage.get(key)`\n"
            "   - `await window.artifactStorage.set(key, value)`\n"
            "   - `await window.artifactStorage.delete(key)`\n"
            "   - `await window.artifactStorage.list()`\n"
            "5. Choose `storage_scope='user'` for per-user state or `storage_scope='shared'` "
            "for state shared across Space members.\n"
            "6. Always call `read_artifact` before `update_artifact` and pass `expected_sha256`."
        )

    return mcp
