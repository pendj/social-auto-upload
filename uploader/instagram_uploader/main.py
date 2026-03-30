from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from conf import (
    BASE_DIR,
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

if TYPE_CHECKING:
    from datetime import datetime

    from sau_cli import InstagramNoteUploadRequest, InstagramVideoUploadRequest


def _build_cli_error(
    *,
    category: str,
    action: str,
    account_name: str,
    retryable: bool,
    next_action: str,
    message: str,
) -> Exception:
    import sau_cli

    return sau_cli.CliOperationError(
        category=category,
        platform="instagram",
        action=action,
        account_name=account_name,
        retryable=retryable,
        next_action=next_action,
        message=message,
    )


def _resolve_account_file(account_name: str) -> Path:
    account_file = Path(BASE_DIR) / "cookies" / f"instagram_{account_name}.json"
    account_file.parent.mkdir(parents=True, exist_ok=True)
    return account_file


def _resolve_meta_app_credentials(account_name: str, action: str) -> tuple[str, str]:
    app_id = META_APP_ID.strip()
    app_secret = META_APP_SECRET.strip()
    if not app_id or not app_secret:
        raise _build_cli_error(
            category="auth_error",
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
        "instagram_user_id",
        "business or creator",
        "target mismatch",
        "target",
    )
    if "meta token exchange response missing access_token" in message:
        return False
    return any(marker in message for marker in markers)


def _load_and_validate_instagram_state(account_name: str, action: str) -> dict:
    account_file = _resolve_account_file(account_name)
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


def _ensure_supported_publish_date(account_name: str, action: str, publish_date: "datetime | int") -> None:
    if publish_date == 0:
        return
    raise _build_cli_error(
        category="schedule_error",
        action=action,
        account_name=account_name,
        retryable=False,
        next_action=f"rerun sau instagram {action} --account {account_name} without --schedule",
        message="Instagram managed scheduling is not available until the scheduler task is implemented",
    )


def _ensure_media_exists(account_name: str, action: str, media_files: list[Path]) -> None:
    for media_file in media_files:
        if not media_file.exists():
            raise _build_cli_error(
                category="publish_error",
                action=action,
                account_name=account_name,
                retryable=False,
                next_action="check the media file path and rerun the command",
                message=f"media file does not exist: {media_file}",
            )


def _raise_missing_staging_support(account_name: str, action: str) -> None:
    raise _build_cli_error(
        category="capability_error",
        action=action,
        account_name=account_name,
        retryable=False,
        next_action="add a public media staging step before using Instagram publish commands",
        message=(
            "Instagram publishing requires publicly accessible media URLs, "
            "but this repository does not yet provide a staging/hosting path for local files"
        ),
    )


def build_instagram_caption(title: str, note: str, tags: list[str]) -> str:
    parts = [title.strip()]
    if note.strip():
        parts.append(note.strip())
    if tags:
        parts.append(" ".join(f"#{tag}" for tag in tags))
    return "\n\n".join(part for part in parts if part)


def build_instagram_note_request(request: "InstagramNoteUploadRequest", image_urls: list[str]) -> dict:
    caption = build_instagram_caption(request.title, request.note, request.tags)
    if len(image_urls) == 1:
        return {"image_url": image_urls[0], "caption": caption}
    return {
        "media_type": "CAROUSEL",
        "children": image_urls,
        "caption": caption,
    }


async def login_instagram_account(account_name: str) -> dict:
    app_id, app_secret = _resolve_meta_app_credentials(account_name, "login")
    account_file = _resolve_account_file(account_name)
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
    except Exception as exc:
        import sau_cli

        if isinstance(exc, sau_cli.CliOperationError):
            raise
        category = "capability_error" if _is_meta_capability_issue(exc) else "auth_error"
        raise _build_cli_error(
            category=category,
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
    account_file = _resolve_account_file(account_name)
    if not account_file.exists():
        return False

    try:
        _load_and_validate_instagram_state(account_name, "check")
    except Exception as exc:
        import sau_cli

        if isinstance(exc, sau_cli.CliOperationError):
            raise
        category = "capability_error" if _is_meta_capability_issue(exc) else "auth_error"
        raise _build_cli_error(
            category=category,
            action="check",
            account_name=account_name,
            retryable=category == "auth_error",
            next_action=f"rerun sau instagram login --account {account_name}",
            message=str(exc),
        ) from exc
    return True


async def upload_instagram_video(request: "InstagramVideoUploadRequest") -> Path:
    _ensure_supported_publish_date(request.account_name, "upload-video", request.publish_date)

    try:
        _load_and_validate_instagram_state(request.account_name, "upload-video")
    except Exception as exc:
        import sau_cli

        if isinstance(exc, sau_cli.CliOperationError):
            raise
        category = "capability_error" if _is_meta_capability_issue(exc) else "auth_error"
        raise _build_cli_error(
            category=category,
            action="upload-video",
            account_name=request.account_name,
            retryable=category == "auth_error",
            next_action=f"rerun sau instagram login --account {request.account_name}",
            message=str(exc),
        ) from exc

    _ensure_media_exists(request.account_name, "upload-video", [request.video_file])
    _raise_missing_staging_support(request.account_name, "upload-video")


async def upload_instagram_note(request: "InstagramNoteUploadRequest") -> Path:
    _ensure_supported_publish_date(request.account_name, "upload-note", request.publish_date)

    try:
        _load_and_validate_instagram_state(request.account_name, "upload-note")
    except Exception as exc:
        import sau_cli

        if isinstance(exc, sau_cli.CliOperationError):
            raise
        category = "capability_error" if _is_meta_capability_issue(exc) else "auth_error"
        raise _build_cli_error(
            category=category,
            action="upload-note",
            account_name=request.account_name,
            retryable=category == "auth_error",
            next_action=f"rerun sau instagram login --account {request.account_name}",
            message=str(exc),
        ) from exc

    _ensure_media_exists(request.account_name, "upload-note", request.image_files)
    _raise_missing_staging_support(request.account_name, "upload-note")
