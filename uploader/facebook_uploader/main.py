from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Iterable

import requests

from conf import (
    META_APP_ID,
    META_APP_SECRET,
    META_CALLBACK_HOST,
    META_CALLBACK_PATH,
    META_CALLBACK_PORT,
    META_CALLBACK_URL,
)
from uploader.meta_api.auth import FACEBOOK_LOGIN_SCOPES, announce_login_url_and_try_open, build_login_url, wait_for_auth_code
from uploader.meta_api.client import (
    META_GRAPH_API_BASE,
    exchange_code_for_token,
    fetch_facebook_pages,
    publish_facebook_photo,
    publish_facebook_video,
)
from uploader.meta_api.runtime import (
    build_facebook_account_state,
    choose_facebook_page,
    get_facebook_publish_target,
    load_account_state,
    save_account_state,
    validate_facebook_account_state,
)
from uploader.overseas_common import CliOperationError, resolve_account_file

if TYPE_CHECKING:
    from sau_cli import FacebookLoginRequest, FacebookNoteUploadRequest, FacebookVideoUploadRequest


def _normalized_tags(tags: Iterable[str]) -> list[str]:
    cleaned: list[str] = []
    for tag in tags:
        stripped = str(tag).strip().lstrip("#")
        if stripped:
            cleaned.append(stripped)
    return cleaned


def build_facebook_caption(title: str, note: str, tags: list[str]) -> str:
    parts: list[str] = []
    title_clean = title.strip()
    if title_clean:
        parts.append(title_clean)
    note_clean = note.strip()
    if note_clean:
        parts.append(note_clean)
    normalized_tags = _normalized_tags(tags)
    if normalized_tags:
        parts.append(" ".join(f"#{tag}" for tag in normalized_tags))
    return "\n\n".join(parts)


def build_facebook_photo_payloads(
    request: FacebookNoteUploadRequest,
    image_urls: list[str],
) -> list[dict]:
    if not image_urls:
        raise ValueError("Facebook photo payloads require at least one image URL")

    caption = build_facebook_caption(request.title, request.note, request.tags)
    if len(image_urls) == 1:
        return [{"url": image_urls[0], "caption": caption, "published": True}]

    payloads = [{"url": image_url, "published": False} for image_url in image_urls]
    payloads[-1]["caption"] = caption
    return payloads


def _resolve_meta_app_credentials(*, platform: str, action: str, account_name: str) -> tuple[str, str]:
    app_id = META_APP_ID.strip()
    app_secret = META_APP_SECRET.strip()
    if not app_id or not app_secret:
        raise CliOperationError(
            category="auth_error",
            platform=platform,
            action=action,
            account_name=account_name,
            retryable=False,
            next_action="set META_APP_ID and META_APP_SECRET in conf.py or environment",
            message="Meta app credentials are missing",
        )
    return app_id, app_secret


def _is_meta_capability_issue(exc: Exception) -> bool:
    message = str(exc).lower()
    markers = (
        "account state missing",
        "requires --page-id",
        "no publishable pages",
        "page_id",
        "page_access_token",
        "target",
    )
    if "meta token exchange response missing access_token" in message:
        return False
    return any(marker in message for marker in markers)


def _raise_capability_error(*, action: str, account_name: str, message: str) -> None:
    raise CliOperationError(
        category="capability_error",
        platform="facebook",
        action=action,
        account_name=account_name,
        retryable=False,
        next_action="check the request payload and Facebook Page permissions, then rerun the command",
        message=message,
    )


def _raise_schedule_error(*, action: str, account_name: str, message: str) -> None:
    raise CliOperationError(
        category="schedule_error",
        platform="facebook",
        action=action,
        account_name=account_name,
        retryable=False,
        next_action="rerun without --schedule; the CLI scheduler manages delayed Facebook posts",
        message=message,
    )


