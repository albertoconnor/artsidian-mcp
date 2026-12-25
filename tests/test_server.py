"""Tests for the MCPServer adapter in artsidian_mcp.server."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, GetPromptResult, TextContent

from artsidian_mcp.client import ArtsidianClient
from artsidian_mcp.config import ArtsidianConfig
from artsidian_mcp.server import SERVER_INSTRUCTIONS, create_server

SECRET_TOKEN = "art_server_test_secret"


def _make_mock_client(handler: Callable[[httpx.Request], httpx.Response]) -> ArtsidianClient:
    config = ArtsidianConfig(base_url="https://artsidian.example.ts.net", token=SECRET_TOKEN)
    return ArtsidianClient(config, transport=httpx.MockTransport(handler))


async def test_server_registers_exactly_13_tools_and_no_delete_tools() -> None:
    client = _make_mock_client(lambda _req: httpx.Response(200, json=[]))
    try:
        server = create_server(client=client)
        tools = await server.list_tools()
        names = {tool.name for tool in tools}
        assert names == {
            "list_spaces",
            "get_space_tree",
            "create_folder",
            "rename_item",
            "read_note",
            "create_note",
            "update_note",
            "read_artifact",
            "create_artifact",
            "update_artifact",
            "get_artifact_storage",
            "set_artifact_storage",
            "create_artifact_session",
        }
        assert not any("delete" in name for name in names)

        by_name = {tool.name: tool for tool in tools}
        read_only_tools = {
            "list_spaces",
            "get_space_tree",
            "read_note",
            "read_artifact",
            "get_artifact_storage",
        }
        for name, tool in by_name.items():
            assert tool.annotations is not None
            assert tool.annotations.destructive_hint is False
            assert tool.annotations.read_only_hint is (name in read_only_tools)
    finally:
        await client.aclose()


async def test_server_instructions_and_prompt_cover_artifact_authoring() -> None:
    client = _make_mock_client(lambda _req: httpx.Response(200, json=[]))
    try:
        server = create_server(client=client)
        assert "window.artifactStorage" in SERVER_INSTRUCTIONS
        assert "connect-src 'none'" in SERVER_INSTRUCTIONS
        assert "expected_sha256" in SERVER_INSTRUCTIONS
        assert "renew_url" in SERVER_INSTRUCTIONS

        prompts = await server.list_prompts()
        assert [p.name for p in prompts] == ["artifact_authoring_guide"]
        prompt_result = await server.get_prompt("artifact_authoring_guide")
        assert isinstance(prompt_result, GetPromptResult)
        prompt_text = str(prompt_result.messages[0].content)
        assert "window.artifactStorage" in prompt_text
        assert "allow-same-origin" in prompt_text
    finally:
        await client.aclose()


async def test_server_calls_all_13_tools() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == "/api/v1/spaces":
            return httpx.Response(200, json=[{"slug": "s1", "name": "S1", "role": "write"}])
        if request.method == "GET" and path == "/api/v1/spaces/s1/tree":
            return httpx.Response(200, json={"space_slug": "s1", "tree": []})
        if request.method == "POST" and path == "/api/v1/spaces/s1/folders":
            return httpx.Response(201, json={"rel_path": "docs"})
        if request.method == "POST" and path == "/api/v1/spaces/s1/rename":
            return httpx.Response(200, json={"rel_path": "docs/b.md"})
        if request.method == "GET" and path == "/api/v1/spaces/s1/notes/docs/b.md":
            return httpx.Response(
                200,
                json={
                    "rel_path": "docs/b.md",
                    "content": "hi",
                    "frontmatter": {},
                    "sha256": "n1",
                },
            )
        if request.method == "POST" and path == "/api/v1/spaces/s1/notes":
            return httpx.Response(201, json={"rel_path": "docs/a.md", "sha256": "n0"})
        if request.method == "PUT" and path == "/api/v1/spaces/s1/notes/docs/b.md":
            return httpx.Response(200, json={"rel_path": "docs/b.md", "sha256": "n2"})
        if request.method == "GET" and path == "/api/v1/spaces/s1/artifacts/app.html":
            return httpx.Response(
                200,
                json={
                    "rel_path": "app.html",
                    "title": "App",
                    "storage_scope": "user",
                    "html": "<!DOCTYPE html>",
                    "sessions": ["default"],
                    "sha256": "a1",
                },
            )
        if request.method == "POST" and path == "/api/v1/spaces/s1/artifacts":
            return httpx.Response(
                201,
                json={
                    "rel_path": "app.html",
                    "title": "App",
                    "storage_scope": "user",
                    "html": "<!DOCTYPE html>",
                    "sessions": ["default"],
                    "sha256": "a0",
                },
            )
        if request.method == "PUT" and path == "/api/v1/spaces/s1/artifacts/app.html":
            return httpx.Response(
                200,
                json={
                    "rel_path": "app.html",
                    "title": "App",
                    "storage_scope": "user",
                    "sha256": "a2",
                },
            )
        if request.method == "GET" and path == "/api/v1/spaces/s1/artifact-storage/app.html":
            return httpx.Response(
                200,
                json={"session": "default", "keys": ["count"], "data": {"count": 1}},
            )
        if request.method == "PUT" and path == "/api/v1/spaces/s1/artifact-storage/app.html":
            return httpx.Response(200, json={"status": "ok", "session": "default", "key": "count"})
        if request.method == "POST" and path == "/api/v1/spaces/s1/artifact-sessions/app.html":
            return httpx.Response(201, json={"session": "s2"})
        return httpx.Response(404, json={"error": "not_found", "message": "not found"})

    def _decode_first_text(result: object) -> object:
        assert isinstance(result, CallToolResult)
        assert result.is_error is False
        block = result.content[0]
        assert isinstance(block, TextContent)
        return json.loads(block.text)

    client = _make_mock_client(handler)
    try:
        server = create_server(client=client)
        assert _decode_first_text(await server.call_tool("list_spaces", {})) == {
            "slug": "s1",
            "name": "S1",
            "role": "write",
        }
        assert _decode_first_text(
            await server.call_tool("get_space_tree", {"space_slug": "s1"})
        ) == {
            "space_slug": "s1",
            "tree": [],
        }
        assert _decode_first_text(
            await server.call_tool("create_folder", {"space_slug": "s1", "name": "docs"})
        ) == {"rel_path": "docs"}
        assert _decode_first_text(
            await server.call_tool(
                "rename_item",
                {"space_slug": "s1", "old_rel_path": "docs/a.md", "new_rel_path": "docs/b.md"},
            )
        ) == {"rel_path": "docs/b.md"}
        note_res = _decode_first_text(
            await server.call_tool("read_note", {"space_slug": "s1", "rel_path": "docs/b.md"})
        )
        assert isinstance(note_res, dict) and note_res["sha256"] == "n1"
        created_note = _decode_first_text(
            await server.call_tool(
                "create_note", {"space_slug": "s1", "name": "a.md", "content": "x"}
            )
        )
        assert isinstance(created_note, dict) and created_note["sha256"] == "n0"
        updated_note = _decode_first_text(
            await server.call_tool(
                "update_note",
                {
                    "space_slug": "s1",
                    "rel_path": "docs/b.md",
                    "content": "y",
                    "expected_sha256": "n1",
                },
            )
        )
        assert isinstance(updated_note, dict) and updated_note["sha256"] == "n2"
        read_art = _decode_first_text(
            await server.call_tool("read_artifact", {"space_slug": "s1", "rel_path": "app.html"})
        )
        assert isinstance(read_art, dict) and read_art["sha256"] == "a1"
        created_art = _decode_first_text(
            await server.call_tool(
                "create_artifact",
                {"space_slug": "s1", "name": "app.html", "html": "<!DOCTYPE html>"},
            )
        )
        assert isinstance(created_art, dict) and created_art["sha256"] == "a0"
        updated_art = _decode_first_text(
            await server.call_tool(
                "update_artifact",
                {
                    "space_slug": "s1",
                    "rel_path": "app.html",
                    "html": "<!DOCTYPE html>",
                    "expected_sha256": "a1",
                },
            )
        )
        assert isinstance(updated_art, dict) and updated_art["sha256"] == "a2"
        storage_res = _decode_first_text(
            await server.call_tool(
                "get_artifact_storage",
                {"space_slug": "s1", "rel_path": "app.html"},
            )
        )
        assert isinstance(storage_res, dict) and storage_res["data"] == {"count": 1}
        set_res = _decode_first_text(
            await server.call_tool(
                "set_artifact_storage",
                {"space_slug": "s1", "rel_path": "app.html", "key": "count", "value": 2},
            )
        )
        assert isinstance(set_res, dict) and set_res["status"] == "ok"
        session_res = _decode_first_text(
            await server.call_tool(
                "create_artifact_session",
                {"space_slug": "s1", "rel_path": "app.html", "session": "s2"},
            )
        )
        assert session_res == {"session": "s2"}
    finally:
        await client.aclose()


async def test_server_surfaces_401_renew_url_and_409_conflict_as_tool_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/spaces"):
            return httpx.Response(
                401,
                json={
                    "error": "token_revoked",
                    "message": "Token was revoked.",
                    "renew_url": "https://artsidian.example.ts.net/settings/tokens/",
                },
            )
        return httpx.Response(409, json={"error": "disk_conflict", "sha256": "fresh_sha"})

    client = _make_mock_client(handler)
    try:
        server = create_server(client=client)
        with pytest.raises(ToolError) as exc_401:
            await server.call_tool("list_spaces", {})
        assert "Token was revoked." in str(exc_401.value)
        assert "https://artsidian.example.ts.net/settings/tokens/" in str(exc_401.value)
        assert SECRET_TOKEN not in str(exc_401.value)

        with pytest.raises(ToolError) as exc_409:
            await server.call_tool(
                "update_note",
                {
                    "space_slug": "s1",
                    "rel_path": "n.md",
                    "content": "x",
                    "expected_sha256": "stale",
                },
            )
        assert "fresh_sha" in str(exc_409.value)

        with pytest.raises(ToolError, match="expected_sha256"):
            await server.call_tool(
                "update_note",
                {"space_slug": "s1", "rel_path": "n.md", "content": "x"},
            )
    finally:
        await client.aclose()
