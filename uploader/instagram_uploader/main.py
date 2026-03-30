from __future__ import annotations

from pathlib import Path
from typing import Iterable

from conf import (
    META_APP_ID,
    META_APP_SECRET,
    META_CALLBACK_HOST,
    META_CALLBACK_PATH,
    META_CALLBACK_PORT,
    META_CALLBACK_URL,
)
from uploader.meta_api.auth import (
    INSTAGRAM_LOGIN_SCOPES,
    announce_login_url_and_try_open,
    build_login_url,
    wait_for_auth_code,
)
from uploader.meta_api.client import exchange_code_for_token, fetch_instagram_profile
from uploader.meta_api.runtime import (
    build_instagram_account_state,
    load_account_state,
    save_account_state,
    validate_instagram_account_state,
)


def _import_cli_error():
    # Lazy import to avoid circular dependency with sau_cli dispatch wiring.
    from sau_cli import CliOperationError

    return CliOperationError


def _normalized_tags(tags: Iterable[str]) -> list[str]:
    cleaned: list[str] = []
    for tag in tags:
        stripped = str(tag).strip().lstrip("#")
        if stripped:
            cleaned.append(stripped)
    return cleaned


def build_instagram_caption(title: str, body: str | None, tags: list[str] | None) -> str:
    parts: list[str] = []
    if title:
        parts.append(title.strip())
    if body:
        body_clean = body.strip()
        if body_clean:
            parts.append(body_clean)
    normalized_tags = _normalized_tags(tags or [])
    if normalized_tags:
        parts.append(" ".join(f"#{tag}" for tag in normalized_tags))
    return "\n\n".join(parts)


def validate_carousel_items(image_paths: list[Path]) -> list[Path]:
    if len(image_paths) < 2 or len(image_paths) > 10:
        raise ValueError("Instagram carousel requires between 2 and 10 images")
    return image_paths


def _raise_capability_error(*, action: str, account_name: str, message: str) -> None:
    CliOperationError = _import_cli_error()
    raise CliOperationError(
        category="capability_error",
        platform="instagram",
        action=action,
        account_name=account_name,
        retryable=False,
        next_action="wait for media staging implementation",
        message=message,
    )


def _raise_schedule_error(*, action: str, account_name: str, message: str) -> None:
    CliOperationError = _import_cli_error()
    raise CliOperationError(
        category="schedule_error",
        platform="instagram",
        action=action,
        account_name=account_name,
        retryable=False,
        next_action="rerun after scheduler support lands",
        message=message,
    )


def _resolve_meta_app_credentials(*, platform: str, action: str, account_name: str) -> tuple[str, str]:
    CliOperationError = _import_cli_error()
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
        "instagram_user_id",
        "target",
    )
    if "meta token exchange response missing access_token" in message:
        return False
    return any(marker in message for marker in markers)


