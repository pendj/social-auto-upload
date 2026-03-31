from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, tzinfo, timezone
from pathlib import Path
from typing import Iterable, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from conf import (
    META_APP_ID,
    META_APP_SECRET,
    META_CALLBACK_HOST,
    META_CALLBACK_PATH,
    META_CALLBACK_PORT,
    META_CALLBACK_URL,
)
from uploader.bilibili_uploader.runtime import run_biliup_command
from uploader.douyin_uploader.main import (
    DOUYIN_PUBLISH_STRATEGY_IMMEDIATE,
    DOUYIN_PUBLISH_STRATEGY_SCHEDULED,
    DouYinNote,
    DouYinVideo,
    cookie_auth as douyin_cookie_auth,
    douyin_setup,
)
from uploader.ks_uploader.main import (
    KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE,
    KUAISHOU_PUBLISH_STRATEGY_SCHEDULED,
    KSNote,
    KSVideo,
    cookie_auth as kuaishou_cookie_auth,
    ks_setup,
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
from uploader.overseas_common import (
    CliOperationError,
    InstagramNoteUploadRequest,
    InstagramVideoUploadRequest,
    XImagePostRequest,
    XTextPostRequest,
    XVideoPostRequest,
    resolve_account_file,
    resolve_runtime_home,
)
from uploader.publish_scheduler.store import create_job, initialize_db
from uploader.xiaohongshu_uploader.main import (
    XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE,
    XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED,
    XiaoHongShuNote,
    XiaoHongShuVideo,
    cookie_auth as xiaohongshu_cookie_auth,
    xiaohongshu_setup,
)

SCHEDULE_FORMAT = "%Y-%m-%d %H:%M"


@dataclass(slots=True)
class DouyinVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int
    thumbnail_file: Path | None = None
    product_link: str = ""
    product_title: str = ""
    publish_strategy: str = DOUYIN_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True


@dataclass(slots=True)
class DouyinNoteUploadRequest:
    account_name: str
    image_files: list[Path]
    title: str
    note: str
    tags: list[str]
    publish_date: datetime | int
    publish_strategy: str = DOUYIN_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True


@dataclass(slots=True)
class KuaishouVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int
    thumbnail_file: Path | None = None
    publish_strategy: str = KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True


@dataclass(slots=True)
class KuaishouNoteUploadRequest:
    account_name: str
    image_files: list[Path]
    title: str
    note: str
    tags: list[str]
    publish_date: datetime | int
    publish_strategy: str = KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True


@dataclass(slots=True)
class XiaohongshuVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int
    thumbnail_file: Path | None = None
    publish_strategy: str = XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True


@dataclass(slots=True)
class XiaohongshuNoteUploadRequest:
    account_name: str
    image_files: list[Path]
    title: str
    note: str
    tags: list[str]
    publish_date: datetime | int
    publish_strategy: str = XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE
    debug: bool = True
    headless: bool = True


@dataclass(slots=True)
class BilibiliVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tid: int
    tags: list[str]
    publish_date: datetime | int


@dataclass(slots=True)
class TiktokVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int
    thumbnail_file: Path | None = None
    debug: bool = True
    headless: bool = True


@dataclass(slots=True)
class FacebookLoginRequest:
    account_name: str
    page_id: str | None = None


@dataclass(slots=True)
class FacebookVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int
    thumbnail_file: Path | None = None


@dataclass(slots=True)
class FacebookNoteUploadRequest:
    account_name: str
    image_files: list[Path]
    title: str
    note: str
    tags: list[str]
    publish_date: datetime | int


def has_interactive_terminal() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()

def resolve_scheduler_db_path() -> Path:
    return resolve_runtime_home() / "publish_scheduler.sqlite3"


def parse_tags(raw_tags: str | None) -> list[str]:
    if not raw_tags:
        return []

    tags: list[str] = []
    for item in raw_tags.split(","):
        cleaned = item.strip().lstrip("#")
        if cleaned:
            tags.append(cleaned)
    return tags


def parse_image_files(raw_files: Iterable[Path]) -> list[Path]:
    return [Path(file) for file in raw_files]


def parse_schedule(raw_schedule: str | None) -> datetime | int:
    if not raw_schedule:
        return 0
    return datetime.strptime(raw_schedule, SCHEDULE_FORMAT)


def _adapter_not_ready_error(
    *,
    platform: str,
    action: str,
    account_name: str,
    message: str,
) -> CliOperationError:
    return CliOperationError(
        category="capability_error",
        platform=platform,
        action=action,
        account_name=account_name,
        retryable=False,
        next_action=f"implement {platform} adapter first",
        message=message,
    )


async def run_scheduled_jobs() -> int:
    from uploader.publish_scheduler.runner import run_due_jobs

    db_path = resolve_scheduler_db_path()
    initialize_db(db_path)
    return await run_due_jobs(db_path)


def _resolve_local_timezone_name() -> str | None:
    env_tz = os.environ.get("TZ", "").strip()
    if env_tz:
        return env_tz

    timezone_file = Path("/etc/timezone")
    if timezone_file.is_file():
        tz_name = timezone_file.read_text(encoding="utf-8").strip()
        if tz_name:
            return tz_name

    localtime_file = Path("/etc/localtime")
    zoneinfo_root = Path("/usr/share/zoneinfo")
    try:
        resolved_localtime = localtime_file.resolve()
    except OSError:
        return None

    if zoneinfo_root in resolved_localtime.parents:
        return str(resolved_localtime.relative_to(zoneinfo_root))
    return None


def _resolve_local_timezone(local_timezone: str | tzinfo | None = None) -> tuple[tzinfo, str]:
    if isinstance(local_timezone, str):
        zone = ZoneInfo(local_timezone)
        return zone, local_timezone
    if isinstance(local_timezone, ZoneInfo):
        return local_timezone, local_timezone.key
    if local_timezone is not None:
        return local_timezone, str(local_timezone)

    current_tz = datetime.now().astimezone().tzinfo or timezone.utc
    if isinstance(current_tz, ZoneInfo):
        return current_tz, current_tz.key

    zone_name = _resolve_local_timezone_name()
    if zone_name:
        try:
            zone = ZoneInfo(zone_name)
            return zone, zone_name
        except ZoneInfoNotFoundError:
            pass

    return current_tz, str(current_tz)


def _attach_zoneinfo_wall_time(raw_schedule: datetime, local_tz: ZoneInfo) -> datetime:
    valid_candidates: list[datetime] = []
    candidate_utc_values: set[datetime] = set()
    for fold in (0, 1):
        candidate = raw_schedule.replace(tzinfo=local_tz, fold=fold)
        candidate_utc = candidate.astimezone(timezone.utc)
        roundtrip = candidate_utc.astimezone(local_tz).replace(tzinfo=None)
        if roundtrip == raw_schedule:
            valid_candidates.append(candidate)
            candidate_utc_values.add(candidate_utc)

    if not valid_candidates:
        raise ValueError(f"scheduled local time does not exist in timezone {local_tz.key}")
    if len(candidate_utc_values) > 1:
        raise ValueError(f"scheduled local time is ambiguous in timezone {local_tz.key}")
    return valid_candidates[0]


def _attach_local_timezone(raw_schedule: datetime, local_tz: tzinfo) -> datetime:
    if raw_schedule.tzinfo is None:
        if isinstance(local_tz, ZoneInfo):
            return _attach_zoneinfo_wall_time(raw_schedule, local_tz)
        return raw_schedule.replace(tzinfo=local_tz)
    return raw_schedule.astimezone(local_tz)


def normalize_schedule_for_storage(
    raw_schedule: datetime,
    local_timezone: str | tzinfo | None = None,
) -> dict:
    local_tz, timezone_name = _resolve_local_timezone(local_timezone)
    scheduled_local = _attach_local_timezone(raw_schedule, local_tz)
    scheduled_utc = scheduled_local.astimezone(timezone.utc)
    return {
        "scheduled_local": scheduled_local.replace(tzinfo=None).isoformat(timespec="seconds"),
        "scheduled_timezone": timezone_name,
        "scheduled_utc": scheduled_utc.isoformat(timespec="seconds"),
    }


def _format_schedule_for_cli(scheduled_local: str) -> str:
    return datetime.fromisoformat(scheduled_local).strftime("%Y-%m-%d %H:%M")


def enqueue_scheduled_job(
    *,
    db_path: Path,
    platform: str,
    account_name: str,
    action: str,
    payload: dict,
    raw_schedule: datetime,
    now: datetime | None = None,
    local_timezone: str | tzinfo | None = None,
) -> dict:
    initialize_db(db_path)
    try:
        schedule_fields = normalize_schedule_for_storage(raw_schedule, local_timezone=local_timezone)
    except ValueError as exc:
        next_action = "choose a local time that exists in the selected timezone and retry"
        if "ambiguous" in str(exc):
            next_action = "choose an unambiguous local time and retry"
        raise CliOperationError(
            category="schedule_error",
            platform=platform,
            action=action,
            account_name=account_name,
            retryable=False,
            next_action=next_action,
            message=str(exc),
        ) from exc
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    scheduled_utc = datetime.fromisoformat(schedule_fields["scheduled_utc"])
    if scheduled_utc <= current_time.astimezone(timezone.utc):
        raise CliOperationError(
            category="schedule_error",
            platform=platform,
            action=action,
            account_name=account_name,
            retryable=False,
            next_action="choose a future schedule time and retry",
            message="scheduled publish time must be in the future",
        )
    job_id = create_job(
        db_path,
        {
            "platform": platform,
            "account_name": account_name,
            "action": action,
            "payload_json": json.dumps(payload, ensure_ascii=False),
            "scheduled_local": schedule_fields["scheduled_local"],
            "scheduled_timezone": schedule_fields["scheduled_timezone"],
            "scheduled_utc": schedule_fields["scheduled_utc"],
        },
    )
    return {"job_id": job_id, **schedule_fields}


def _tiktok_login_guidance(account_name: str) -> str:
    return f"Run sau tiktok login --account {account_name} first"


def _tiktok_login_failure_result(account_name: str, account_file: Path) -> dict:
    return {
        "success": False,
        "message": f"TikTok cookie is missing or expired. {_tiktok_login_guidance(account_name)}",
        "account_file": str(account_file),
    }


def _tiktok_auth_error(*, action: str, account_name: str, message: str) -> CliOperationError:
    return CliOperationError(
        category="auth_error",
        platform="tiktok",
        action=action,
        account_name=account_name,
        retryable=True,
        next_action=_tiktok_login_guidance(account_name),
        message=message,
    )


async def login_tiktok_account(account_name: str, headless: bool = True) -> dict:
    from uploader.tk_uploader.main_chrome import tiktok_setup as adapter_tiktok_setup

    account_file = resolve_account_file("tiktok", account_name)
    try:
        is_ready = await adapter_tiktok_setup(str(account_file), handle=True, headless=headless)
    except Exception:
        return _tiktok_login_failure_result(account_name, account_file)

    if not is_ready:
        return _tiktok_login_failure_result(account_name, account_file)

    try:
        is_valid = await check_tiktok_account(account_name)
    except Exception:
        return _tiktok_login_failure_result(account_name, account_file)

    if not is_valid:
        return _tiktok_login_failure_result(account_name, account_file)

    return {
        "success": True,
        "message": "TikTok login completed",
        "account_file": str(account_file),
    }


async def check_tiktok_account(account_name: str) -> bool:
    from uploader.tk_uploader.main_chrome import tiktok_setup as adapter_tiktok_setup

    account_file = resolve_account_file("tiktok", account_name)
    if not account_file.exists():
        return False
    try:
        return await adapter_tiktok_setup(str(account_file), handle=False)
    except Exception as exc:
        raise _tiktok_auth_error(
            action="check",
            account_name=account_name,
            message="TikTok cookie validation failed",
        ) from exc


async def upload_tiktok_video(request: TiktokVideoUploadRequest) -> Path:
    from uploader.tk_uploader.main_chrome import TiktokVideo, tiktok_setup as adapter_tiktok_setup

    account_file = resolve_account_file("tiktok", request.account_name)
    try:
        is_ready = await adapter_tiktok_setup(str(account_file), handle=False, headless=request.headless)
    except Exception as exc:
        raise _tiktok_auth_error(
            action="upload-video",
            account_name=request.account_name,
            message="TikTok cookie validation failed",
        ) from exc

    if not is_ready:
        raise _tiktok_auth_error(
            action="upload-video",
            account_name=request.account_name,
            message="TikTok cookie is missing or expired",
        )

    try:
        app = TiktokVideo(
            title=request.title,
            file_path=str(request.video_file),
            tags=request.tags,
            publish_date=request.publish_date,
            account_file=str(account_file),
            thumbnail_path=str(request.thumbnail_file) if request.thumbnail_file else None,
        )
        app.headless = request.headless
        await app.main()
    except CliOperationError:
        raise
    except Exception as exc:
        raise CliOperationError(
            category="publish_error",
            platform="tiktok",
            action="upload-video",
            account_name=request.account_name,
            retryable=True,
            next_action=f"rerun sau tiktok upload-video --account {request.account_name}",
            message="TikTok upload failed",
        ) from exc

    return account_file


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


async def login_instagram_account(account_name: str) -> dict:
    # Lazy import avoids a sau_cli -> adapter -> sau_cli circular dependency.
    from uploader.instagram_uploader.main import login_instagram_account as adapter_login_instagram_account

    return await adapter_login_instagram_account(account_name)


async def check_instagram_account(account_name: str) -> bool:
    from uploader.instagram_uploader.main import check_instagram_account as adapter_check_instagram_account

    return await adapter_check_instagram_account(account_name)


async def upload_instagram_video(request: InstagramVideoUploadRequest) -> Path:
    from uploader.instagram_uploader.main import upload_instagram_video as adapter_upload_instagram_video

    return await adapter_upload_instagram_video(request)


async def upload_instagram_note(request: InstagramNoteUploadRequest) -> Path:
    from uploader.instagram_uploader.main import upload_instagram_note as adapter_upload_instagram_note

    return await adapter_upload_instagram_note(request)


async def login_facebook_account(request: FacebookLoginRequest) -> dict:
    # Lazy import avoids a sau_cli -> adapter -> sau_cli circular dependency.
    from uploader.facebook_uploader.main import login_facebook_account as adapter_login_facebook_account

    return await adapter_login_facebook_account(request)


async def check_facebook_account(account_name: str) -> bool:
    from uploader.facebook_uploader.main import check_facebook_account as adapter_check_facebook_account

    return await adapter_check_facebook_account(account_name)


async def upload_facebook_video(request: FacebookVideoUploadRequest) -> Path:
    from uploader.facebook_uploader.main import upload_facebook_video as adapter_upload_facebook_video

    return await adapter_upload_facebook_video(request)


async def upload_facebook_note(request: FacebookNoteUploadRequest) -> Path:
    from uploader.facebook_uploader.main import upload_facebook_note as adapter_upload_facebook_note

    return await adapter_upload_facebook_note(request)


async def login_x_account(account_name: str) -> dict:
    raise _adapter_not_ready_error(
        platform="x",
        action="login",
        account_name=account_name,
        message="X adapter is not implemented in this branch state",
    )


async def check_x_account(account_name: str) -> bool:
    raise _adapter_not_ready_error(
        platform="x",
        action="check",
        account_name=account_name,
        message="X adapter is not implemented in this branch state",
    )


async def post_x_text(request: XTextPostRequest) -> dict:
    raise _adapter_not_ready_error(
        platform="x",
        action="post-text",
        account_name=request.account_name,
        message="X adapter is not implemented in this branch state",
    )


async def post_x_images(request: XImagePostRequest) -> dict:
    raise _adapter_not_ready_error(
        platform="x",
        action="post-images",
        account_name=request.account_name,
        message="X adapter is not implemented in this branch state",
    )


async def post_x_video(request: XVideoPostRequest) -> dict:
    raise _adapter_not_ready_error(
        platform="x",
        action="post-video",
        account_name=request.account_name,
        message="X adapter is not implemented in this branch state",
    )


async def login_douyin_account(account_name: str, headless: bool = True) -> dict:
    account_file = resolve_account_file("douyin", account_name)
    return await douyin_setup(str(account_file), handle=True, return_detail=True, headless=headless)


async def check_douyin_account(account_name: str) -> bool:
    account_file = resolve_account_file("douyin", account_name)
    if not account_file.exists():
        return False
    return await douyin_cookie_auth(str(account_file))


async def login_kuaishou_account(account_name: str, headless: bool = True) -> dict:
    account_file = resolve_account_file("kuaishou", account_name)
    return await ks_setup(str(account_file), handle=True, return_detail=True, headless=headless)


async def check_kuaishou_account(account_name: str) -> bool:
    account_file = resolve_account_file("kuaishou", account_name)
    if not account_file.exists():
        return False
    return await kuaishou_cookie_auth(str(account_file))


async def login_xiaohongshu_account(account_name: str, headless: bool = True) -> dict:
    account_file = resolve_account_file("xiaohongshu", account_name)
    return await xiaohongshu_setup(str(account_file), handle=True, return_detail=True, headless=headless)


async def check_xiaohongshu_account(account_name: str) -> bool:
    account_file = resolve_account_file("xiaohongshu", account_name)
    if not account_file.exists():
        return False
    return await xiaohongshu_cookie_auth(str(account_file))


async def login_bilibili_account(account_name: str) -> dict:
    account_file = resolve_account_file("bilibili", account_name)
    if not has_interactive_terminal():
        return {
            "success": False,
            "message": (
                "Bilibili login requires a local interactive terminal. "
                f"Please run `sau bilibili login --account {account_name}` yourself in a local terminal. "
                "If the terminal QR code does not render completely, open `./qrcode.png` and scan that image."
            ),
            "account_file": str(account_file),
        }

    result = run_biliup_command(["-u", str(account_file), "login"], interactive=True)
    success = result.returncode == 0
    return {
        "success": success,
        "message": (result.stderr or result.stdout or "").strip() or "Bilibili login completed" if success else (result.stderr or result.stdout or "").strip() or "Bilibili login failed",
        "account_file": str(account_file),
    }


async def check_bilibili_account(account_name: str) -> bool:
    account_file = resolve_account_file("bilibili", account_name)
    if not account_file.exists():
        return False
    result = run_biliup_command(["-u", str(account_file), "renew"])
    return result.returncode == 0


async def upload_video(request: DouyinVideoUploadRequest) -> Path:
    account_file = resolve_account_file("douyin", request.account_name)
    is_ready = await douyin_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Douyin cookie is missing or expired: {account_file}. Run `sau douyin login --account {request.account_name}` first."
        )

    app = DouYinVideo(
        request.title,
        str(request.video_file),
        request.tags,
        request.publish_date,
        str(account_file),
        desc=request.description,
        thumbnail_portrait_path=str(request.thumbnail_file) if request.thumbnail_file else None,
        productLink=request.product_link,
        productTitle=request.product_title,
        publish_strategy=request.publish_strategy,
        debug=request.debug,
        headless=request.headless,
    )
    await app.douyin_upload_video()
    return account_file


