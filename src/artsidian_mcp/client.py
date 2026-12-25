"""Async HTTP client adapter for Artsidian's /api/v1/ REST API."""

from __future__ import annotations

from types import TracebackType
from typing import Any

import httpx

from artsidian_mcp.config import ArtsidianConfig
from artsidian_mcp.core import (
    ArtsidianAPIError,
    ArtsidianConnectionError,
    StorageScope,
    build_artifact_path,
    build_artifact_sessions_path,
    build_artifact_storage_path,
    build_artifacts_collection_path,
    build_folders_path,
    build_note_path,
    build_notes_collection_path,
    build_rename_path,
    build_spaces_path,
    build_tree_path,
    build_update_artifact_payload,
    build_update_note_payload,
    normalize_rel_path,
    parse_api_error,
    redact_secret,
    validate_item_name,
    validate_non_empty,
    validate_storage_scope,
)


class ArtsidianClient:
    """Thin async client wrapping Artsidian's /api/v1/ HTTP endpoints."""

    def __init__(
        self,
        config: ArtsidianConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config
        if http_client is not None:
            self._client = http_client
            self._owns_client = False
        else:
            self._client = httpx.AsyncClient(
                base_url=f"{config.api_base_url}/",
                headers={
                    "Authorization": f"Bearer {config.token}",
                    "Accept": "application/json",
                },
                timeout=config.timeout,
                transport=transport,
            )
            self._owns_client = True

    async def __aenter__(self) -> ArtsidianClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the underlying httpx.AsyncClient if owned by this instance."""
        if self._owns_client:
            await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> Any:
        try:
            response = await self._client.request(method, path, json=json, params=params)
        except httpx.TimeoutException as exc:
            detail = redact_secret(str(exc), self._config.token)
            raise ArtsidianConnectionError(
                f"Request to Artsidian timed out after {self._config.timeout}s: {detail}"
            ) from exc
        except httpx.HTTPError as exc:
            detail = redact_secret(str(exc), self._config.token)
            raise ArtsidianConnectionError(
                f"Failed to connect to Artsidian at {self._config.base_url}: {detail}"
            ) from exc

        if response.is_success:
            try:
                return response.json()
            except ValueError as exc:
                content_type = response.headers.get("content-type", "unknown")
                snippet = redact_secret(response.text.strip()[:200], self._config.token)
                raise ArtsidianAPIError(
                    status_code=response.status_code,
                    error_code="invalid_json",
                    message=(
                        f"Expected JSON response (content-type: {content_type}): "
                        f"{snippet or '<empty body>'}"
                    ),
                    secret=self._config.token,
                ) from exc

        body: Any = None
        try:
            body = response.json()
        except ValueError:
            body = None

        raise parse_api_error(
            response.status_code,
            body,
            raw_text=response.text,
            secret=self._config.token,
            redirect_location=response.headers.get("location"),
        )

    async def _request_dict(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        data = await self._request(method, path, json=json, params=params)
        if not isinstance(data, dict):
            raise ArtsidianAPIError(
                status_code=200,
                error_code="invalid_response",
                message=f"Expected JSON object from Artsidian API, got {type(data).__name__}.",
                secret=self._config.token,
            )
        return dict(data)

    async def _request_list(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        data = await self._request(method, path, json=json, params=params)
        if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
            raise ArtsidianAPIError(
                status_code=200,
                error_code="invalid_response",
                message="Expected JSON array of objects from Artsidian API.",
                secret=self._config.token,
            )
        return [dict(item) for item in data]

    async def list_spaces(self) -> list[dict[str, Any]]:
        """List all Spaces accessible to the current token."""
        return await self._request_list("GET", build_spaces_path())

    async def get_space_tree(self, space_slug: str) -> dict[str, Any]:
        """Return the directory and file tree for a Space."""
        return await self._request_dict("GET", build_tree_path(space_slug))

    async def create_folder(
        self,
        space_slug: str,
        name: str,
        parent_rel_path: str = "",
    ) -> dict[str, Any]:
        """Create a new folder inside a Space."""
        payload = {
            "parent_rel_path": normalize_rel_path(parent_rel_path, allow_empty=True),
            "name": validate_item_name(name),
        }
        return await self._request_dict("POST", build_folders_path(space_slug), json=payload)

    async def rename_item(
        self,
        space_slug: str,
        old_rel_path: str,
        new_rel_path: str,
    ) -> dict[str, Any]:
        """Rename or move a file or folder within a Space."""
        payload = {
            "old_rel_path": normalize_rel_path(old_rel_path, allow_empty=False),
            "new_rel_path": normalize_rel_path(new_rel_path, allow_empty=False),
        }
        return await self._request_dict("POST", build_rename_path(space_slug), json=payload)

    async def read_note(self, space_slug: str, rel_path: str) -> dict[str, Any]:
        """Read a Markdown note's content, frontmatter, and sha256."""
        return await self._request_dict("GET", build_note_path(space_slug, rel_path))

    async def create_note(
        self,
        space_slug: str,
        name: str,
        content: str = "",
        parent_rel_path: str = "",
    ) -> dict[str, Any]:
        """Create a new Markdown note."""
        payload = {
            "parent_rel_path": normalize_rel_path(parent_rel_path, allow_empty=True),
            "name": validate_item_name(name),
            "content": content,
        }
        return await self._request_dict(
            "POST",
            build_notes_collection_path(space_slug),
            json=payload,
        )

    async def update_note(
        self,
        space_slug: str,
        rel_path: str,
        content: str,
        expected_sha256: str = "",
        force: bool = False,
    ) -> dict[str, Any]:
        """Update an existing Markdown note with optimistic sha256 locking."""
        payload = build_update_note_payload(
            content=content,
            expected_sha256=expected_sha256,
            force=force,
        )
        return await self._request_dict(
            "PUT",
            build_note_path(space_slug, rel_path),
            json=payload,
        )

    async def read_artifact(self, space_slug: str, rel_path: str) -> dict[str, Any]:
        """Read an interactive HTML artifact's metadata, HTML, sessions, and sha256."""
        return await self._request_dict("GET", build_artifact_path(space_slug, rel_path))

    async def create_artifact(
        self,
        space_slug: str,
        name: str,
        html: str,
        title: str = "",
        storage_scope: StorageScope = "user",
        parent_rel_path: str = "",
    ) -> dict[str, Any]:
        """Create a new interactive HTML artifact."""
        payload = {
            "parent_rel_path": normalize_rel_path(parent_rel_path, allow_empty=True),
            "name": validate_item_name(name),
            "html": html,
            "title": title,
            "storage_scope": validate_storage_scope(storage_scope),
        }
        return await self._request_dict(
            "POST",
            build_artifacts_collection_path(space_slug),
            json=payload,
        )

    async def update_artifact(
        self,
        space_slug: str,
        rel_path: str,
        html: str,
        expected_sha256: str = "",
        title: str | None = None,
        storage_scope: StorageScope | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Update an existing interactive HTML artifact with optimistic sha256 locking."""
        payload = build_update_artifact_payload(
            html=html,
            expected_sha256=expected_sha256,
            title=title,
            storage_scope=storage_scope,
            force=force,
        )
        return await self._request_dict(
            "PUT",
            build_artifact_path(space_slug, rel_path),
            json=payload,
        )

    async def get_artifact_storage(
        self,
        space_slug: str,
        rel_path: str,
        session: str = "default",
    ) -> dict[str, Any]:
        """Read persisted JSON key-value state for an artifact session."""
        session_name = validate_non_empty(session, "session")
        return await self._request_dict(
            "GET",
            build_artifact_storage_path(space_slug, rel_path),
            params={"session": session_name},
        )

    async def set_artifact_storage(
        self,
        space_slug: str,
        rel_path: str,
        key: str,
        value: Any,
        session: str = "default",
    ) -> dict[str, Any]:
        """Set a JSON key-value entry in an artifact's storage session."""
        session_name = validate_non_empty(session, "session")
        key_name = validate_non_empty(key, "key")
        return await self._request_dict(
            "PUT",
            build_artifact_storage_path(space_slug, rel_path),
            params={"session": session_name},
            json={"key": key_name, "value": value},
        )

    async def create_artifact_session(
        self,
        space_slug: str,
        rel_path: str,
        session: str,
    ) -> dict[str, Any]:
        """Create a named storage session for an artifact."""
        session_name = validate_non_empty(session, "session")
        return await self._request_dict(
            "POST",
            build_artifact_sessions_path(space_slug, rel_path),
            json={"session": session_name},
        )