async def login_instagram_account(account_name: str) -> dict:
    CliOperationError = _import_cli_error()
    app_id, app_secret = _resolve_meta_app_credentials(
        platform="instagram",
        action="login",
        account_name=account_name,
    )
    from sau_cli import resolve_account_file  # lazy to avoid circular

    account_file = resolve_account_file("instagram", account_name)
    login_url = build_login_url(
        app_id=app_id,
        redirect_uri=META_CALLBACK_URL,
        scopes=INSTAGRAM_LOGIN_SCOPES,
        state=f"instagram:{account_name}",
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
        access_token = str(token_payload.get("access_token") or "").strip()
        if not access_token:
            raise RuntimeError("meta token exchange response missing access_token")

        profile = fetch_instagram_profile(access_token)
        account_payload = build_instagram_account_state(
            account_name=account_name,
            access_token=access_token,
            instagram_user_id=str(profile.get("user_id") or ""),
            account_type=str(profile.get("account_type") or ""),
            instagram_username=str(profile.get("username") or ""),
            expires_in=token_payload.get("expires_in"),
            granted_scopes=list(INSTAGRAM_LOGIN_SCOPES),
        )
        validate_instagram_account_state(account_payload)
        save_account_state(account_file, account_payload)
    except CliOperationError:
        raise
    except Exception as exc:
        category = "capability_error" if _is_meta_capability_issue(exc) else "auth_error"
        raise CliOperationError(
            category=category,
            platform="instagram",
            action="login",
            account_name=account_name,
            retryable=category == "auth_error",
            next_action=f"rerun sau instagram login --account {account_name}",
            message=str(exc),
        ) from exc

    return {
        "success": True,
        "message": "Instagram login completed",
        "account_file": str(account_file),
    }


async def check_instagram_account(account_name: str) -> bool:
    CliOperationError = _import_cli_error()
    from sau_cli import resolve_account_file  # lazy import

    account_file = resolve_account_file("instagram", account_name)
    if not account_file.exists():
        return False

    try:
        payload = load_account_state(account_file)
        validate_instagram_account_state(payload)
        profile = fetch_instagram_profile(str(payload.get("access_token")))
        remote_user_id = str(profile.get("user_id") or "")
        if not remote_user_id:
            raise RuntimeError("instagram account state missing instagram_user_id target")
        if remote_user_id != str(payload.get("instagram_user_id")):
            raise RuntimeError(
                "instagram account target mismatch between saved instagram_user_id and current token"
            )
    except CliOperationError:
        raise
    except Exception as exc:
        category = "capability_error" if _is_meta_capability_issue(exc) else "auth_error"
        raise CliOperationError(
            category=category,
            platform="instagram",
            action="check",
            account_name=account_name,
            retryable=category == "auth_error",
            next_action=f"rerun sau instagram login --account {account_name}",
            message=str(exc),
        ) from exc
    return True


def _load_instagram_account_state(account_name: str) -> dict:
    from sau_cli import resolve_account_file  # lazy import

    account_file = resolve_account_file("instagram", account_name)
    payload = load_account_state(account_file)
    validate_instagram_account_state(payload)
    profile = fetch_instagram_profile(str(payload.get("access_token")))
    remote_user_id = str(profile.get("user_id") or "")
    if not remote_user_id:
        raise RuntimeError("instagram account state missing instagram_user_id target")
    if remote_user_id != str(payload.get("instagram_user_id")):
        raise RuntimeError(
            "instagram account target mismatch between saved instagram_user_id and current token"
        )
    return payload


def _normalize_upload_prereq_error(action: str, account_name: str, exc: Exception) -> None:
    CliOperationError = _import_cli_error()
    if isinstance(exc, CliOperationError):
        raise exc

    category = "capability_error" if _is_meta_capability_issue(exc) else "auth_error"
    raise CliOperationError(
        category=category,
        platform="instagram",
        action=action,
        account_name=account_name,
        retryable=category == "auth_error",
        next_action=f"rerun sau instagram login --account {account_name}",
        message=str(exc),
    ) from exc


def _ensure_media_exists(account_name: str, action: str, media_files: list[Path]) -> None:
    CliOperationError = _import_cli_error()
    for media_file in media_files:
        if not media_file.exists():
            raise CliOperationError(
                category="publish_error",
                platform="instagram",
                action=action,
                account_name=account_name,
                retryable=False,
                next_action="check the media file path and rerun the command",
                message=f"media file does not exist: {media_file}",
            )


def build_instagram_note_request(request, image_urls: list[str]) -> dict:
    if not image_urls:
        raise ValueError("Instagram note request requires at least one image URL")

    caption = build_instagram_caption(request.title, request.note, request.tags)
    if len(image_urls) > 1:
        validate_carousel_items([Path(url) for url in image_urls])  # len check only
        return {
            "media_type": "CAROUSEL",
            "children": image_urls,
            "caption": caption,
        }
    return {"image_url": image_urls[0], "caption": caption}


async def upload_instagram_video(request) -> Path:
    if request.publish_date:
        _raise_schedule_error(
            action="upload-video",
            account_name=request.account_name,
            message="Instagram scheduling is not available yet.",
        )

    try:
        _load_instagram_account_state(request.account_name)
    except Exception as exc:
        _normalize_upload_prereq_error("upload-video", request.account_name, exc)

    _ensure_media_exists(request.account_name, "upload-video", [request.video_file])
    _raise_capability_error(
        action="upload-video",
        account_name=request.account_name,
        message="Instagram video upload from local files is not implemented.",
    )


async def upload_instagram_note(request) -> Path:
    if request.publish_date:
        _raise_schedule_error(
            action="upload-note",
            account_name=request.account_name,
            message="Instagram scheduling is not available yet.",
        )

    try:
        _load_instagram_account_state(request.account_name)
    except Exception as exc:
        _normalize_upload_prereq_error("upload-note", request.account_name, exc)

    if len(request.image_files) == 0:
        _raise_capability_error(
            action="upload-note",
            account_name=request.account_name,
            message="At least one image is required for Instagram notes.",
        )
    if len(request.image_files) > 1:
        validate_carousel_items(request.image_files)
    _ensure_media_exists(request.account_name, "upload-note", request.image_files)
    _raise_capability_error(
        action="upload-note",
        account_name=request.account_name,
        message="Instagram photo upload from local files is not implemented.",
    )