async def upload_note(request: DouyinNoteUploadRequest) -> Path:
    account_file = resolve_account_file("douyin", request.account_name)
    is_ready = await douyin_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Douyin cookie is missing or expired: {account_file}. Run `sau douyin login --account {request.account_name}` first."
        )

    app = DouYinNote(
        image_paths=[str(path) for path in request.image_files],
        title=request.title,
        note=request.note,
        tags=request.tags,
        publish_date=request.publish_date,
        account_file=str(account_file),
        publish_strategy=request.publish_strategy,
        debug=request.debug,
        headless=request.headless,
    )
    await app.douyin_upload_note()
    return account_file


async def upload_kuaishou_video(request: KuaishouVideoUploadRequest) -> Path:
    account_file = resolve_account_file("kuaishou", request.account_name)
    is_ready = await ks_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Kuaishou cookie is missing or expired: {account_file}. Run `sau kuaishou login --account {request.account_name}` first."
        )

    app = KSVideo(
        title=request.title,
        file_path=str(request.video_file),
        desc=request.description,
        tags=request.tags,
        publish_date=request.publish_date,
        account_file=str(account_file),
        thumbnail_path=str(request.thumbnail_file) if request.thumbnail_file else None,
        publish_strategy=request.publish_strategy,
        debug=request.debug,
        headless=request.headless,
    )
    await app.main()
    return account_file


