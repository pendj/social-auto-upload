from __future__ import annotations

import conf as runtime_conf
from pathlib import Path
from typing import Iterable

from uploader.meta_api.auth import (
    INSTAGRAM_LOGIN_SCOPES,
    announce_login_url_and_try_open,
    build_login_url,
    wait_for_auth_code,
)
from uploader.meta_api.client import (
    create_instagram_media_container,
    exchange_code_for_token,
    fetch_instagram_profile,
    publish_instagram_media,
)
from uploader.meta_api.runtime import (
    build_instagram_account_state,
    load_account_state,
    save_account_state,
    validate_instagram_account_state,
)
from uploader.overseas_common import (
    CliOperationError,
    InstagramNoteUploadRequest,
    InstagramVideoUploadRequest,
    resolve_account_file,
)

META_APP_ID = str(getattr(runtime_conf, "META_APP_ID", ""))
META_APP_SECRET = str(getattr(runtime_conf, "META_APP_SECRET", ""))
META_CALLBACK_HOST = str(getattr(runtime_conf, "META_CALLBACK_HOST", "127.0.0.1"))
META_CALLBACK_PORT = int(getattr(runtime_conf, "META_CALLBACK_PORT", 18080))
META_CALLBACK_PATH = str(getattr(runtime_conf, "META_CALLBACK_PATH", "/meta/callback"))
META_CALLBACK_URL = str(
    getattr(
        runtime_conf,
        "META_CALLBACK_URL",
        f"http://{META_CALLBACK_HOST}:{META_CALLBACK_PORT}{META_CALLBACK_PATH}",
    )
)
_raw_instagram_media_public_url_map = getattr(runtime_conf, "INSTAGRAM_MEDIA_PUBLIC_URL_MAP", {})
INSTAGRAM_MEDIA_PUBLIC_URL_MAP = (
    dict(_raw_instagram_media_public_url_map)
    if isinstance(_raw_instagram_media_public_url_map, dict)
    else {}
)


def _normalized_tags(tags: Iterable[str]) -> list[str]:
    cleaned: list[str] = []
    for tag in tags:
        stripped = str(tag).strip().lstrip("#")
        if stripped:
            cleaned.append(stripped)
    return cleaned


def build_instagram_caption(title: str, body: str | None, tags: list[str] | None) -> str:
    parts: list[str] = []
    title_clean = title.strip()
    if title_clean:
        parts.append(title_clean)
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
    raise CliOperationError(
        category="capability_error",
        platform="instagram",
        action=action,
        account_name=account_name,
        retryable=False,
        next_action="set INSTAGRAM_MEDIA_PUBLIC_URL_MAP in conf.py and rerun the command",
        message=message,
    )


def _raise_schedule_error(*, action: str, account_name: str, message: str) -> None:
    raise CliOperationError(
        category="schedule_error",
        platform="instagram",
        action=action,
        account_name=account_name,
        retryable=False,
        next_action="rerun without --schedule; the CLI scheduler manages delayed Instagram posts",
        message=message,
    )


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
        "instagram_user_id",
        "target",
    )
    if "meta token exchange response missing access_token" in message:
        return False
    return any(marker in message for marker in markers)


def _is_meta_auth_issue(exc: Exception) -> bool:
    message = str(exc).lower()
    markers = (
        "access token",
        "oauth",
        "permission",
        "permissions",
        "expired",
        "invalid token",
        "session",
        "authorization",
    )
    return any(marker in message for marker in markers)


async def login_instagram_account(account_name: str) -> dict:
    app_id, app_secret = _resolve_meta_app_credentials(
        platform="instagram",
        action="login",
        account_name=account_name,
    )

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


def _normalize_upload_publish_error(action: str, account_name: str, exc: Exception) -> None:
    if isinstance(exc, CliOperationError):
        raise exc

    if _is_meta_capability_issue(exc):
        category = "capability_error"
        next_action = f"rerun sau instagram login --account {account_name}"
    elif _is_meta_auth_issue(exc):
        category = "auth_error"
        next_action = f"rerun sau instagram login --account {account_name}"
    else:
        category = "publish_error"
        next_action = f"rerun sau instagram {action} --account {account_name}"

    raise CliOperationError(
        category=category,
        platform="instagram",
        action=action,
        account_name=account_name,
        retryable=category != "capability_error",
        next_action=next_action,
        message=str(exc),
    ) from exc


def _ensure_media_exists(account_name: str, action: str, media_files: list[Path]) -> None:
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


def _ensure_immediate_publish_only(action: str, account_name: str, publish_date: object) -> None:
    if publish_date != 0:
        _raise_schedule_error(
            action=action,
            account_name=account_name,
            message="Instagram adapter only supports immediate publish_date=0.",
        )


