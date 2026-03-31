from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Iterable

from conf import (
    META_APP_ID,
    META_APP_SECRET,
    META_CALLBACK_HOST,
    META_CALLBACK_PATH,
    META_CALLBACK_PORT,
    META_CALLBACK_URL,
)
from uploader.meta_api.auth import FACEBOOK_LOGIN_SCOPES, announce_login_url_and_try_open, build_login_url, wait_for_auth_code
from uploader.meta_api.client import exchange_code_for_token, fetch_facebook_pages
from uploader.meta_api.runtime import (
    build_facebook_account_state,
    choose_facebook_page,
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
    is_multi_image = len(image_urls) > 1
    payloads: list[dict] = []

    for image_url in image_urls:
        payload = {"url": image_url}
        if is_multi_image:
            payload["published"] = False
        elif caption:
            payload["caption"] = caption
        payloads.append(payload)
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
        next_action="wait for Meta media staging implementation",
        message=message,
    )


def _raise_schedule_error(*, action: str, account_name: str, message: str) -> None:
    raise CliOperationError(
        category="schedule_error",
        platform="facebook",
        action=action,
        account_name=account_name,
        retryable=False,
        next_action="rerun without --schedule or use scheduler fallback once available",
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
    publish_date = getattr(request, "publish_date", 0)
    if not isinstance(publish_date, datetime):
        return False
    return hasattr(request, "video_file") and not hasattr(request, "image_files")


async def upload_facebook_video(request: FacebookVideoUploadRequest) -> Path:
    try:
        _load_facebook_account_state(request.account_name)
    except Exception as exc:
        _normalize_upload_prereq_error("upload-video", request.account_name, exc)

    _ensure_media_exists(request.account_name, "upload-video", [request.video_file])

    if request.publish_date:
        if should_use_facebook_native_schedule(request):
            _raise_capability_error(
                action="upload-video",
                account_name=request.account_name,
                message="Facebook native scheduled video publishing is not implemented yet.",
            )
        _raise_schedule_error(
            action="upload-video",
            account_name=request.account_name,
            message="Facebook scheduling is only supported for video requests with native scheduling.",
        )

    _raise_capability_error(
        action="upload-video",
        account_name=request.account_name,
        message="Facebook video upload from local files is not implemented.",
    )


async def upload_facebook_note(request: FacebookNoteUploadRequest) -> Path:
    if request.publish_date:
        _raise_schedule_error(
            action="upload-note",
            account_name=request.account_name,
            message="Facebook scheduling is not supported for note uploads.",
        )

    try:
        _load_facebook_account_state(request.account_name)
    except Exception as exc:
        _normalize_upload_prereq_error("upload-note", request.account_name, exc)

    if len(request.image_files) == 0:
        _raise_capability_error(
            action="upload-note",
            account_name=request.account_name,
            message="At least one image is required for Facebook note uploads.",
        )

    _ensure_media_exists(request.account_name, "upload-note", request.image_files)
    _raise_capability_error(
        action="upload-note",
        account_name=request.account_name,
        message="Facebook photo upload from local files is not implemented.",
    )
