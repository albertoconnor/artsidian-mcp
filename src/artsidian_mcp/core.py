"""Pure validation, URL building, payload shaping, and error formatting."""

from __future__ import annotations

from typing import Any, Literal, cast
from urllib.parse import quote

StorageScope = Literal["user", "shared"]

_VALID_STORAGE_SCOPES: frozenset[str] = frozenset({"user", "shared"})


class ArtsidianError(Exception):
    """Base exception for all Artsidian client errors."""


class ArtsidianConnectionError(ArtsidianError):
    """Raised when an HTTP request fails due to network or timeout issues."""


def redact_secret(text: str, secret: str) -> str:
    """Replace any occurrence of secret in text with [REDACTED]."""
    if not secret:
        return text
    return text.replace(secret, "[REDACTED]")


def _redact_value(value: Any, secret: str) -> Any:
    """Recursively redact secret from nested response values."""
    if not secret:
        return value
    if isinstance(value, str):
        return redact_secret(value, secret)
    if isinstance(value, dict):
        return {
            (_redact_value(k, secret) if isinstance(k, str) else k): _redact_value(v, secret)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact_value(item, secret) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item, secret) for item in value)
    return value


def format_api_error(
    status_code: int,
    error_code: str,
    message: str,
    *,
    renew_url: str | None = None,
    current_sha256: str | None = None,
    secret: str = "",
) -> str:
    """Format an API error into a clear, actionable message for the LLM and user."""
    parts = [f"Artsidian API error ({status_code} {error_code}): {message}"]
    if renew_url:
        parts.append(f"Renew token at: {renew_url}")
    if current_sha256:
        parts.append(
            f"Current sha256: {current_sha256}. Read the item again and retry with expected_sha256."
        )
    return redact_secret(" ".join(parts), secret)


class ArtsidianAPIError(ArtsidianError):
    """Raised when Artsidian's REST API returns a non-2xx HTTP status."""

    def __init__(
        self,
        *,
        status_code: int,
        error_code: str,
        message: str,
        renew_url: str | None = None,
        current_sha256: str | None = None,
        details: dict[str, Any] | None = None,
        secret: str = "",
    ) -> None:
        self.status_code = status_code
        self.error_code = error_code
        self.message = redact_secret(message, secret)
        self.renew_url = redact_secret(renew_url, secret) if renew_url else None
        self.current_sha256 = redact_secret(current_sha256, secret) if current_sha256 else None
        self.details = _redact_value(details, secret) if details is not None else None
        super().__init__(
            format_api_error(
                status_code,
                error_code,
                self.message,
                renew_url=self.renew_url,
                current_sha256=self.current_sha256,
                secret=secret,
            )
        )


def parse_api_error(
    status_code: int,
    body: Any,
    raw_text: str = "",
    *,
    secret: str = "",
    redirect_location: str | None = None,
) -> ArtsidianAPIError:
    """Parse an error HTTP response from Artsidian into an ArtsidianAPIError."""
    redirect_hint = (
        f"Unexpected redirect to {redirect_location}. "
        "Check ARTSIDIAN_URL (for example, https:// vs http://)."
        if 300 <= status_code < 400 and redirect_location
        else None
    )

    if isinstance(body, dict):
        error_code = str(body.get("error") or f"http_{status_code}")
        raw_message = body.get("message")
        renew_url_raw = body.get("renew_url")
        sha256_raw = body.get("sha256")

        renew_url = str(renew_url_raw) if renew_url_raw else None
        current_sha256 = str(sha256_raw) if sha256_raw else None

        if raw_message:
            message = str(raw_message)
        elif error_code == "disk_conflict" and current_sha256:
            message = "File on disk changed since last read."
        elif redirect_hint:
            message = redirect_hint
        else:
            message = f"Request failed with status {status_code}."

        return ArtsidianAPIError(
            status_code=status_code,
            error_code=error_code,
            message=message,
            renew_url=renew_url,
            current_sha256=current_sha256,
            details=body,
            secret=secret,
        )

    snippet = raw_text.strip()[:300]
    message = redirect_hint or snippet or f"Request failed with status {status_code}."
    return ArtsidianAPIError(
        status_code=status_code,
        error_code=f"http_{status_code}",
        message=message,
        secret=secret,
    )


def validate_space_slug(space_slug: str) -> str:
    """Validate a Space slug for safe URL path construction."""
    slug = space_slug.strip()
    if not slug:
        raise ValueError("space_slug must not be empty.")
    if any(ch.isspace() for ch in slug):
        raise ValueError("space_slug must not contain whitespace.")
    if "/" in slug or "\\" in slug or "\x00" in slug or slug in {".", ".."}:
        raise ValueError("space_slug contains invalid path characters.")
    return slug