async def upload_kuaishou_note(request: KuaishouNoteUploadRequest) -> Path:
    account_file = resolve_account_file("kuaishou", request.account_name)
    is_ready = await ks_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Kuaishou cookie is missing or expired: {account_file}. Run `sau kuaishou login --account {request.account_name}` first."
        )

    app = KSNote(
        image_paths=[str(path) for path in request.image_files],
        title=request.title,
        note=request.note,
        tags=request.tags,
        publish_date=request.publish_date,
        account_file=str(account_file),
        publish_strategy=request.publish_strategy,
        debug=request.debug,
        headless=request.headless,
    )
    await app.main()
    return account_file


async def upload_xiaohongshu_video(request: XiaohongshuVideoUploadRequest) -> Path:
    account_file = resolve_account_file("xiaohongshu", request.account_name)
    is_ready = await xiaohongshu_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Xiaohongshu cookie is missing or expired: {account_file}. Run `sau xiaohongshu login --account {request.account_name}` first."
        )

    app = XiaoHongShuVideo(
        title=request.title,
        file_path=str(request.video_file),
        desc=request.description,
        tags=request.tags,
        publish_date=request.publish_date,
        account_file=str(account_file),
        thumbnail_path=str(request.thumbnail_file) if request.thumbnail_file else None,
        publish_strategy=request.publish_strategy,
        debug=request.debug,
        headless=request.headless,
    )
    await app.main()
    return account_file


