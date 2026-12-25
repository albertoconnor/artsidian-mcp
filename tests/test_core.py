"""Tests for pure validation, URL encoding, and error formatting in artsidian_mcp.core."""

from __future__ import annotations

import pytest

from artsidian_mcp.core import (
    build_update_artifact_payload,
    build_update_note_payload,
    encode_rel_path,
    encode_space_slug,
    normalize_rel_path,
    parse_api_error,
    redact_secret,
    validate_item_name,
    validate_storage_scope,
)


def test_encode_space_slug_valid() -> None:
    assert encode_space_slug("team-notes") == "team-notes"
    assert encode_space_slug("  my_space  ") == "my_space"


@pytest.mark.parametrize("bad_slug", ["", "   ", "a/b", "a\\b", "has space", ".", "..", "a\x00b"])
def test_encode_space_slug_rejects_invalid(bad_slug: str) -> None:
    with pytest.raises(ValueError):
        encode_space_slug(bad_slug)


def test_normalize_and_encode_rel_path() -> None:
    assert normalize_rel_path("", allow_empty=True) == ""
    assert normalize_rel_path("/folder/note.md/") == "folder/note.md"
    assert encode_rel_path("folder/my note #1?.md") == "folder/my%20note%20%231%3F.md"
    assert encode_rel_path("café/100% done.html") == "caf%C3%A9/100%25%20done.html"


@pytest.mark.parametrize(
    "bad_path",
    ["", "   ", "/", "a//b", "../secret", "a/../b", "./note.md", "a\\b", "a\x00b"],
)
def test_normalize_rel_path_rejects_invalid(bad_path: str) -> None:
    with pytest.raises(ValueError):
        normalize_rel_path(bad_path, allow_empty=False)


@pytest.mark.parametrize("bad_name", ["", "  ", "a/b", "a\\b", ".", "..", "a\x00b"])
def test_validate_item_name_rejects_invalid(bad_name: str) -> None:
    with pytest.raises(ValueError):
        validate_item_name(bad_name)


def test_validate_storage_scope() -> None:
    assert validate_storage_scope("user") == "user"
    assert validate_storage_scope("shared") == "shared"
    with pytest.raises(ValueError, match="storage_scope"):
        validate_storage_scope("global")


def test_update_payload_requires_sha256_unless_forced() -> None:
    with pytest.raises(ValueError, match="expected_sha256"):
        build_update_note_payload(content="hello")

    forced = build_update_note_payload(content="hello", force=True)
    assert forced == {"content": "hello", "expected_sha256": "", "force": True}

    artifact_payload = build_update_artifact_payload(
        html="<!DOCTYPE html><html></html>",
        expected_sha256="abc123",
    )
    assert artifact_payload == {
        "html": "<!DOCTYPE html><html></html>",
        "expected_sha256": "abc123",
        "force": False,
    }


@pytest.mark.parametrize(
    "error_code",
    ["token_expired", "token_revoked", "invalid_token", "user_inactive"],
)
def test_parse_api_error_401_surfaces_message_and_renew_url(error_code: str) -> None:
    err = parse_api_error(
        401,
        {
            "error": error_code,
            "message": "Your token is no longer valid.",
            "renew_url": "https://artsidian.example.ts.net/settings/tokens/",
        },
        secret="art_secret_123",
    )
    assert err.status_code == 401
    assert err.error_code == error_code
    assert err.renew_url == "https://artsidian.example.ts.net/settings/tokens/"
    text = str(err)
    assert "Your token is no longer valid." in text
    assert "https://artsidian.example.ts.net/settings/tokens/" in text


def test_parse_api_error_409_disk_conflict_surfaces_sha256() -> None:
    err = parse_api_error(
        409,
        {"error": "disk_conflict", "sha256": "deadbeef1234"},
    )
    assert err.status_code == 409
    assert err.error_code == "disk_conflict"
    assert err.current_sha256 == "deadbeef1234"
    assert "deadbeef1234" in str(err)


@pytest.mark.parametrize(
    ("status_code", "error_code", "message"),
    [
        (400, "bad_request", "Invalid JSON body"),
        (403, "forbidden", "Write access required"),
        (404, "not_found", "Note not found"),
        (409, "conflict", "File already exists"),
        (413, "payload_too_large", "Exceeds 2 MB limit"),
        (415, "unsupported_media_type", "Binary files are not supported"),
    ],
)
def test_parse_api_error_standard_codes(status_code: int, error_code: str, message: str) -> None:
    err = parse_api_error(status_code, {"error": error_code, "message": message})
    assert err.status_code == status_code
    assert err.error_code == error_code
    assert message in str(err)


def test_parse_api_error_non_json_and_secret_redaction() -> None:
    secret = "art_very_secret_999"
    long_html = f"<html>Bad Gateway {secret} " + ("x" * 500) + "</html>"
    err = parse_api_error(502, None, raw_text=long_html, secret=secret)
    assert err.status_code == 502
    assert secret not in str(err)
    assert len(err.message) <= 300
    assert redact_secret(f"Bearer {secret}", secret) == "Bearer [REDACTED]"


def test_parse_api_error_redacts_nested_details_and_formats_redirect() -> None:
    secret = "art_nested_secret_777"
    err = parse_api_error(
        400,
        {
            "error": "bad_request",
            "message": "Bad input",
            "nested": {"headers": [f"Bearer {secret}"]},
        },
        secret=secret,
    )
    assert err.details == {
        "error": "bad_request",
        "message": "Bad input",
        "nested": {"headers": ["Bearer [REDACTED]"]},
    }

    redirect_err = parse_api_error(
        301,
        None,
        raw_text="",
        redirect_location="https://artsidian.example.ts.net/api/v1/spaces",
    )
    assert redirect_err.status_code == 301
    assert "Unexpected redirect to https://artsidian.example.ts.net/api/v1/spaces" in str(
        redirect_err
    )