def encode_space_slug(space_slug: str) -> str:
    """Validate and URL-encode a Space slug."""
    return quote(validate_space_slug(space_slug), safe="")


def normalize_rel_path(rel_path: str, *, allow_empty: bool = False) -> str:
    """Normalize and validate a relative path within a Space."""
    if "\x00" in rel_path or "\\" in rel_path:
        raise ValueError("rel_path contains invalid characters.")

    cleaned = rel_path.strip().strip("/")
    if not cleaned:
        if allow_empty:
            return ""
        raise ValueError("rel_path must not be empty.")

    segments = cleaned.split("/")
    for segment in segments:
        if not segment or segment in {".", ".."}:
            raise ValueError(f"rel_path contains invalid segment: {segment!r}")

    return "/".join(segments)


def encode_rel_path(rel_path: str) -> str:
    """Normalize and URL-encode each segment of a relative path."""
    normalized = normalize_rel_path(rel_path, allow_empty=False)
    return quote(normalized, safe="/")


def validate_item_name(name: str) -> str:
    """Validate a file or folder name for creation."""
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("name must not be empty.")
    if "/" in cleaned or "\\" in cleaned or "\x00" in cleaned or cleaned in {".", ".."}:
        raise ValueError("name must be a single file or folder name without path separators.")
    return cleaned


def validate_non_empty(value: str, field_name: str) -> str:
    """Validate that a required string field is non-empty after stripping."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    return cleaned


def validate_storage_scope(storage_scope: str) -> StorageScope:
    """Validate artifact storage_scope is either 'user' or 'shared'."""
    if storage_scope not in _VALID_STORAGE_SCOPES:
        raise ValueError("storage_scope must be 'user' or 'shared'.")
    return cast(StorageScope, storage_scope)


def validate_update_preconditions(expected_sha256: str, force: bool) -> str:
    """Ensure expected_sha256 is provided unless force=True."""
    sha = expected_sha256.strip()
    if not force and not sha:
        raise ValueError(
            "expected_sha256 is required unless force=True. "
            "Read the item first to obtain its current sha256."
        )
    return sha


def build_spaces_path() -> str:
    """Return the relative API path for listing Spaces."""
    return "spaces"


def build_tree_path(space_slug: str) -> str:
    """Return the relative API path for a Space's file tree."""
    return f"spaces/{encode_space_slug(space_slug)}/tree"


def build_folders_path(space_slug: str) -> str:
    """Return the relative API path for creating folders."""
    return f"spaces/{encode_space_slug(space_slug)}/folders"


def build_rename_path(space_slug: str) -> str:
    """Return the relative API path for renaming/moving items."""
    return f"spaces/{encode_space_slug(space_slug)}/rename"


def build_notes_collection_path(space_slug: str) -> str:
    """Return the relative API path for creating notes."""
    return f"spaces/{encode_space_slug(space_slug)}/notes"


def build_note_path(space_slug: str, rel_path: str) -> str:
    """Return the relative API path for reading/updating a note."""
    return f"spaces/{encode_space_slug(space_slug)}/notes/{encode_rel_path(rel_path)}"


def build_artifacts_collection_path(space_slug: str) -> str:
    """Return the relative API path for creating artifacts."""
    return f"spaces/{encode_space_slug(space_slug)}/artifacts"


def build_artifact_path(space_slug: str, rel_path: str) -> str:
    """Return the relative API path for reading/updating an artifact."""
    return f"spaces/{encode_space_slug(space_slug)}/artifacts/{encode_rel_path(rel_path)}"


def build_artifact_storage_path(space_slug: str, rel_path: str) -> str:
    """Return the relative API path for artifact storage."""
    return f"spaces/{encode_space_slug(space_slug)}/artifact-storage/{encode_rel_path(rel_path)}"


def build_artifact_sessions_path(space_slug: str, rel_path: str) -> str:
    """Return the relative API path for artifact storage sessions."""
    return f"spaces/{encode_space_slug(space_slug)}/artifact-sessions/{encode_rel_path(rel_path)}"


def build_update_note_payload(
    content: str,
    expected_sha256: str = "",
    force: bool = False,
) -> dict[str, Any]:
    """Build and validate the JSON payload for updating a note."""
    sha = validate_update_preconditions(expected_sha256, force)
    return {
        "content": content,
        "expected_sha256": sha,
        "force": force,
    }


def build_update_artifact_payload(
    html: str,
    expected_sha256: str = "",
    title: str | None = None,
    storage_scope: StorageScope | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Build and validate the JSON payload for updating an artifact."""
    sha = validate_update_preconditions(expected_sha256, force)
    payload: dict[str, Any] = {
        "html": html,
        "expected_sha256": sha,
        "force": force,
    }
    if title is not None:
        payload["title"] = title
    if storage_scope is not None:
        payload["storage_scope"] = validate_storage_scope(storage_scope)
    return payload