async def upload_xiaohongshu_note(request: XiaohongshuNoteUploadRequest) -> Path:
    account_file = resolve_account_file("xiaohongshu", request.account_name)
    is_ready = await xiaohongshu_setup(str(account_file), handle=False)
    if not is_ready:
        raise RuntimeError(
            f"Xiaohongshu cookie is missing or expired: {account_file}. Run `sau xiaohongshu login --account {request.account_name}` first."
        )

    app = XiaoHongShuNote(
        image_paths=[str(path) for path in request.image_files],
        title=request.title,
        desc=request.note,
        note=request.note,
        tags=request.tags,
        publish_date=request.publish_date,
        account_file=str(account_file),
        publish_strategy=request.publish_strategy,
        debug=request.debug,
        headless=request.headless,
    )
    await app.main()
    return account_file


async def upload_bilibili_video(request: BilibiliVideoUploadRequest) -> Path:
    account_file = resolve_account_file("bilibili", request.account_name)
    if not account_file.exists():
        raise RuntimeError(
            f"Bilibili account file is missing: {account_file}. Run `sau bilibili login --account {request.account_name}` first."
        )

    arguments = [
        "-u",
        str(account_file),
        "upload",
        str(request.video_file),
        "--title",
        request.title,
        "--desc",
        request.description,
        "--tid",
        str(request.tid),
    ]
    if request.tags:
        arguments.extend(["--tag", ",".join(request.tags)])
    if isinstance(request.publish_date, datetime):
        arguments.extend(["--dtime", str(int(request.publish_date.timestamp()))])

    result = run_biliup_command(arguments)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "").strip() or "Bilibili upload failed")
    return account_file


def existing_file_path(value: str) -> Path:
    path = Path(value)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"File not found: {value}")
    return path


def schedule_value(value: str):
    try:
        return parse_schedule(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"Invalid schedule '{value}'. Expected format: {SCHEDULE_FORMAT}"
        ) from exc


def add_runtime_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--debug", action="store_true", help="Enable debug mode")
    headless_group = parser.add_mutually_exclusive_group()
    headless_group.add_argument("--headed", dest="headless", action="store_false", help="Run with browser UI")
    headless_group.add_argument("--headless", dest="headless", action="store_true", help="Run in headless mode")
    parser.set_defaults(headless=True)


