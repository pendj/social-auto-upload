import asyncio
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from uploader.publish_scheduler.runner import dispatch_scheduled_job, run_due_jobs
from uploader.publish_scheduler.store import claim_due_jobs, create_job, initialize_db


class PublishSchedulerStoreTests(unittest.TestCase):
    def test_initialize_db_creates_scheduled_jobs_table(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "scheduler.sqlite3"
            initialize_db(db_path)
            with sqlite3.connect(db_path) as conn:
                row = conn.execute(
                    "select name from sqlite_master where type='table' and name='scheduled_jobs'"
                ).fetchone()
        self.assertEqual(row, ("scheduled_jobs",))

    def test_claim_due_jobs_transitions_pending_to_running(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "scheduler.sqlite3"
            initialize_db(db_path)
            due_job_id = create_job(
                db_path,
                {
                    "platform": "instagram",
                    "account_name": "brand",
                    "action": "upload-note",
                    "payload_json": "{\"note\": \"launch\"}",
                    "scheduled_local": "2026-03-25T20:00:00",
                    "scheduled_timezone": "Asia/Shanghai",
                    "scheduled_utc": "2026-03-25T12:00:00+00:00",
                },
            )
            create_job(
                db_path,
                {
                    "platform": "instagram",
                    "account_name": "brand",
                    "action": "upload-note",
                    "payload_json": "{\"note\": \"future\"}",
                    "scheduled_local": "2026-03-27T20:00:00",
                    "scheduled_timezone": "Asia/Shanghai",
                    "scheduled_utc": "2026-03-27T12:00:00+00:00",
                },
            )

            claimed = claim_due_jobs(
                db_path,
                now_iso="2026-03-26T00:00:00+00:00",
                limit=10,
            )

            self.assertEqual(len(claimed), 1)
            self.assertEqual(claimed[0]["id"], due_job_id)
            with sqlite3.connect(db_path) as conn:
                status = conn.execute(
                    "select status from scheduled_jobs where id = ?",
                    (due_job_id,),
                ).fetchone()
            self.assertEqual(status, ("running",))

    def test_create_job_persists_schedule_fields(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "scheduler.sqlite3"
            initialize_db(db_path)
            job_id = create_job(
                db_path,
                {
                    "platform": "facebook",
                    "account_name": "brand",
                    "action": "upload-video",
                    "payload_json": "{\"title\": \"launch\"}",
                    "scheduled_local": "2026-03-30T20:00:00",
                    "scheduled_timezone": "Asia/Shanghai",
                    "scheduled_utc": "2026-03-30T12:00:00+00:00",
                },
            )

            with sqlite3.connect(db_path) as conn:
                row = conn.execute(
                    """
                    select scheduled_local, scheduled_timezone, scheduled_utc
                    from scheduled_jobs
                    where id = ?
                    """,
                    (job_id,),
                ).fetchone()
            self.assertEqual(
                row,
                ("2026-03-30T20:00:00", "Asia/Shanghai", "2026-03-30T12:00:00+00:00"),
            )

    def test_run_due_jobs_marks_job_succeeded_after_successful_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "scheduler.sqlite3"
            initialize_db(db_path)
            job_id = create_job(
                db_path,
                {
                    "platform": "instagram",
                    "account_name": "brand",
                    "action": "upload-note",
                    "payload_json": "{\"title\": \"launch\"}",
                    "scheduled_local": "2026-03-25T20:00:00",
                    "scheduled_timezone": "Asia/Shanghai",
                    "scheduled_utc": "2026-03-25T12:00:00+00:00",
                },
            )

            with patch(
                "uploader.publish_scheduler.runner.dispatch_scheduled_job",
                new=AsyncMock(return_value=None),
            ) as mock_dispatch:
                completed = asyncio.run(
                    run_due_jobs(db_path, now=datetime(2026, 3, 26, tzinfo=timezone.utc))
                )

            self.assertEqual(completed, 1)
            mock_dispatch.assert_awaited_once()
            with sqlite3.connect(db_path) as conn:
                row = conn.execute(
                    "select status, attempts, last_error from scheduled_jobs where id = ?",
                    (job_id,),
                ).fetchone()
            self.assertEqual(row, ("succeeded", 1, None))

    def test_run_due_jobs_marks_job_failed_after_dispatch_exception(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "scheduler.sqlite3"
            initialize_db(db_path)
            job_id = create_job(
                db_path,
                {
                    "platform": "facebook",
                    "account_name": "brand",
                    "action": "upload-video",
                    "payload_json": "{\"title\": \"launch\"}",
                    "scheduled_local": "2026-03-25T20:00:00",
                    "scheduled_timezone": "Asia/Shanghai",
                    "scheduled_utc": "2026-03-25T12:00:00+00:00",
                },
            )

            with patch(
                "uploader.publish_scheduler.runner.dispatch_scheduled_job",
                new=AsyncMock(side_effect=RuntimeError("dispatch boom")),
            ) as mock_dispatch:
                completed = asyncio.run(
                    run_due_jobs(db_path, now=datetime(2026, 3, 26, tzinfo=timezone.utc))
                )

            self.assertEqual(completed, 0)
            mock_dispatch.assert_awaited_once()
            with sqlite3.connect(db_path) as conn:
                row = conn.execute(
                    "select status, attempts, last_error from scheduled_jobs where id = ?",
                    (job_id,),
                ).fetchone()
            self.assertEqual(row[0], "failed")
            self.assertEqual(row[1], 1)
            self.assertEqual(row[2], "dispatch boom")


class PublishSchedulerRunnerTests(unittest.TestCase):
    def test_run_due_jobs_dispatches_instagram_video_to_real_adapter_with_publish_date_zero(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "scheduler.sqlite3"
            initialize_db(db_path)
            create_job(
                db_path,
                {
                    "platform": "instagram",
                    "account_name": "brand",
                    "action": "upload-video",
                    "payload_json": (
                        '{"video_file": "/tmp/demo.mp4", "title": "Launch", '
                        '"description": "Body", "tags": ["t1"]}'
                    ),
                    "scheduled_local": "2026-03-25T20:00:00",
                    "scheduled_timezone": "Asia/Shanghai",
                    "scheduled_utc": "2026-03-25T12:00:00+00:00",
                },
            )

            with patch(
                "uploader.instagram_uploader.main.upload_instagram_video",
                new=AsyncMock(return_value={"id": "ig-1"}),
            ) as mock_upload:
                completed = asyncio.run(
                    run_due_jobs(db_path, now=datetime(2026, 3, 26, tzinfo=timezone.utc))
                )

        self.assertEqual(completed, 1)
        mock_upload.assert_awaited_once()
        request = mock_upload.await_args.args[0]
        self.assertEqual(request.account_name, "brand")
        self.assertEqual(request.video_file, Path("/tmp/demo.mp4"))
        self.assertEqual(request.publish_date, 0)

    def test_run_due_jobs_dispatches_facebook_note_to_real_adapter_with_publish_date_zero(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "scheduler.sqlite3"
            initialize_db(db_path)
            create_job(
                db_path,
                {
                    "platform": "facebook",
                    "account_name": "brand",
                    "action": "upload-note",
                    "payload_json": (
                        '{"image_files": ["/tmp/1.png", "/tmp/2.png"], "title": "Launch", '
                        '"note": "Body", "tags": ["t1"]}'
                    ),
                    "scheduled_local": "2026-03-25T20:00:00",
                    "scheduled_timezone": "Asia/Shanghai",
                    "scheduled_utc": "2026-03-25T12:00:00+00:00",
                },
            )

            with patch(
                "uploader.facebook_uploader.main.upload_facebook_note",
                new=AsyncMock(return_value={"id": "fb-1"}),
            ) as mock_upload:
                completed = asyncio.run(
                    run_due_jobs(db_path, now=datetime(2026, 3, 26, tzinfo=timezone.utc))
                )

        self.assertEqual(completed, 1)
        mock_upload.assert_awaited_once()
        request = mock_upload.await_args.args[0]
        self.assertEqual(request.account_name, "brand")
        self.assertEqual(request.image_files, [Path("/tmp/1.png"), Path("/tmp/2.png")])
        self.assertEqual(request.publish_date, 0)

    def test_dispatch_scheduled_job_rejects_x_with_clear_error(self):
        job = {
            "platform": "x",
            "account_name": "brand",
            "action": "post-text",
            "payload_json": '{"text": "launch"}',
        }

        with self.assertRaises(RuntimeError) as ctx:
            asyncio.run(dispatch_scheduled_job(job))

        self.assertEqual(
            str(ctx.exception),
            (
                "unsupported scheduled job: platform=x action=post-text; "
                "supported jobs are instagram/facebook upload-video/upload-note"
            ),
        )

    def test_dispatch_scheduled_job_rejects_unsupported_action_with_clear_error(self):
        job = {
            "platform": "instagram",
            "account_name": "brand",
            "action": "delete-post",
            "payload_json": '{"id": "123"}',
        }

        with self.assertRaises(RuntimeError) as ctx:
            asyncio.run(dispatch_scheduled_job(job))

        self.assertEqual(
            str(ctx.exception),
            (
                "unsupported scheduled job: platform=instagram action=delete-post; "
                "supported jobs are instagram/facebook upload-video/upload-note"
            ),
        )
