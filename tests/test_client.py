"""Deterministic tests for ArtsidianClient using httpx.MockTransport."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from artsidian_mcp.client import ArtsidianClient
from artsidian_mcp.config import ArtsidianConfig
from artsidian_mcp.core import ArtsidianAPIError, ArtsidianConnectionError

SECRET_TOKEN = "art_client_test_token_xyz"


def _make_config(base_url: str = "https://artsidian.example.ts.net") -> ArtsidianConfig:
    return ArtsidianConfig(base_url=base_url, token=SECRET_TOKEN, timeout=5.0)


async def test_client_all_13_endpoints_via_mock_transport() -> None:
    recorded: list[tuple[str, str, dict[str, str], Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {SECRET_TOKEN}"
        assert request.headers["Accept"] == "application/json"

        body = json.loads(request.content.decode()) if request.content else None
        params = dict(request.url.params)
        recorded.append((request.method, request.url.raw_path.decode(), params, body))

        path = request.url.path
        if request.method == "GET" and path == "/api/v1/spaces":
            return httpx.Response(
                200,
                json=[{"slug": "personal", "name": "Personal", "role": "write"}],
            )
        if request.method == "GET" and path == "/api/v1/spaces/personal/tree":
            return httpx.Response(200, json={"space_slug": "personal", "tree": []})
        if request.method == "POST" and path == "/api/v1/spaces/personal/folders":
            return httpx.Response(201, json={"rel_path": "projects/2026"})
        if request.method == "POST" and path == "/api/v1/spaces/personal/rename":
            return httpx.Response(200, json={"rel_path": "projects/renamed.md"})
        if request.method == "GET" and path.startswith("/api/v1/spaces/personal/notes/"):
            return httpx.Response(
                200,
                json={
                    "rel_path": "projects/my note #1.md",
                    "content": "# Hi",
                    "frontmatter": {},
                    "sha256": "sha1",
                },
            )
        if request.method == "POST" and path == "/api/v1/spaces/personal/notes":
            return httpx.Response(201, json={"rel_path": "projects/new.md", "sha256": "sha2"})
        if request.method == "PUT" and path.startswith("/api/v1/spaces/personal/notes/"):
            return httpx.Response(200, json={"rel_path": "projects/new.md", "sha256": "sha3"})
        if request.method == "GET" and path.startswith("/api/v1/spaces/personal/artifacts/"):
            return httpx.Response(
                200,
                json={
                    "rel_path": "apps/tracker.html",
                    "title": "Tracker",
                    "storage_scope": "user",
                    "html": "<!DOCTYPE html>",
                    "sessions": ["default"],
                    "sha256": "asha1",
                },
            )
        if request.method == "POST" and path == "/api/v1/spaces/personal/artifacts":
            return httpx.Response(
                201,
                json={
                    "rel_path": "apps/tracker.html",
                    "title": "Tracker",
                    "storage_scope": "shared",
                    "html": "<!DOCTYPE html>",
                    "sessions": ["default"],
                    "sha256": "asha2",
                },
            )
        if request.method == "PUT" and path.startswith("/api/v1/spaces/personal/artifacts/"):
            return httpx.Response(
                200,
                json={
                    "rel_path": "apps/tracker.html",
                    "title": "Tracker",
                    "storage_scope": "shared",
                    "sha256": "asha3",
                },
            )
        if request.method == "GET" and path.startswith("/api/v1/spaces/personal/artifact-storage/"):
            return httpx.Response(
                200,
                json={"session": "sprint-1", "keys": ["k"], "data": {"k": 1}},
            )
        if request.method == "PUT" and path.startswith("/api/v1/spaces/personal/artifact-storage/"):
            return httpx.Response(200, json={"status": "ok", "session": "sprint-1", "key": "k"})
        if request.method == "POST" and path.startswith(
            "/api/v1/spaces/personal/artifact-sessions/"
        ):
            return httpx.Response(201, json={"session": "sprint-1"})
        return httpx.Response(
            404,
            json={"error": "not_found", "message": f"Unexpected {request.method} {path}"},
        )

    async with ArtsidianClient(_make_config(), transport=httpx.MockTransport(handler)) as client:
        assert await client.list_spaces() == [
            {"slug": "personal", "name": "Personal", "role": "write"}
        ]
        assert await client.get_space_tree("personal") == {"space_slug": "personal", "tree": []}
        assert await client.create_folder("personal", "2026", parent_rel_path="projects") == {
            "rel_path": "projects/2026"
        }
        assert await client.rename_item("personal", "projects/old.md", "projects/renamed.md") == {
            "rel_path": "projects/renamed.md"
        }
        note = await client.read_note("personal", "projects/my note #1.md")
        assert note["sha256"] == "sha1"
        created_note = await client.create_note(
            "personal",
            "new.md",
            content="# New",
            parent_rel_path="projects",
        )
        assert created_note["sha256"] == "sha2"
        updated_note = await client.update_note(
            "personal",
            "projects/new.md",
            content="# Updated",
            expected_sha256="sha2",
        )
        assert updated_note["sha256"] == "sha3"
        assert (await client.read_artifact("personal", "apps/tracker.html"))["sha256"] == "asha1"
        created_art = await client.create_artifact(
            "personal",
            "tracker.html",
            html="<!DOCTYPE html>",
            title="Tracker",
            storage_scope="shared",
            parent_rel_path="apps",
        )
        assert created_art["sha256"] == "asha2"
        updated_art = await client.update_artifact(
            "personal",
            "apps/tracker.html",
            html="<!DOCTYPE html><body>v2</body>",
            expected_sha256="asha2",
        )
        assert updated_art["sha256"] == "asha3"
        storage = await client.get_artifact_storage(
            "personal",
            "apps/tracker.html",
            session="sprint-1",
        )
        assert storage["data"] == {"k": 1}
        set_res = await client.set_artifact_storage(
            "personal",
            "apps/tracker.html",
            "k",
            2,
            session="sprint-1",
        )
        assert set_res["status"] == "ok"
        session_res = await client.create_artifact_session(
            "personal",
            "apps/tracker.html",
            "sprint-1",
        )
        assert session_res == {"session": "sprint-1"}

    assert len(recorded) == 13
    assert recorded[4][1] == "/api/v1/spaces/personal/notes/projects/my%20note%20%231.md"
    assert recorded[9][3] == {
        "html": "<!DOCTYPE html><body>v2</body>",
        "expected_sha256": "asha2",
        "force": False,
    }
    assert recorded[10][2] == {"session": "sprint-1"}
    assert recorded[11][2] == {"session": "sprint-1"}
    assert recorded[11][3] == {"key": "k", "value": 2}


async def test_client_preserves_subpath_prefix() -> None:
    seen_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_paths.append(request.url.path)
        return httpx.Response(200, json=[])

    config = _make_config("https://host.ts.net/sub/artsidian")
    async with ArtsidianClient(config, transport=httpx.MockTransport(handler)) as client:
        await client.list_spaces()

    assert seen_paths == ["/sub/artsidian/api/v1/spaces"]


async def test_client_surfaces_401_renew_url_and_409_disk_conflict() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/spaces"):
            return httpx.Response(
                401,
                json={
                    "error": "token_expired",
                    "message": "Token 'work-laptop' expired.",
                    "renew_url": "https://artsidian.example.ts.net/settings/tokens/",
                },
            )
        return httpx.Response(409, json={"error": "disk_conflict", "sha256": "new_sha_999"})

    async with ArtsidianClient(_make_config(), transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ArtsidianAPIError) as exc_401:
            await client.list_spaces()
        assert exc_401.value.status_code == 401
        assert "Token 'work-laptop' expired." in str(exc_401.value)
        assert "https://artsidian.example.ts.net/settings/tokens/" in str(exc_401.value)
        assert SECRET_TOKEN not in str(exc_401.value)

        with pytest.raises(ArtsidianAPIError) as exc_409:
            await client.update_note("personal", "a.md", "body", expected_sha256="old")
        assert exc_409.value.status_code == 409
        assert exc_409.value.current_sha256 == "new_sha_999"
        assert "new_sha_999" in str(exc_409.value)


async def test_client_connection_and_timeout_errors_redact_token() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"Timed out with {SECRET_TOKEN}", request=request)

    transport = httpx.MockTransport(timeout_handler)
    async with ArtsidianClient(_make_config(), transport=transport) as client:
        with pytest.raises(ArtsidianConnectionError) as exc_info:
            await client.list_spaces()
        assert SECRET_TOKEN not in str(exc_info.value)
        assert "[REDACTED]" in str(exc_info.value)

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"Refused {SECRET_TOKEN}", request=request)

    async with ArtsidianClient(_make_config(), transport=httpx.MockTransport(connect_handler)) as c:
        with pytest.raises(ArtsidianConnectionError) as exc_conn:
            await c.list_spaces()
        assert SECRET_TOKEN not in str(exc_conn.value)
        assert "[REDACTED]" in str(exc_conn.value)


async def test_client_handles_200_non_json_unexpected_shape_and_redirects() -> None:
    def html_200(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text=f"<html>Tailscale Login {SECRET_TOKEN}</html>",
        )

    async with ArtsidianClient(_make_config(), transport=httpx.MockTransport(html_200)) as client:
        with pytest.raises(ArtsidianAPIError) as exc_html:
            await client.list_spaces()
        assert exc_html.value.error_code == "invalid_json"
        assert "text/html" in str(exc_html.value)
        assert SECRET_TOKEN not in str(exc_html.value)

    def wrong_shape(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"not": "a list"})

    async with ArtsidianClient(
        _make_config(), transport=httpx.MockTransport(wrong_shape)
    ) as client:
        with pytest.raises(ArtsidianAPIError) as exc_shape:
            await client.list_spaces()
        assert exc_shape.value.error_code == "invalid_response"

    def redirect_301(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            301,
            headers={"location": "https://artsidian.example.ts.net/api/v1/spaces"},
        )

    async with ArtsidianClient(
        _make_config(), transport=httpx.MockTransport(redirect_301)
    ) as client:
        with pytest.raises(ArtsidianAPIError) as exc_redir:
            await client.list_spaces()
        assert exc_redir.value.status_code == 301
        assert "Unexpected redirect to https://artsidian.example.ts.net/api/v1/spaces" in str(
            exc_redir.value
        )


async def test_client_update_artifact_options_force_and_external_http_client() -> None:
    seen_bodies: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(json.loads(request.content.decode()))
        return httpx.Response(
            200,
            json={"rel_path": "a.html", "title": "New", "storage_scope": "shared", "sha256": "s2"},
        )

    external = httpx.AsyncClient(
        base_url="https://artsidian.example.ts.net/api/v1/",
        transport=httpx.MockTransport(handler),
    )
    async with ArtsidianClient(_make_config(), http_client=external) as client:
        await client.update_artifact(
            "personal",
            "a.html",
            html="<!DOCTYPE html>",
            title="New",
            storage_scope="shared",
            force=True,
        )
    assert not external.is_closed
    await external.aclose()
    assert seen_bodies == [
        {
            "html": "<!DOCTYPE html>",
            "expected_sha256": "",
            "force": True,
            "title": "New",
            "storage_scope": "shared",
        }
    ]