def build_parser() -> argparse.ArgumentParser:
    schedule_help = SCHEDULE_FORMAT.replace("%", "%%")
    parser = argparse.ArgumentParser(
        prog="sau",
        description="CLI for social-auto-upload.",
    )
    platform_parsers = parser.add_subparsers(dest="platform", required=True)

    douyin_parser = platform_parsers.add_parser("douyin", help="Douyin operations")
    douyin_actions = douyin_parser.add_subparsers(dest="action", required=True)

    for action_name in ("login", "check"):
        action_parser = douyin_actions.add_parser(action_name, help=f"Douyin {action_name}")
        action_parser.add_argument("--account", required=True, help="Douyin user-defined account_name")
        if action_name == "login":
            add_runtime_flags(action_parser)

    upload_video_parser = douyin_actions.add_parser("upload-video", help="Upload one video to Douyin")
    upload_video_parser.add_argument("--account", required=True, help="Douyin user-defined account_name")
    upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    upload_video_parser.add_argument("--title", required=True, help="Video title")
    upload_video_parser.add_argument("--desc", default="", help="Optional video description")
    upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    upload_video_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    upload_video_parser.add_argument("--thumbnail", type=existing_file_path, help="Optional thumbnail path")
    upload_video_parser.add_argument("--product-link", default="", help="Optional product link")
    upload_video_parser.add_argument("--product-title", default="", help="Optional product title")
    add_runtime_flags(upload_video_parser)

    upload_note_parser = douyin_actions.add_parser("upload-note", help="Upload one note to Douyin")
    upload_note_parser.add_argument("--account", required=True, help="Douyin user-defined account_name")
    upload_note_parser.add_argument("--images", required=True, nargs="+", type=existing_file_path, help="Image file paths")
    upload_note_parser.add_argument("--title", required=True, help="Note title")
    upload_note_parser.add_argument("--note", default="", help="Optional note content")
    upload_note_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    upload_note_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    add_runtime_flags(upload_note_parser)

    kuaishou_parser = platform_parsers.add_parser("kuaishou", help="Kuaishou operations")
    kuaishou_actions = kuaishou_parser.add_subparsers(dest="action", required=True)

    for action_name in ("login", "check"):
        action_parser = kuaishou_actions.add_parser(action_name, help=f"Kuaishou {action_name}")
        action_parser.add_argument("--account", required=True, help="Kuaishou user-defined account_name")
        if action_name == "login":
            add_runtime_flags(action_parser)

    kuaishou_upload_video_parser = kuaishou_actions.add_parser("upload-video", help="Upload one video to Kuaishou")
    kuaishou_upload_video_parser.add_argument("--account", required=True, help="Kuaishou user-defined account_name")
    kuaishou_upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    kuaishou_upload_video_parser.add_argument("--title", required=True, help="Video title")
    kuaishou_upload_video_parser.add_argument("--desc", default="", help="Optional video description")
    kuaishou_upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    kuaishou_upload_video_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    kuaishou_upload_video_parser.add_argument("--thumbnail", type=existing_file_path, help="Optional thumbnail path")
    add_runtime_flags(kuaishou_upload_video_parser)

    kuaishou_upload_note_parser = kuaishou_actions.add_parser("upload-note", help="Upload one note to Kuaishou")
    kuaishou_upload_note_parser.add_argument("--account", required=True, help="Kuaishou user-defined account_name")
    kuaishou_upload_note_parser.add_argument("--images", required=True, nargs="+", type=existing_file_path, help="Image file paths")
    kuaishou_upload_note_parser.add_argument("--title", required=True, help="Note title")
    kuaishou_upload_note_parser.add_argument("--note", default="", help="Optional note content")
    kuaishou_upload_note_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    kuaishou_upload_note_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    add_runtime_flags(kuaishou_upload_note_parser)

    xiaohongshu_parser = platform_parsers.add_parser("xiaohongshu", help="Xiaohongshu operations")
    xiaohongshu_actions = xiaohongshu_parser.add_subparsers(dest="action", required=True)

    for action_name in ("login", "check"):
        action_parser = xiaohongshu_actions.add_parser(action_name, help=f"Xiaohongshu {action_name}")
        action_parser.add_argument("--account", required=True, help="Xiaohongshu user-defined account_name")
        if action_name == "login":
            add_runtime_flags(action_parser)

    xiaohongshu_upload_video_parser = xiaohongshu_actions.add_parser("upload-video", help="Upload one video to Xiaohongshu")
    xiaohongshu_upload_video_parser.add_argument("--account", required=True, help="Xiaohongshu user-defined account_name")
    xiaohongshu_upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    xiaohongshu_upload_video_parser.add_argument("--title", required=True, help="Video title")
    xiaohongshu_upload_video_parser.add_argument("--desc", default="", help="Optional video description")
    xiaohongshu_upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    xiaohongshu_upload_video_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    xiaohongshu_upload_video_parser.add_argument("--thumbnail", type=existing_file_path, help="Optional thumbnail path")
    add_runtime_flags(xiaohongshu_upload_video_parser)

    xiaohongshu_upload_note_parser = xiaohongshu_actions.add_parser("upload-note", help="Upload one note to Xiaohongshu")
    xiaohongshu_upload_note_parser.add_argument("--account", required=True, help="Xiaohongshu user-defined account_name")
    xiaohongshu_upload_note_parser.add_argument("--images", required=True, nargs="+", type=existing_file_path, help="Image file paths")
    xiaohongshu_upload_note_parser.add_argument("--title", required=True, help="Note title")
    xiaohongshu_upload_note_parser.add_argument("--note", default="", help="Optional note content")
    xiaohongshu_upload_note_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    xiaohongshu_upload_note_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    add_runtime_flags(xiaohongshu_upload_note_parser)

    bilibili_parser = platform_parsers.add_parser("bilibili", help="Bilibili operations")
    bilibili_actions = bilibili_parser.add_subparsers(dest="action", required=True)

    for action_name in ("login", "check"):
        action_parser = bilibili_actions.add_parser(action_name, help=f"Bilibili {action_name}")
        action_parser.add_argument("--account", required=True, help="Bilibili user-defined account_name")

    bilibili_upload_video_parser = bilibili_actions.add_parser("upload-video", help="Upload one video to Bilibili")
    bilibili_upload_video_parser.add_argument("--account", required=True, help="Bilibili user-defined account_name")
    bilibili_upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    bilibili_upload_video_parser.add_argument("--title", required=True, help="Video title")
    bilibili_upload_video_parser.add_argument("--desc", required=True, help="Video description")
    bilibili_upload_video_parser.add_argument("--tid", required=True, type=int, help="Bilibili category id")
    bilibili_upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    bilibili_upload_video_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")

    tiktok_parser = platform_parsers.add_parser("tiktok", help="TikTok operations")
    tiktok_actions = tiktok_parser.add_subparsers(dest="action", required=True)
    for action_name in ("login", "check"):
        action_parser = tiktok_actions.add_parser(action_name, help=f"TikTok {action_name}")
        action_parser.add_argument("--account", required=True, help="TikTok user-defined account_name")
        if action_name == "login":
            add_runtime_flags(action_parser)
    tiktok_upload_video_parser = tiktok_actions.add_parser("upload-video", help="Upload one video to TikTok")
    tiktok_upload_video_parser.add_argument("--account", required=True, help="TikTok user-defined account_name")
    tiktok_upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    tiktok_upload_video_parser.add_argument("--title", required=True, help="Video title")
    tiktok_upload_video_parser.add_argument("--desc", default="", help="Optional video description")
    tiktok_upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    tiktok_upload_video_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    tiktok_upload_video_parser.add_argument("--thumbnail", type=existing_file_path, help="Optional thumbnail path")
    add_runtime_flags(tiktok_upload_video_parser)

    x_parser = platform_parsers.add_parser("x", help="X operations")
    x_actions = x_parser.add_subparsers(dest="action", required=True)
    x_login_parser = x_actions.add_parser("login", help="X login")
    x_login_parser.add_argument("--account", required=True, help="X user-defined account_name")
    x_check_parser = x_actions.add_parser("check", help="X check")
    x_check_parser.add_argument("--account", required=True, help="X user-defined account_name")
    x_post_text_parser = x_actions.add_parser("post-text", help="Publish one text post to X")
    x_post_text_parser.add_argument("--account", required=True, help="X user-defined account_name")
    x_post_text_parser.add_argument("--text", required=True, help="Post text")
    x_post_images_parser = x_actions.add_parser("post-images", help="Publish one image post to X")
    x_post_images_parser.add_argument("--account", required=True, help="X user-defined account_name")
    x_post_images_parser.add_argument(
        "--images", required=True, nargs="+", type=existing_file_path, help="Image file paths"
    )
    x_post_images_parser.add_argument("--text", default="", help="Optional post text")
    x_post_video_parser = x_actions.add_parser("post-video", help="Publish one video post to X")
    x_post_video_parser.add_argument("--account", required=True, help="X user-defined account_name")
    x_post_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    x_post_video_parser.add_argument("--text", default="", help="Optional post text")

    instagram_parser = platform_parsers.add_parser("instagram", help="Instagram operations")
    instagram_actions = instagram_parser.add_subparsers(dest="action", required=True)
    for action_name in ("login", "check"):
        action_parser = instagram_actions.add_parser(action_name, help=f"Instagram {action_name}")
        action_parser.add_argument("--account", required=True, help="Instagram user-defined account_name")
    instagram_upload_video_parser = instagram_actions.add_parser("upload-video", help="Upload one video to Instagram")
    instagram_upload_video_parser.add_argument("--account", required=True, help="Instagram user-defined account_name")
    instagram_upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    instagram_upload_video_parser.add_argument("--title", required=True, help="Video title")
    instagram_upload_video_parser.add_argument("--desc", default="", help="Optional video description")
    instagram_upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    instagram_upload_video_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    instagram_upload_note_parser = instagram_actions.add_parser("upload-note", help="Upload one note to Instagram")
    instagram_upload_note_parser.add_argument(
        "--account", required=True, help="Instagram user-defined account_name"
    )
    instagram_upload_note_parser.add_argument(
        "--images", required=True, nargs="+", type=existing_file_path, help="Image file paths"
    )
    instagram_upload_note_parser.add_argument("--title", required=True, help="Note title")
    instagram_upload_note_parser.add_argument("--note", default="", help="Optional note content")
    instagram_upload_note_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    instagram_upload_note_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")

    facebook_parser = platform_parsers.add_parser("facebook", help="Facebook operations")
    facebook_actions = facebook_parser.add_subparsers(dest="action", required=True)
    facebook_login_parser = facebook_actions.add_parser("login", help="Facebook login")
    facebook_login_parser.add_argument("--account", required=True, help="Facebook user-defined account_name")
    facebook_login_parser.add_argument("--page-id", default=None, help="Optional Facebook page id")
    facebook_check_parser = facebook_actions.add_parser("check", help="Facebook check")
    facebook_check_parser.add_argument("--account", required=True, help="Facebook user-defined account_name")
    facebook_upload_video_parser = facebook_actions.add_parser("upload-video", help="Upload one video to Facebook")
    facebook_upload_video_parser.add_argument("--account", required=True, help="Facebook user-defined account_name")
    facebook_upload_video_parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    facebook_upload_video_parser.add_argument("--title", required=True, help="Video title")
    facebook_upload_video_parser.add_argument("--desc", default="", help="Optional video description")
    facebook_upload_video_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    facebook_upload_video_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")
    facebook_upload_video_parser.add_argument("--thumbnail", type=existing_file_path, help="Optional thumbnail path")
    facebook_upload_note_parser = facebook_actions.add_parser("upload-note", help="Upload one note to Facebook")
    facebook_upload_note_parser.add_argument("--account", required=True, help="Facebook user-defined account_name")
    facebook_upload_note_parser.add_argument(
        "--images", required=True, nargs="+", type=existing_file_path, help="Image file paths"
    )
    facebook_upload_note_parser.add_argument("--title", required=True, help="Note title")
    facebook_upload_note_parser.add_argument("--note", default="", help="Optional note content")
    facebook_upload_note_parser.add_argument("--tags", default="", help="Comma-separated tags, such as tag1,tag2")
    facebook_upload_note_parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {schedule_help}")

    scheduler_parser = platform_parsers.add_parser("scheduler", help="Scheduler operations")
    scheduler_actions = scheduler_parser.add_subparsers(dest="action", required=True)
    scheduler_actions.add_parser("run-due", help="Run due scheduled jobs")
    return parser


