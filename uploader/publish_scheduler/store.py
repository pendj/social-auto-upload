from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def initialize_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with _connect(db_path) as conn:
        conn.execute(
            """
            create table if not exists scheduled_jobs (
                id integer primary key autoincrement,
                platform text not null,
                account_name text not null,
                action text not null,
                payload_json text not null,
                scheduled_local text not null,
                scheduled_timezone text not null,
                scheduled_utc text not null,
                status text not null,
                attempts integer not null default 0,
                last_error text,
                created_at text not null,
                updated_at text not null
            )
            """
        )


def create_job(db_path: Path, payload: dict) -> int:
    timestamp = _utc_now_iso()
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            insert into scheduled_jobs (
                platform,
                account_name,
                action,
                payload_json,
                scheduled_local,
                scheduled_timezone,
                scheduled_utc,
                status,
                created_at,
                updated_at
            ) values (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
            """,
            (
                payload["platform"],
                payload["account_name"],
                payload["action"],
                payload["payload_json"],
                payload["scheduled_local"],
                payload["scheduled_timezone"],
                payload["scheduled_utc"],
                timestamp,
                timestamp,
            ),
        )
        return int(cursor.lastrowid)


def claim_due_jobs(db_path: Path, now_iso: str, limit: int) -> list[dict]:
    with _connect(db_path) as conn:
        conn.execute("begin immediate")
        due_rows = conn.execute(
            """
            select id
            from scheduled_jobs
            where status = 'pending' and scheduled_utc <= ?
            order by scheduled_utc asc, id asc
            limit ?
            """,
            (now_iso, limit),
        ).fetchall()
        job_ids = [int(row["id"]) for row in due_rows]
        if not job_ids:
            return []

        placeholders = ",".join("?" for _ in job_ids)
        timestamp = _utc_now_iso()
        conn.execute(
            f"""
            update scheduled_jobs
            set status = 'running',
                attempts = attempts + 1,
                updated_at = ?
            where id in ({placeholders})
            """,
            (timestamp, *job_ids),
        )
        rows = conn.execute(
            f"""
            select *
            from scheduled_jobs
            where id in ({placeholders})
            order by scheduled_utc asc, id asc
            """,
            tuple(job_ids),
        ).fetchall()
        return [dict(row) for row in rows]


def mark_job_success(db_path: Path, job_id: int) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            update scheduled_jobs
            set status = 'succeeded',
                last_error = null,
                updated_at = ?
            where id = ?
            """,
            (_utc_now_iso(), job_id),
        )


def mark_job_failed(db_path: Path, job_id: int, error: str) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            update scheduled_jobs
            set status = 'failed',
                last_error = ?,
                updated_at = ?
            where id = ?
            """,
            (error, _utc_now_iso(), job_id),
        )
