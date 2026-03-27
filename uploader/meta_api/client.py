from __future__ import annotations

import requests

META_GRAPH_API_BASE = "https://graph.facebook.com/v23.0"
INSTAGRAM_GRAPH_API_BASE = "https://graph.instagram.com/v23.0"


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