async def dispatch(args: argparse.Namespace) -> int:
    if args.platform == "scheduler" and args.action == "run-due":
        try:
            completed = await run_scheduled_jobs()
        except CliOperationError:
            raise
        except Exception as exc:
            raise CliOperationError(
                category="schedule_error",
                platform="scheduler",
                action="run-due",
                account_name="n/a",
                retryable=True,
                next_action="inspect scheduler logs and retry",
                message=str(exc),
            ) from exc
        print(f"processed {completed} scheduled jobs")
        return 0

    if args.platform == "tiktok":
        if args.action == "login":
            try:
                result = await login_tiktok_account(args.account, headless=args.headless)
            except CliOperationError:
                raise
            except Exception as exc:
                raise CliOperationError(
                    category="auth_error",
                    platform="tiktok",
                    action="login",
                    account_name=args.account,
                    retryable=True,
                    next_action=f"rerun sau tiktok login --account {args.account}",
                    message=str(exc),
                ) from exc
            if not result.get("success", False):
                raise CliOperationError(
                    category="auth_error",
                    platform="tiktok",
                    action="login",
                    account_name=args.account,
                    retryable=True,
                    next_action=f"rerun sau tiktok login --account {args.account}",
                    message=result.get("message", "TikTok login failed"),
                )
            print(f"TikTok login flow completed: {result.get('account_file', '')}")
            return 0

        if args.action == "check":
            try:
                is_valid = await check_tiktok_account(args.account)
            except CliOperationError:
                raise
            except Exception as exc:
                raise CliOperationError(
                    category="auth_error",
                    platform="tiktok",
                    action="check",
                    account_name=args.account,
                    retryable=True,
                    next_action=f"rerun sau tiktok check --account {args.account}",
                    message=str(exc),
                ) from exc
            print("valid" if is_valid else "invalid")
            return 0 if is_valid else 1

        if args.action == "upload-video":
            request = TiktokVideoUploadRequest(
                account_name=args.account,
                video_file=args.file,
                title=args.title,
                description=args.desc,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
                thumbnail_file=args.thumbnail,
                debug=args.debug,
                headless=args.headless,
            )
            try:
                await upload_tiktok_video(request)
            except CliOperationError:
                raise
            except Exception as exc:
                raise CliOperationError(
                    category="publish_error",
                    platform="tiktok",
                    action="upload-video",
                    account_name=request.account_name,
                    retryable=True,
                    next_action=f"rerun sau tiktok upload-video --account {request.account_name}",
                    message=str(exc),
                ) from exc
            print(f"TikTok video upload submitted: {request.video_file}")
            return 0

        raise CliOperationError(
            category="capability_error",
            platform="tiktok",
            action=args.action,
            account_name=getattr(args, "account", "unknown"),
            retryable=False,
            next_action="choose one of: login, check, upload-video",
            message=f"Unsupported TikTok action: {args.action}",
        )

    if args.platform == "x":
        if args.action == "login":
            result = await login_x_account(args.account)
            if not result["success"]:
                raise RuntimeError(result["message"])
            print(f"X login flow completed: {result['account_file']}")
            return 0

        if args.action == "check":
            is_valid = await check_x_account(args.account)
            print("valid" if is_valid else "invalid")
            return 0 if is_valid else 1

        if args.action == "post-text":
            request = XTextPostRequest(account_name=args.account, text=args.text)
            await post_x_text(request)
            print("X text post submitted")
            return 0

        if args.action == "post-images":
            request = XImagePostRequest(
                account_name=args.account,
                image_files=parse_image_files(args.images),
                text=args.text,
            )
            await post_x_images(request)
            print(f"X image post submitted: {len(request.image_files)} images")
            return 0

        if args.action == "post-video":
            request = XVideoPostRequest(
                account_name=args.account,
                video_file=args.file,
                text=args.text,
            )
            await post_x_video(request)
            print(f"X video post submitted: {request.video_file}")
            return 0

        raise CliOperationError(
            category="capability_error",
            platform="x",
            action=args.action,
            account_name=getattr(args, "account", "unknown"),
            retryable=False,
            next_action="choose one of: login, check, post-text, post-images, post-video",
            message=f"Unsupported X action: {args.action}",
        )

    if args.platform == "instagram":
        if args.action == "login":
            try:
                result = await login_instagram_account(args.account)
            except CliOperationError:
                raise
            except Exception as exc:
                raise CliOperationError(
                    category="auth_error",
                    platform="instagram",
                    action="login",
                    account_name=args.account,
                    retryable=True,
                    next_action=f"rerun sau instagram login --account {args.account}",
                    message=str(exc),
                ) from exc
            if not result.get("success", False):
                raise CliOperationError(
                    category="auth_error",
                    platform="instagram",
                    action="login",
                    account_name=args.account,
                    retryable=True,
                    next_action=f"rerun sau instagram login --account {args.account}",
                    message=result.get("message", "Instagram login failed"),
                )
            print(f"Instagram login flow completed: {result.get('account_file', '')}")
            return 0

        if args.action == "check":
            try:
                is_valid = await check_instagram_account(args.account)
            except CliOperationError:
                raise
            except Exception as exc:
                raise CliOperationError(
                    category="auth_error",
                    platform="instagram",
                    action="check",
                    account_name=args.account,
                    retryable=True,
                    next_action=f"rerun sau instagram check --account {args.account}",
                    message=str(exc),
                ) from exc
            print("valid" if is_valid else "invalid")
            return 0 if is_valid else 1

        if args.action == "upload-video":
            request = InstagramVideoUploadRequest(
                account_name=args.account,
                video_file=args.file,
                title=args.title,
                description=args.desc,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
            )
            if isinstance(request.publish_date, datetime):
                scheduled = enqueue_scheduled_job(
                    db_path=resolve_scheduler_db_path(),
                    platform="instagram",
                    account_name=request.account_name,
                    action="upload-video",
                    payload={
                        "video_file": str(request.video_file),
                        "title": request.title,
                        "description": request.description,
                        "tags": request.tags,
                    },
                    raw_schedule=request.publish_date,
                )
                print(
                    "instagram upload-video scheduled: "
                    f"account={request.account_name} "
                    f"at {_format_schedule_for_cli(scheduled['scheduled_local'])} {scheduled['scheduled_timezone']}"
                )
                return 0
            try:
                await upload_instagram_video(request)
            except CliOperationError:
                raise
            except Exception as exc:
                raise CliOperationError(
                    category="publish_error",
                    platform="instagram",
                    action="upload-video",
                    account_name=request.account_name,
                    retryable=True,
                    next_action=f"rerun sau instagram upload-video --account {request.account_name}",
                    message=str(exc),
                ) from exc
            print(f"Instagram video upload submitted: {request.video_file}")
            return 0

        if args.action == "upload-note":
            request = InstagramNoteUploadRequest(
                account_name=args.account,
                image_files=parse_image_files(args.images),
                title=args.title,
                note=args.note,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
            )
            if isinstance(request.publish_date, datetime):
                scheduled = enqueue_scheduled_job(
                    db_path=resolve_scheduler_db_path(),
                    platform="instagram",
                    account_name=request.account_name,
                    action="upload-note",
                    payload={
                        "image_files": [str(path) for path in request.image_files],
                        "title": request.title,
                        "note": request.note,
                        "tags": request.tags,
                    },
                    raw_schedule=request.publish_date,
                )
                print(
                    "instagram upload-note scheduled: "
                    f"account={request.account_name} "
                    f"at {_format_schedule_for_cli(scheduled['scheduled_local'])} {scheduled['scheduled_timezone']}"
                )
                return 0
            try:
                await upload_instagram_note(request)
            except CliOperationError:
                raise
            except Exception as exc:
                raise CliOperationError(
                    category="publish_error",
                    platform="instagram",
                    action="upload-note",
                    account_name=request.account_name,
                    retryable=True,
                    next_action=f"rerun sau instagram upload-note --account {request.account_name}",
                    message=str(exc),
                ) from exc
            print(f"Instagram note upload submitted: {len(request.image_files)} images")
            return 0

        raise CliOperationError(
            category="capability_error",
            platform="instagram",
            action=args.action,
            account_name=getattr(args, "account", "unknown"),
            retryable=False,
            next_action="choose one of: login, check, upload-video, upload-note",
            message=f"Unsupported Instagram action: {args.action}",
        )

    if args.platform == "facebook":
        if args.action == "login":
            try:
                result = await login_facebook_account(
                    FacebookLoginRequest(account_name=args.account, page_id=args.page_id)
                )
            except CliOperationError:
                raise
            except Exception as exc:
                raise CliOperationError(
                    category="auth_error",
                    platform="facebook",
                    action="login",
                    account_name=args.account,
                    retryable=True,
                    next_action=f"rerun sau facebook login --account {args.account}",
                    message=str(exc),
                ) from exc
            if not result.get("success", False):
                raise CliOperationError(
                    category="auth_error",
                    platform="facebook",
                    action="login",
                    account_name=args.account,
                    retryable=True,
                    next_action=f"rerun sau facebook login --account {args.account}",
                    message=result.get("message", "Facebook login failed"),
                )
            print(f"Facebook login flow completed: {result.get('account_file', '')}")
            return 0

        if args.action == "check":
            try:
                is_valid = await check_facebook_account(args.account)
            except CliOperationError:
                raise
            except Exception as exc:
                raise CliOperationError(
                    category="auth_error",
                    platform="facebook",
                    action="check",
                    account_name=args.account,
                    retryable=True,
                    next_action=f"rerun sau facebook check --account {args.account}",
                    message=str(exc),
                ) from exc
            print("valid" if is_valid else "invalid")
            return 0 if is_valid else 1

        if args.action == "upload-video":
            request = FacebookVideoUploadRequest(
                account_name=args.account,
                video_file=args.file,
                title=args.title,
                description=args.desc,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
                thumbnail_file=args.thumbnail,
            )
            if isinstance(request.publish_date, datetime):
                scheduled = enqueue_scheduled_job(
                    db_path=resolve_scheduler_db_path(),
                    platform="facebook",
                    account_name=request.account_name,
                    action="upload-video",
                    payload={
                        "video_file": str(request.video_file),
                        "title": request.title,
                        "description": request.description,
                        "tags": request.tags,
                        "thumbnail_file": str(request.thumbnail_file) if request.thumbnail_file else None,
                    },
                    raw_schedule=request.publish_date,
                )
                print(
                    "facebook upload-video scheduled: "
                    f"account={request.account_name} "
                    f"at {_format_schedule_for_cli(scheduled['scheduled_local'])} {scheduled['scheduled_timezone']}"
                )
                return 0
            try:
                await upload_facebook_video(request)
            except CliOperationError:
                raise
            except Exception as exc:
                raise CliOperationError(
                    category="publish_error",
                    platform="facebook",
                    action="upload-video",
                    account_name=request.account_name,
                    retryable=True,
                    next_action=f"rerun sau facebook upload-video --account {request.account_name}",
                    message=str(exc),
                ) from exc
            print(f"Facebook video upload submitted: {request.video_file}")
            return 0

        if args.action == "upload-note":
            request = FacebookNoteUploadRequest(
                account_name=args.account,
                image_files=parse_image_files(args.images),
                title=args.title,
                note=args.note,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
            )
            if isinstance(request.publish_date, datetime):
                scheduled = enqueue_scheduled_job(
                    db_path=resolve_scheduler_db_path(),
                    platform="facebook",
                    account_name=request.account_name,
                    action="upload-note",
                    payload={
                        "image_files": [str(path) for path in request.image_files],
                        "title": request.title,
                        "note": request.note,
                        "tags": request.tags,
                    },
                    raw_schedule=request.publish_date,
                )
                print(
                    "facebook upload-note scheduled: "
                    f"account={request.account_name} "
                    f"at {_format_schedule_for_cli(scheduled['scheduled_local'])} {scheduled['scheduled_timezone']}"
                )
                return 0
            try:
                await upload_facebook_note(request)
            except CliOperationError:
                raise
            except Exception as exc:
                raise CliOperationError(
                    category="publish_error",
                    platform="facebook",
                    action="upload-note",
                    account_name=request.account_name,
                    retryable=True,
                    next_action=f"rerun sau facebook upload-note --account {request.account_name}",
                    message=str(exc),
                ) from exc
            print(f"Facebook note upload submitted: {len(request.image_files)} images")
            return 0

        raise CliOperationError(
            category="capability_error",
            platform="facebook",
            action=args.action,
            account_name=getattr(args, "account", "unknown"),
            retryable=False,
            next_action="choose one of: login, check, upload-video, upload-note",
            message=f"Unsupported Facebook action: {args.action}",
        )

    if args.platform == "douyin":
        if args.action == "login":
            result = await login_douyin_account(args.account, headless=args.headless)
            if not result["success"]:
                raise RuntimeError(result["message"])
            print(f"Douyin login flow completed: {result['account_file']}")
            return 0

        if args.action == "check":
            is_valid = await check_douyin_account(args.account)
            print("valid" if is_valid else "invalid")
            return 0 if is_valid else 1

        publish_strategy = DOUYIN_PUBLISH_STRATEGY_SCHEDULED if args.schedule else DOUYIN_PUBLISH_STRATEGY_IMMEDIATE

        if args.action == "upload-video":
            request = DouyinVideoUploadRequest(
                account_name=args.account,
                video_file=args.file,
                title=args.title,
                description=args.desc,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
                thumbnail_file=args.thumbnail,
                product_link=args.product_link,
                product_title=args.product_title,
                publish_strategy=publish_strategy,
                debug=args.debug,
                headless=args.headless,
            )
            await upload_video(request)
            print(f"Douyin video upload submitted: {request.video_file}")
            return 0

        if args.action == "upload-note":
            request = DouyinNoteUploadRequest(
                account_name=args.account,
                image_files=parse_image_files(args.images),
                title=args.title,
                note=args.note,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
                publish_strategy=publish_strategy,
                debug=args.debug,
                headless=args.headless,
            )
            await upload_note(request)
            print(f"Douyin note upload submitted: {len(request.image_files)} images")
            return 0

        raise RuntimeError(f"Unsupported Douyin action: {args.action}")

    if args.platform == "kuaishou":
        if args.action == "login":
            result = await login_kuaishou_account(args.account, headless=args.headless)
            if not result["success"]:
                raise RuntimeError(result["message"])
            print(f"Kuaishou login flow completed: {result['account_file']}")
            return 0

        if args.action == "check":
            is_valid = await check_kuaishou_account(args.account)
            print("valid" if is_valid else "invalid")
            return 0 if is_valid else 1

        publish_strategy = KUAISHOU_PUBLISH_STRATEGY_SCHEDULED if args.schedule else KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE

        if args.action == "upload-video":
            request = KuaishouVideoUploadRequest(
                account_name=args.account,
                video_file=args.file,
                title=args.title,
                description=args.desc,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
                thumbnail_file=args.thumbnail,
                publish_strategy=publish_strategy,
                debug=args.debug,
                headless=args.headless,
            )
            await upload_kuaishou_video(request)
            print(f"Kuaishou video upload submitted: {request.video_file}")
            return 0

        if args.action == "upload-note":
            request = KuaishouNoteUploadRequest(
                account_name=args.account,
                image_files=parse_image_files(args.images),
                title=args.title,
                note=args.note,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
                publish_strategy=publish_strategy,
                debug=args.debug,
                headless=args.headless,
            )
            await upload_kuaishou_note(request)
            print(f"Kuaishou note upload submitted: {len(request.image_files)} images")
            return 0

        raise RuntimeError(f"Unsupported Kuaishou action: {args.action}")

    if args.platform == "xiaohongshu":
        if args.action == "login":
            result = await login_xiaohongshu_account(args.account, headless=args.headless)
            if not result["success"]:
                raise RuntimeError(result["message"])
            print(f"Xiaohongshu login flow completed: {result['account_file']}")
            return 0

        if args.action == "check":
            is_valid = await check_xiaohongshu_account(args.account)
            print("valid" if is_valid else "invalid")
            return 0 if is_valid else 1

        publish_strategy = (
            XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED if args.schedule else XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE
        )

        if args.action == "upload-video":
            request = XiaohongshuVideoUploadRequest(
                account_name=args.account,
                video_file=args.file,
                title=args.title,
                description=args.desc,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
                thumbnail_file=args.thumbnail,
                publish_strategy=publish_strategy,
                debug=args.debug,
                headless=args.headless,
            )
            await upload_xiaohongshu_video(request)
            print(f"Xiaohongshu video upload submitted: {request.video_file}")
            return 0

        if args.action == "upload-note":
            request = XiaohongshuNoteUploadRequest(
                account_name=args.account,
                image_files=parse_image_files(args.images),
                title=args.title,
                note=args.note,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
                publish_strategy=publish_strategy,
                debug=args.debug,
                headless=args.headless,
            )
            await upload_xiaohongshu_note(request)
            print(f"Xiaohongshu note upload submitted: {len(request.image_files)} images")
            return 0

        raise RuntimeError(f"Unsupported Xiaohongshu action: {args.action}")

    if args.platform == "bilibili":
        if args.action == "login":
            result = await login_bilibili_account(args.account)
            if not result["success"]:
                raise RuntimeError(result["message"])
            print(f"Bilibili login flow completed: {result['account_file']}")
            return 0

        if args.action == "check":
            is_valid = await check_bilibili_account(args.account)
            print("valid" if is_valid else "invalid")
            return 0 if is_valid else 1

        if args.action == "upload-video":
            request = BilibiliVideoUploadRequest(
                account_name=args.account,
                video_file=args.file,
                title=args.title,
                description=args.desc,
                tid=args.tid,
                tags=parse_tags(args.tags),
                publish_date=args.schedule or 0,
            )
            await upload_bilibili_video(request)
            print(f"Bilibili video upload submitted: {request.video_file}")
            return 0

        raise RuntimeError(f"Unsupported Bilibili action: {args.action}")

    raise RuntimeError(f"Unsupported platform: {args.platform}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        return asyncio.run(dispatch(args))
    except CliOperationError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(
            "publish_error: platform=unknown action=unknown account=unknown "
            f"not_retryable - {exc}. Next: inspect traceback and fix the implementation",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