async def login_facebook_account(request: FacebookLoginRequest) -> dict:
    app_id, app_secret = _resolve_meta_app_credentials(
        platform="facebook",
        action="login",
        account_name=request.account_name,
    )
    account_file = resolve_account_file("facebook", request.account_name)
    login_url = build_login_url(
        app_id=app_id,
        redirect_uri=META_CALLBACK_URL,
        scopes=FACEBOOK_LOGIN_SCOPES,
        state=f"facebook:{request.account_name}",
    )
    announce_login_url_and_try_open(login_url)

    try:
        code = wait_for_auth_code(
            host=META_CALLBACK_HOST,
            port=META_CALLBACK_PORT,
            path=META_CALLBACK_PATH,
        )
        token_payload = exchange_code_for_token(
            app_id=app_id,
            app_secret=app_secret,
            redirect_uri=META_CALLBACK_URL,
            code=code,
        )
        user_access_token = str(token_payload.get("access_token") or "").strip()
        if not user_access_token:
            raise RuntimeError("meta token exchange response missing access_token")

        pages = fetch_facebook_pages(user_access_token)
        selected_page = choose_facebook_page(pages, page_id=request.page_id)
        payload = build_facebook_account_state(
            account_name=request.account_name,
            user_access_token=user_access_token,
            page_id=str(selected_page.get("id") or ""),
            page_access_token=str(selected_page.get("access_token") or ""),
            page_name=str(selected_page.get("name") or ""),
            expires_in=token_payload.get("expires_in"),
            granted_scopes=list(FACEBOOK_LOGIN_SCOPES),
        )
        validate_facebook_account_state(payload)
        save_account_state(account_file, payload)
    except CliOperationError:
        raise
    except Exception as exc:
        category = "capability_error" if _is_meta_capability_issue(exc) else "auth_error"
        raise CliOperationError(
            category=category,
            platform="facebook",
            action="login",
            account_name=request.account_name,
            retryable=category == "auth_error",
            next_action=f"rerun sau facebook login --account {request.account_name}",
            message=str(exc),
        ) from exc
    return {
        "success": True,
        "message": "Facebook login completed",
        "account_file": str(account_file),
    }


def _load_facebook_account_state(account_name: str) -> dict:
    account_file = resolve_account_file("facebook", account_name)
    payload = load_account_state(account_file)
    validate_facebook_account_state(payload)

    pages = fetch_facebook_pages(str(payload.get("user_access_token")))
    selected_page = choose_facebook_page(pages, page_id=str(payload.get("page_id")))
    page_access_token = str(selected_page.get("access_token") or "").strip()
    if not page_access_token:
        raise RuntimeError("facebook account state missing page_access_token target")
    if page_access_token != str(payload.get("page_access_token")):
        raise RuntimeError("facebook account target mismatch between saved page_access_token and current token")
    return payload


async def check_facebook_account(account_name: str) -> bool:
    account_file = resolve_account_file("facebook", account_name)
    if not account_file.exists():
        return False

    try:
        _load_facebook_account_state(account_name)
    except CliOperationError:
        raise
    except Exception as exc:
        category = "capability_error" if _is_meta_capability_issue(exc) else "auth_error"
        raise CliOperationError(
            category=category,
            platform="facebook",
            action="check",
            account_name=account_name,
            retryable=category == "auth_error",
            next_action=f"rerun sau facebook login --account {account_name}",
            message=str(exc),
        ) from exc
    return True


def _normalize_upload_prereq_error(action: str, account_name: str, exc: Exception) -> None:
    if isinstance(exc, CliOperationError):
        raise exc

    category = "capability_error" if _is_meta_capability_issue(exc) else "auth_error"
    raise CliOperationError(
        category=category,
        platform="facebook",
        action=action,
        account_name=account_name,
        retryable=category == "auth_error",
        next_action=f"rerun sau facebook login --account {account_name}",
        message=str(exc),
    ) from exc


def _ensure_media_exists(account_name: str, action: str, media_files: list[Path]) -> None:
    for media_file in media_files:
        if not media_file.exists():
            raise CliOperationError(
                category="publish_error",
                platform="facebook",
                action=action,
                account_name=account_name,
                retryable=False,
                next_action="check the media file path and rerun the command",
                message=f"media file does not exist: {media_file}",
            )


