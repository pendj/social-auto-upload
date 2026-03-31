from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path


def save_account_state(account_file: Path, payload: dict) -> None:
    account_file.parent.mkdir(parents=True, exist_ok=True)
    account_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_account_state(account_file: Path) -> dict:
    if not account_file.exists():
        raise RuntimeError(f"account state file does not exist: {account_file}")
    payload = json.loads(account_file.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError(f"account state is not a JSON object: {account_file}")
    return payload


def choose_facebook_page(pages: list[dict], page_id: str | None = None) -> dict:
    candidates = [page for page in pages if page.get("access_token")]
    if not candidates:
        raise RuntimeError("facebook login failed: no publishable pages returned")

    if page_id:
        for candidate in candidates:
            if candidate.get("id") == page_id:
                return candidate
        raise RuntimeError(f"facebook login failed: page_id {page_id} not found")

    if len(candidates) > 1:
        joined = ", ".join(
            f"{item.get('id', 'unknown')}:{item.get('name', 'unknown')}" for item in candidates
        )
        raise RuntimeError(
            f"facebook login requires --page-id because multiple pages are available: {joined}"
        )
    return candidates[0]


def _resolve_expires_at(expires_at: str | None = None, expires_in: int | str | None = None) -> str | None:
    if expires_at:
        return expires_at
    if expires_in in (None, ""):
        return None
    return (datetime.now(UTC) + timedelta(seconds=int(expires_in))).isoformat()


def build_instagram_account_state(
    *,
    account_name: str,
    access_token: str,
    instagram_user_id: str,
    account_type: str | None = None,
    instagram_username: str | None = None,
    expires_at: str | None = None,
    expires_in: int | str | None = None,
    granted_scopes: list[str] | None = None,
    publish_mode: str = "managed",
) -> dict:
    return {
        "platform": "instagram",
        "account_name": account_name,
        "login_mode": "meta_api",
        "access_token": access_token,
        "expires_at": _resolve_expires_at(expires_at=expires_at, expires_in=expires_in),
        "granted_scopes": granted_scopes or [],
        "instagram_user_id": instagram_user_id,
        "instagram_username": instagram_username or "",
        "account_type": (account_type or "").upper(),
        "publish_mode": publish_mode,
    }


def build_facebook_account_state(
    *,
    account_name: str,
    user_access_token: str,
    page_id: str,
    page_access_token: str,
    page_name: str | None = None,
    expires_at: str | None = None,
    expires_in: int | str | None = None,
    granted_scopes: list[str] | None = None,
    publish_mode: str = "native_or_managed",
) -> dict:
    return {
        "platform": "facebook",
        "account_name": account_name,
        "login_mode": "meta_api",
        "user_access_token": user_access_token,
        "page_access_token": page_access_token,
        "expires_at": _resolve_expires_at(expires_at=expires_at, expires_in=expires_in),
        "granted_scopes": granted_scopes or [],
        "page_id": page_id,
        "page_name": page_name or "",
        "publish_mode": publish_mode,
    }


def validate_instagram_account_state(payload: dict) -> dict:
    if payload.get("platform") != "instagram":
        raise ValueError("instagram account state must have platform=instagram")
    if not payload.get("access_token"):
        raise ValueError("instagram account state missing access_token")
    if not payload.get("instagram_user_id"):
        raise RuntimeError("instagram account state missing instagram_user_id target")

    account_type = str(payload.get("account_type") or "").upper()
    if account_type not in {"BUSINESS", "CREATOR"}:
        raise RuntimeError(
            "instagram login requires a Business or Creator account. "
            f"Current type: {payload.get('account_type') or 'UNKNOWN'}"
        )
    return payload


def validate_facebook_account_state(payload: dict) -> dict:
    if payload.get("platform") != "facebook":
        raise ValueError("facebook account state must have platform=facebook")
    if not payload.get("user_access_token"):
        raise ValueError("facebook account state missing user_access_token")
    if not payload.get("page_id"):
        raise RuntimeError("facebook account state missing page_id target")
    if not payload.get("page_access_token"):
        raise RuntimeError("facebook account state missing page_access_token target")
    return payload


def get_instagram_publish_target(payload: dict) -> tuple[str, str]:
    validated = validate_instagram_account_state(payload)
    instagram_user_id = str(validated.get("instagram_user_id") or "").strip()
    access_token = str(validated.get("access_token") or "").strip()
    if not instagram_user_id:
        raise RuntimeError("instagram account state missing instagram_user_id target")
    if not access_token:
        raise RuntimeError("instagram account state missing access_token")
    return instagram_user_id, access_token


def get_facebook_publish_target(payload: dict) -> tuple[str, str]:
    validated = validate_facebook_account_state(payload)
    page_id = str(validated.get("page_id") or "").strip()
    page_access_token = str(validated.get("page_access_token") or "").strip()
    if not page_id:
        raise RuntimeError("facebook account state missing page_id target")
    if not page_access_token:
        raise RuntimeError("facebook account state missing page_access_token target")
    return page_id, page_access_token
