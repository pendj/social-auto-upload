from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from uploader.overseas_common import InstagramNoteUploadRequest, InstagramVideoUploadRequest
from uploader.publish_scheduler.store import claim_due_jobs, mark_job_failed, mark_job_success

SUPPORTED_SCHEDULED_JOB_MATRIX = "instagram/facebook upload-video/upload-note"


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


def _resolve_now_iso(now: datetime | None) -> str:
    target = now if now is not None else datetime.now(timezone.utc)
    if target.tzinfo is None:
        target = target.replace(tzinfo=timezone.utc)
    return target.astimezone(timezone.utc).isoformat(timespec="seconds")


def _unsupported_scheduled_job_error(*, platform: str, action: str) -> RuntimeError:
    return RuntimeError(
        "unsupported scheduled job: "
        f"platform={platform} action={action}; "
        f"supported jobs are {SUPPORTED_SCHEDULED_JOB_MATRIX}"
    )


async def dispatch_scheduled_job(job: dict) -> None:
    payload = json.loads(job["payload_json"])
    platform = job["platform"]
    action = job["action"]
    account_name = job["account_name"]

    if platform == "instagram":
        from uploader.instagram_uploader.main import upload_instagram_note, upload_instagram_video

        if action == "upload-video":
            request = InstagramVideoUploadRequest(
                account_name=account_name,
                video_file=Path(payload["video_file"]),
                title=payload["title"],
                description=payload.get("description", ""),
                tags=list(payload.get("tags", [])),
                publish_date=0,
            )
            await upload_instagram_video(request)
            return
        if action == "upload-note":
            request = InstagramNoteUploadRequest(
                account_name=account_name,
                image_files=[Path(image) for image in payload.get("image_files", [])],
                title=payload["title"],
                note=payload.get("note", ""),
                tags=list(payload.get("tags", [])),
                publish_date=0,
            )
            await upload_instagram_note(request)
            return

    if platform == "facebook":
        from uploader.facebook_uploader.main import upload_facebook_note, upload_facebook_video

        if action == "upload-video":
            request = FacebookVideoUploadRequest(
                account_name=account_name,
                video_file=Path(payload["video_file"]),
                title=payload["title"],
                description=payload.get("description", ""),
                tags=list(payload.get("tags", [])),
                publish_date=0,
                thumbnail_file=Path(payload["thumbnail_file"]) if payload.get("thumbnail_file") else None,
            )
            await upload_facebook_video(request)
            return
        if action == "upload-note":
            request = FacebookNoteUploadRequest(
                account_name=account_name,
                image_files=[Path(image) for image in payload.get("image_files", [])],
                title=payload["title"],
                note=payload.get("note", ""),
                tags=list(payload.get("tags", [])),
                publish_date=0,
            )
            await upload_facebook_note(request)
            return

    raise _unsupported_scheduled_job_error(platform=platform, action=action)


async def run_due_jobs(db_path: Path, now: datetime | None = None) -> int:
    jobs = claim_due_jobs(
        db_path,
        now_iso=_resolve_now_iso(now),
        limit=20,
    )
    completed = 0
    for job in jobs:
        try:
            await dispatch_scheduled_job(job)
        except Exception as exc:
            mark_job_failed(db_path, int(job["id"]), str(exc))
        else:
            mark_job_success(db_path, int(job["id"]))
            completed += 1
    return completed
