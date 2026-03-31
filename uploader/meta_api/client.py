from __future__ import annotations

from pathlib import Path

import requests

META_GRAPH_API_BASE = "https://graph.facebook.com/v23.0"
INSTAGRAM_GRAPH_API_BASE = "https://graph.instagram.com/v23.0"


def _expect_dict_payload(payload: object, *, context: str) -> dict:
    if not isinstance(payload, dict):
        raise RuntimeError(f"{context} must be a JSON object")
    return payload


def _require_field(payload: dict, field: str, *, context: str) -> str:
    value = payload.get(field)
    if value in (None, ""):
        raise RuntimeError(f"{context} missing required field '{field}'")
    return str(value)


def _post_with_optional_local_source(url: str, access_token: str, payload: dict) -> requests.Response:
    data = {**payload, "access_token": access_token}
    source = data.pop("source", None)
    if source is None:
        return requests.post(url, data=data, timeout=30)

    with Path(source).open("rb") as source_handle:
        return requests.post(url, data=data, files={"source": source_handle}, timeout=30)


def exchange_code_for_token(app_id: str, app_secret: str, redirect_uri: str, code: str) -> dict:
    response = requests.post(
        f"{META_GRAPH_API_BASE}/oauth/access_token",
        data={
            "client_id": app_id,
            "client_secret": app_secret,
            "redirect_uri": redirect_uri,
            "code": code,
        },
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("meta oauth token response must be a JSON object")
    return payload


def fetch_facebook_pages(user_access_token: str) -> list[dict]:
    response = requests.get(
        f"{META_GRAPH_API_BASE}/me/accounts",
        params={
            "fields": "id,name,access_token,tasks",
            "access_token": user_access_token,
        },
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("facebook pages response must be a JSON object")
    pages = payload.get("data", [])
    if not isinstance(pages, list):
        raise RuntimeError("facebook pages response field 'data' must be a list")
    return pages


def fetch_instagram_profile(access_token: str) -> dict:
    response = requests.get(
        f"{INSTAGRAM_GRAPH_API_BASE}/me",
        params={
            "fields": "user_id,username,account_type,id",
            "access_token": access_token,
        },
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("instagram profile response must be a JSON object")
    if "user_id" not in payload and payload.get("id"):
        payload["user_id"] = str(payload["id"])
    return payload


def create_instagram_media_container(instagram_user_id: str, access_token: str, payload: dict) -> dict:
    response = requests.post(
        f"{META_GRAPH_API_BASE}/{instagram_user_id}/media",
        data={**payload, "access_token": access_token},
        timeout=30,
    )
    response.raise_for_status()
    body = _expect_dict_payload(response.json(), context="instagram media container response")
    _require_field(body, "id", context="instagram media container response")
    return body


def publish_instagram_media(instagram_user_id: str, access_token: str, creation_id: str) -> dict:
    response = requests.post(
        f"{META_GRAPH_API_BASE}/{instagram_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": access_token},
        timeout=30,
    )
    response.raise_for_status()
    body = _expect_dict_payload(response.json(), context="instagram media publish response")
    _require_field(body, "id", context="instagram media publish response")
    return body


def publish_facebook_photo(page_id: str, page_access_token: str, payload: dict) -> dict:
    response = _post_with_optional_local_source(
        f"{META_GRAPH_API_BASE}/{page_id}/photos",
        page_access_token,
        payload,
    )
    response.raise_for_status()
    body = _expect_dict_payload(response.json(), context="facebook photo publish response")
    if not body.get("post_id") and not body.get("id"):
        raise RuntimeError("facebook photo publish response missing required field 'post_id' or 'id'")
    return body


def publish_facebook_video(page_id: str, page_access_token: str, payload: dict) -> dict:
    response = _post_with_optional_local_source(
        f"{META_GRAPH_API_BASE}/{page_id}/videos",
        page_access_token,
        payload,
    )
    response.raise_for_status()
    body = _expect_dict_payload(response.json(), context="facebook video publish response")
    _require_field(body, "id", context="facebook video publish response")
    return body
