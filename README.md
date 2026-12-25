# artsidian-mcp

Thin local `stdio` MCP client for Artsidian's `/api/v1/` REST API.

## Requirements

- Python `>=3.12`
- `uv` (recommended for running via `uvx`)
- A running Artsidian instance reachable over Tailscale or localhost
- A scoped Bearer token (`art_...`) created in Artsidian at `/settings/tokens/`

## Environment Variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `ARTSIDIAN_URL` | Yes | — | Base URL of your Artsidian server (e.g. `https://artsidian.<tailnet>.ts.net` or `http://localhost:8088`) |
| `ARTSIDIAN_TOKEN` | Yes | — | Scoped Bearer token (`art_...`) from `/settings/tokens/` |
| `ARTSIDIAN_TIMEOUT` | No | `30.0` | HTTP request timeout in seconds |

## Setup

### Claude Code

```bash
claude mcp add artsidian \
  -e ARTSIDIAN_URL="https://artsidian.<tailnet>.ts.net" \
  -e ARTSIDIAN_TOKEN="art_your_token_here" \
  -- uvx --from git+https://github.com/albertoconnor/artsidian-mcp artsidian-mcp
```

### Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "artsidian": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/albertoconnor/artsidian-mcp",
        "artsidian-mcp"
      ],
      "env": {
        "ARTSIDIAN_URL": "https://artsidian.<tailnet>.ts.net",
        "ARTSIDIAN_TOKEN": "art_your_token_here"
      }
    }
  }
}
```

### Cursor / Antigravity

Configure a `stdio` MCP server using the same `uvx` command and `ARTSIDIAN_URL` / `ARTSIDIAN_TOKEN` environment variables.

## Available Tools (13)

There are intentionally no delete tools.

| Tool | Endpoint | Description |
| --- | --- | --- |
| `list_spaces` | `GET /api/v1/spaces` | List accessible Spaces and roles |
| `get_space_tree` | `GET /api/v1/spaces/{space_slug}/tree` | Get full directory and file tree for a Space |
| `create_folder` | `POST /api/v1/spaces/{space_slug}/folders` | Create a folder |
| `rename_item` | `POST /api/v1/spaces/{space_slug}/rename` | Rename or move a note, artifact, or folder |
| `read_note` | `GET /api/v1/spaces/{space_slug}/notes/{rel_path}` | Read a Markdown note, frontmatter, and `sha256` |
| `create_note` | `POST /api/v1/spaces/{space_slug}/notes` | Create a new Markdown note |
| `update_note` | `PUT /api/v1/spaces/{space_slug}/notes/{rel_path}` | Update a Markdown note with `expected_sha256` |
| `read_artifact` | `GET /api/v1/spaces/{space_slug}/artifacts/{rel_path}` | Read an HTML artifact, sessions, and `sha256` |
| `create_artifact` | `POST /api/v1/spaces/{space_slug}/artifacts` | Create a new HTML5 artifact |
| `update_artifact` | `PUT /api/v1/spaces/{space_slug}/artifacts/{rel_path}` | Update an HTML5 artifact with `expected_sha256` |
| `get_artifact_storage` | `GET /api/v1/spaces/{space_slug}/artifact-storage/{rel_path}` | Read JSON state for an artifact session |
| `set_artifact_storage` | `PUT /api/v1/spaces/{space_slug}/artifact-storage/{rel_path}` | Write a JSON key-value pair to an artifact session |
| `create_artifact_session` | `POST /api/v1/spaces/{space_slug}/artifact-sessions/{rel_path}` | Create a named storage session for an artifact |

## Authoring Artsidian Artifacts

- Write self-contained HTML5 (`<!DOCTYPE html>`) with inline `<style>` and `<script>`.
- Make zero external network calls (`connect-src 'none'`).
- Artifacts run inside `<iframe sandbox="allow-scripts allow-forms">` without `allow-same-origin`, so `localStorage` is unavailable.
- Persist state via the injected async `window.artifactStorage` API (`get`, `set`, `delete`, `list`).
- Set `storage_scope` to `"user"` for personal state or `"shared"` for collaborative state across Space members.
- Always read a note or artifact first to obtain `sha256`, and pass `expected_sha256` on updates rather than `force=True`.

## Local Development

```bash
uv sync --dev
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run pytest -v
```
