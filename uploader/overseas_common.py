from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from conf import BASE_DIR

ALLOWED_ERROR_CATEGORIES = {"auth_error", "capability_error", "publish_error", "schedule_error"}


@dataclass(slots=True)
class CliOperationError(Exception):
    category: str
    platform: str
    action: str
    account_name: str
    retryable: bool
    next_action: str
    message: str

    def __post_init__(self) -> None:
        if self.category not in ALLOWED_ERROR_CATEGORIES:
            raise ValueError(
                f"Unsupported error category: {self.category}. "
                f"Allowed: {', '.join(sorted(ALLOWED_ERROR_CATEGORIES))}"
            )

    def __str__(self) -> str:
        retryable_state = "retryable" if self.retryable else "not_retryable"
        return (
            f"{self.category}: platform={self.platform} action={self.action} "
            f"account={self.account_name} {retryable_state} - {self.message}. "
            f"Next: {self.next_action}"
        )


@dataclass(slots=True)
class InstagramVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int


@dataclass(slots=True)
class InstagramNoteUploadRequest:
    account_name: str
    image_files: list[Path]
    title: str
    note: str
    tags: list[str]
    publish_date: datetime | int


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


@dataclass(slots=True)
class XTextPostRequest:
    account_name: str
    text: str


@dataclass(slots=True)
class XImagePostRequest:
    account_name: str
    image_files: list[Path]
    text: str


@dataclass(slots=True)
class XVideoPostRequest:
    account_name: str
    video_file: Path
    text: str


def resolve_runtime_home() -> Path:
    return Path(BASE_DIR)


def resolve_account_file(platform: str, account_name: str) -> Path:
    account_file = resolve_runtime_home() / "cookies" / f"{platform}_{account_name}.json"
    account_file.parent.mkdir(exist_ok=True)
    return account_file