def _resolve_instagram_public_media_url(*, action: str, account_name: str, media_file: Path) -> str:
    media_map = INSTAGRAM_MEDIA_PUBLIC_URL_MAP
    resolved_file = media_file.resolve()

    if not isinstance(media_map, dict) or not media_map:
        _raise_capability_error(
            action=action,
            account_name=account_name,
            message=(
                "Instagram publish requires INSTAGRAM_MEDIA_PUBLIC_URL_MAP to map local files "
                "to public URLs."
            ),
        )

    for candidate in (str(resolved_file), str(media_file)):
        media_url = str(media_map.get(candidate) or "").strip()
        if media_url:
            return media_url

    _raise_capability_error(
        action=action,
        account_name=account_name,
        message=(
            "Instagram publish requires an INSTAGRAM_MEDIA_PUBLIC_URL_MAP entry for "
            f"{resolved_file}."
        ),
    )


def build_instagram_note_request(request: InstagramNoteUploadRequest, image_urls: list[str]) -> dict:
    if len(image_urls) != 1:
        raise ValueError("Instagram single-image request requires exactly one image URL")

    return {
        "image_url": image_urls[0],
        "caption": build_instagram_caption(request.title, request.note, request.tags),
    }


def build_instagram_carousel_request(
    request: InstagramNoteUploadRequest,
    child_container_ids: list[str],
) -> dict:
    validate_carousel_items([Path(container_id) for container_id in child_container_ids])
    return {
        "media_type": "CAROUSEL",
        "children": child_container_ids,
        "caption": build_instagram_caption(request.title, request.note, request.tags),
    }


def build_instagram_video_request(request: InstagramVideoUploadRequest, video_url: str) -> dict:
    if not video_url:
        raise ValueError("Instagram video request requires a video URL")

    return {
        "media_type": "REELS",
        "video_url": video_url,
        "caption": build_instagram_caption(request.title, request.description, request.tags),
    }


async def upload_instagram_video(request: InstagramVideoUploadRequest) -> dict:
    _ensure_immediate_publish_only("upload-video", request.account_name, request.publish_date)

    try:
        account_state = _load_instagram_account_state(request.account_name)
    except Exception as exc:
        _normalize_upload_prereq_error("upload-video", request.account_name, exc)

    _ensure_media_exists(request.account_name, "upload-video", [request.video_file])
    try:
        video_url = _resolve_instagram_public_media_url(
            action="upload-video",
            account_name=request.account_name,
            media_file=request.video_file,
        )
        instagram_user_id = str(account_state.get("instagram_user_id") or "")
        access_token = str(account_state.get("access_token") or "")
        container = create_instagram_media_container(
            instagram_user_id=instagram_user_id,
            access_token=access_token,
            payload=build_instagram_video_request(request, video_url),
        )
        return publish_instagram_media(
            instagram_user_id=instagram_user_id,
            access_token=access_token,
            creation_id=str(container["id"]),
        )
    except Exception as exc:
        _normalize_upload_publish_error("upload-video", request.account_name, exc)


async def upload_instagram_note(request: InstagramNoteUploadRequest) -> dict:
    _ensure_immediate_publish_only("upload-note", request.account_name, request.publish_date)

    try:
        account_state = _load_instagram_account_state(request.account_name)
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

    try:
        instagram_user_id = str(account_state.get("instagram_user_id") or "")
        access_token = str(account_state.get("access_token") or "")
        image_urls = [
            _resolve_instagram_public_media_url(
                action="upload-note",
                account_name=request.account_name,
                media_file=image_file,
            )
            for image_file in request.image_files
        ]

        if len(image_urls) == 1:
            container = create_instagram_media_container(
                instagram_user_id=instagram_user_id,
                access_token=access_token,
                payload=build_instagram_note_request(request, image_urls),
            )
            return publish_instagram_media(
                instagram_user_id=instagram_user_id,
                access_token=access_token,
                creation_id=str(container["id"]),
            )

        child_container_ids: list[str] = []
        for image_url in image_urls:
            child = create_instagram_media_container(
                instagram_user_id=instagram_user_id,
                access_token=access_token,
                payload={
                    "image_url": image_url,
                    "is_carousel_item": True,
                },
            )
            child_container_ids.append(str(child["id"]))

        carousel_container = create_instagram_media_container(
            instagram_user_id=instagram_user_id,
            access_token=access_token,
            payload=build_instagram_carousel_request(request, child_container_ids),
        )
        return publish_instagram_media(
            instagram_user_id=instagram_user_id,
            access_token=access_token,
            creation_id=str(carousel_container["id"]),
        )
    except Exception as exc:
        _normalize_upload_publish_error("upload-note", request.account_name, exc)