def should_use_facebook_native_schedule(request) -> bool:
    # Phase 2 policy is CLI-managed scheduling only.
    return False


def _ensure_immediate_publish_only(action: str, account_name: str, publish_date: datetime | int) -> None:
    if publish_date != 0:
        _raise_schedule_error(
            action=action,
            account_name=account_name,
            message="Facebook adapter only supports immediate publish_date=0.",
        )


def _build_file_url(media_file: Path) -> str:
    return media_file.resolve().as_uri()


def _publish_facebook_multi_photo_post(
    *,
    page_id: str,
    page_access_token: str,
    media_ids: list[str],
    caption: str,
) -> dict:
    payload = {
        f"attached_media[{index}]": json.dumps({"media_fbid": media_id}, separators=(",", ":"))
        for index, media_id in enumerate(media_ids)
    }
    if caption:
        payload["message"] = caption

    response = requests.post(
        f"{META_GRAPH_API_BASE}/{page_id}/feed",
        data={**payload, "access_token": page_access_token},
        timeout=30,
    )
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict):
        raise RuntimeError("facebook feed publish response must be a JSON object")
    post_id = str(body.get("id") or "").strip()
    if not post_id:
        raise RuntimeError("facebook feed publish response missing required field 'id'")
    return body


def _stage_facebook_photo_uploads(
    *,
    page_id: str,
    page_access_token: str,
    payloads: list[dict],
) -> list[str]:
    media_ids: list[str] = []
    for payload in payloads:
        staged = publish_facebook_photo(
            page_id=page_id,
            page_access_token=page_access_token,
            payload={"url": payload["url"], "published": False},
        )
        media_id = str(staged.get("id") or "").strip()
        if not media_id:
            raise RuntimeError("facebook staged photo publish response missing required field 'id'")
        media_ids.append(media_id)
    return media_ids


async def upload_facebook_video(request: FacebookVideoUploadRequest) -> dict:
    _ensure_immediate_publish_only("upload-video", request.account_name, request.publish_date)

    try:
        payload = _load_facebook_account_state(request.account_name)
    except Exception as exc:
        _normalize_upload_prereq_error("upload-video", request.account_name, exc)

    _ensure_media_exists(request.account_name, "upload-video", [request.video_file])

    page_id, page_access_token = get_facebook_publish_target(payload)
    description = build_facebook_caption(request.title, request.description, request.tags)
    video_payload = {"file_url": _build_file_url(request.video_file)}
    if description:
        video_payload["description"] = description
    return publish_facebook_video(
        page_id=page_id,
        page_access_token=page_access_token,
        payload=video_payload,
    )


async def upload_facebook_note(request: FacebookNoteUploadRequest) -> dict:
    _ensure_immediate_publish_only("upload-note", request.account_name, request.publish_date)

    try:
        payload = _load_facebook_account_state(request.account_name)
    except Exception as exc:
        _normalize_upload_prereq_error("upload-note", request.account_name, exc)

    if len(request.image_files) == 0:
        _raise_capability_error(
            action="upload-note",
            account_name=request.account_name,
            message="At least one image is required for Facebook note uploads.",
        )

    _ensure_media_exists(request.account_name, "upload-note", request.image_files)
    page_id, page_access_token = get_facebook_publish_target(payload)
    photo_payloads = build_facebook_photo_payloads(
        request,
        image_urls=[_build_file_url(image_file) for image_file in request.image_files],
    )
    if len(photo_payloads) == 1:
        return publish_facebook_photo(
            page_id=page_id,
            page_access_token=page_access_token,
            payload=photo_payloads[0],
        )

    media_ids = _stage_facebook_photo_uploads(
        page_id=page_id,
        page_access_token=page_access_token,
        payloads=photo_payloads,
    )
    return _publish_facebook_multi_photo_post(
        page_id=page_id,
        page_access_token=page_access_token,
        media_ids=media_ids,
        caption=build_facebook_caption(request.title, request.note, request.tags),
    )
