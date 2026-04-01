import asyncio
import sys
import tempfile
import types
import unittest
from argparse import Namespace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import sau_cli


class OverseasCliParserTests(unittest.TestCase):
    def test_tiktok_login_parser(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(["tiktok", "login", "--account", "brand"])
        self.assertEqual(args.platform, "tiktok")
        self.assertEqual(args.action, "login")
        self.assertEqual(args.account, "brand")

    def test_x_login_parser(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(["x", "login", "--account", "brand"])
        self.assertEqual(args.platform, "x")
        self.assertEqual(args.action, "login")

    def test_x_post_text_parser(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(["x", "post-text", "--account", "brand", "--text", "hello"])
        self.assertEqual(args.text, "hello")

    def test_x_check_parser(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(["x", "check", "--account", "brand"])
        self.assertEqual(args.platform, "x")
        self.assertEqual(args.action, "check")
        self.assertEqual(args.account, "brand")

    def test_x_post_images_parser(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            image = Path(tmp_dir) / "a.jpg"
            image.write_bytes(b"img")
            parser = sau_cli.build_parser()
            args = parser.parse_args(
                ["x", "post-images", "--account", "brand", "--images", str(image), "--text", "hello"]
            )

        self.assertEqual(args.account, "brand")
        self.assertEqual(args.images, [image])
        self.assertEqual(args.text, "hello")

    def test_x_post_video_parser(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video = Path(tmp_dir) / "clip.mp4"
            video.write_bytes(b"video")
            parser = sau_cli.build_parser()
            args = parser.parse_args(
                ["x", "post-video", "--account", "brand", "--file", str(video), "--text", "hello"]
            )

        self.assertEqual(args.account, "brand")
        self.assertEqual(args.file, video)
        self.assertEqual(args.text, "hello")

    def test_x_post_video_rejects_schedule_flag(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video = Path(tmp_dir) / "clip.mp4"
            video.write_bytes(b"video")
            parser = sau_cli.build_parser()
            with self.assertRaises(SystemExit):
                parser.parse_args(
                    [
                        "x",
                        "post-video",
                        "--account",
                        "brand",
                        "--file",
                        str(video),
                        "--text",
                        "launch",
                        "--schedule",
                        "2026-04-01 20:00",
                    ]
                )

    def test_instagram_upload_note_defaults(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            image_file = Path(tmp_dir) / "image.png"
            image_file.write_bytes(b"image")

            parser = sau_cli.build_parser()
            args = parser.parse_args(
                [
                    "instagram",
                    "upload-note",
                    "--account",
                    "brand",
                    "--images",
                    str(image_file),
                    "--title",
                    "Launch",
                ]
            )

        self.assertEqual(args.note, "")
        self.assertEqual(args.tags, "")
        self.assertEqual(args.account, "brand")

    def test_instagram_upload_video_rejects_thumbnail_flag(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_file = Path(tmp_dir) / "video.mp4"
            thumbnail_file = Path(tmp_dir) / "thumb.png"
            video_file.write_bytes(b"video")
            thumbnail_file.write_bytes(b"thumb")

            parser = sau_cli.build_parser()
            with self.assertRaises(SystemExit) as ctx:
                parser.parse_args(
                    [
                        "instagram",
                        "upload-video",
                        "--account",
                        "brand",
                        "--file",
                        str(video_file),
                        "--title",
                        "Launch",
                        "--thumbnail",
                        str(thumbnail_file),
                    ]
                )

        self.assertEqual(ctx.exception.code, 2)

    def test_instagram_upload_video_rejects_runtime_flag(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_file = Path(tmp_dir) / "video.mp4"
            video_file.write_bytes(b"video")

            parser = sau_cli.build_parser()
            with self.assertRaises(SystemExit) as ctx:
                parser.parse_args(
                    [
                        "instagram",
                        "upload-video",
                        "--account",
                        "brand",
                        "--file",
                        str(video_file),
                        "--title",
                        "Launch",
                        "--headed",
                    ]
                )

        self.assertEqual(ctx.exception.code, 2)

    def test_facebook_login_accepts_page_id(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(
            ["facebook", "login", "--account", "brand", "--page-id", "123456"]
        )
        self.assertEqual(args.page_id, "123456")
        self.assertEqual(args.account, "brand")

    def test_scheduler_run_due_parser(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(["scheduler", "run-due"])
        self.assertEqual(args.platform, "scheduler")
        self.assertEqual(args.action, "run-due")

    def test_facebook_upload_note_rejects_runtime_flag(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            image_file = Path(tmp_dir) / "image.png"
            image_file.write_bytes(b"image")

            parser = sau_cli.build_parser()
            with self.assertRaises(SystemExit) as ctx:
                parser.parse_args(
                    [
                        "facebook",
                        "upload-note",
                        "--account",
                        "brand",
                        "--images",
                        str(image_file),
                        "--title",
                        "Launch",
                        "--headless",
                    ]
                )

        self.assertEqual(ctx.exception.code, 2)


class OverseasCliDispatchTests(unittest.TestCase):
    def test_dispatch_x_login_prints_success_path(self):
        args = Namespace(platform="x", action="login", account="brand")

        with patch(
            "sau_cli.login_x_account",
            new=AsyncMock(return_value={"success": True, "account_file": "/tmp/x_brand.json"}),
        ) as mock_login:
            with patch("builtins.print") as mock_print:
                code = asyncio.run(sau_cli.dispatch(args))

        self.assertEqual(code, 0)
        mock_login.assert_awaited_once_with("brand")
        mock_print.assert_called_once_with("X login flow completed: /tmp/x_brand.json")

    def test_dispatch_x_check_prints_valid(self):
        args = Namespace(platform="x", action="check", account="brand")

        with patch("sau_cli.check_x_account", new=AsyncMock(return_value=True)) as mock_check:
            with patch("builtins.print") as mock_print:
                code = asyncio.run(sau_cli.dispatch(args))

        self.assertEqual(code, 0)
        mock_check.assert_awaited_once_with("brand")
        mock_print.assert_called_once_with("valid")

    def test_dispatch_x_post_text_builds_request(self):
        args = Namespace(platform="x", action="post-text", account="brand", text="launch")

        with patch("sau_cli.post_x_text", new=AsyncMock()) as mock_post:
            asyncio.run(sau_cli.dispatch(args))

        request = mock_post.await_args.args[0]
        self.assertEqual(request.account_name, "brand")
        self.assertEqual(request.text, "launch")

    def test_dispatch_x_post_images_builds_request(self):
        args = Namespace(
            platform="x",
            action="post-images",
            account="brand",
            images=[Path("a.jpg"), Path("b.jpg")],
            text="launch",
        )
        with patch("sau_cli.post_x_images", new=AsyncMock()) as mock_post:
            asyncio.run(sau_cli.dispatch(args))
        request = mock_post.await_args.args[0]
        self.assertEqual(request.account_name, "brand")
        self.assertEqual(request.text, "launch")
        self.assertEqual(request.image_files, [Path("a.jpg"), Path("b.jpg")])

    def test_dispatch_x_post_video_builds_request(self):
        args = Namespace(
            platform="x",
            action="post-video",
            account="brand",
            file=Path("clip.mp4"),
            text="launch",
        )

        with patch("sau_cli.post_x_video", new=AsyncMock()) as mock_post:
            asyncio.run(sau_cli.dispatch(args))

        request = mock_post.await_args.args[0]
        self.assertEqual(request.account_name, "brand")
        self.assertEqual(request.video_file, Path("clip.mp4"))
        self.assertEqual(request.text, "launch")

    def test_dispatch_tiktok_upload_video_builds_request(self):
        args = Namespace(
            platform="tiktok",
            action="upload-video",
            account="brand",
            file=Path("demo.mp4"),
            title="Launch",
            desc="desc",
            tags="a,b",
            schedule=0,
            thumbnail=None,
            debug=False,
            headless=True,
        )

        with patch("sau_cli.upload_tiktok_video", new=AsyncMock()) as mock_upload:
            asyncio.run(sau_cli.dispatch(args))

        request = mock_upload.await_args.args[0]
        self.assertEqual(request.account_name, "brand")
        self.assertEqual(request.description, "desc")
        self.assertEqual(request.tags, ["a", "b"])

    def test_dispatch_scheduler_run_due_calls_runner(self):
        args = Namespace(platform="scheduler", action="run-due")
        with patch("sau_cli.run_scheduled_jobs", new=AsyncMock(return_value=2)) as mock_runner:
            code = asyncio.run(sau_cli.dispatch(args))

        self.assertEqual(code, 0)
        mock_runner.assert_awaited_once()

    def test_main_prints_structured_auth_error(self):
        auth_error = sau_cli.CliOperationError(
            category="auth_error",
            platform="instagram",
            action="login",
            account_name="brand",
            retryable=True,
            next_action="feature not available in this skeleton phase",
            message="token exchange failed",
        )

        with patch(
            "sau_cli.login_instagram_account", new=AsyncMock(side_effect=auth_error)
        ):
            with patch("sys.stderr.write") as mock_write:
                code = sau_cli.main(["instagram", "login", "--account", "brand"])

        self.assertEqual(code, 1)
        joined = "".join(call.args[0] for call in mock_write.call_args_list)
        self.assertIn("auth_error", joined)
        self.assertIn("instagram", joined)
        self.assertIn("brand", joined)
        self.assertIn("retryable", joined)
        self.assertIn("Next:", joined)

    def test_main_prints_generic_fallback_for_plain_exception(self):
        with patch(
            "sau_cli.login_douyin_account", new=AsyncMock(side_effect=Exception("boom"))
        ):
            with patch("sys.stderr.write") as mock_write:
                code = sau_cli.main(["douyin", "login", "--account", "brand"])

        self.assertEqual(code, 1)
        joined = "".join(call.args[0] for call in mock_write.call_args_list)
        self.assertIn(
            "publish_error: platform=unknown action=unknown account=unknown "
            "not_retryable - boom. Next: inspect traceback and fix the implementation",
            joined,
        )


class TiktokCliTests(unittest.TestCase):
    def _build_tiktok_request(self) -> sau_cli.TiktokVideoUploadRequest:
        return sau_cli.TiktokVideoUploadRequest(
            account_name="brand",
            video_file=Path("demo.mp4"),
            title="Launch",
            description="desc",
            tags=["a", "b"],
            publish_date=0,
            thumbnail_file=None,
            debug=False,
            headless=True,
        )

    def test_tiktok_upload_video_accepts_schedule(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "demo.mp4"
            video_path.write_bytes(b"video")
            parser = sau_cli.build_parser()
            args = parser.parse_args(
                [
                    "tiktok",
                    "upload-video",
                    "--account",
                    "brand",
                    "--file",
                    str(video_path),
                    "--title",
                    "Launch",
                    "--schedule",
                    "2026-03-30 20:00",
                ]
            )
        self.assertIsNotNone(args.schedule)

    def test_login_tiktok_account_requires_valid_cookie_after_interactive_setup(self):
        fake_account_file = Path("/tmp/tiktok_brand.json")
        fake_module = types.ModuleType("uploader.tk_uploader.main_chrome")
        fake_module.tiktok_setup = AsyncMock(return_value=True)

        with patch.dict(sys.modules, {"uploader.tk_uploader.main_chrome": fake_module}):
            with patch("sau_cli.resolve_account_file", return_value=fake_account_file):
                with patch("sau_cli.check_tiktok_account", new=AsyncMock(return_value=False)) as mock_check:
                    result = asyncio.run(sau_cli.login_tiktok_account("brand", headless=False))

        self.assertFalse(result["success"])
        self.assertEqual(
            result["message"],
            "TikTok cookie is missing or expired. Run sau tiktok login --account brand first",
        )
        self.assertEqual(result["account_file"], str(fake_account_file))
        mock_check.assert_awaited_once_with("brand")

    def test_login_tiktok_account_setup_exception_returns_failure_result(self):
        fake_account_file = Path("/tmp/tiktok_brand.json")
        fake_module = types.ModuleType("uploader.tk_uploader.main_chrome")
        fake_module.tiktok_setup = AsyncMock(side_effect=RuntimeError("setup boom"))

        with patch.dict(sys.modules, {"uploader.tk_uploader.main_chrome": fake_module}):
            with patch("sau_cli.resolve_account_file", return_value=fake_account_file):
                result = asyncio.run(sau_cli.login_tiktok_account("brand", headless=False))

        self.assertFalse(result["success"])
        self.assertEqual(
            result["message"],
            "TikTok cookie is missing or expired. Run sau tiktok login --account brand first",
        )
        self.assertEqual(result["account_file"], str(fake_account_file))
        self.assertNotIn("setup boom", result["message"])

    def test_login_tiktok_account_post_setup_check_exception_returns_failure_result(self):
        fake_account_file = Path("/tmp/tiktok_brand.json")
        fake_module = types.ModuleType("uploader.tk_uploader.main_chrome")
        fake_module.tiktok_setup = AsyncMock(return_value=True)

        with patch.dict(sys.modules, {"uploader.tk_uploader.main_chrome": fake_module}):
            with patch("sau_cli.resolve_account_file", return_value=fake_account_file):
                with patch("sau_cli.check_tiktok_account", new=AsyncMock(side_effect=RuntimeError("check boom"))):
                    result = asyncio.run(sau_cli.login_tiktok_account("brand", headless=False))

        self.assertFalse(result["success"])
        self.assertEqual(
            result["message"],
            "TikTok cookie is missing or expired. Run sau tiktok login --account brand first",
        )
        self.assertEqual(result["account_file"], str(fake_account_file))
        self.assertNotIn("check boom", result["message"])

    def test_upload_tiktok_video_missing_cookie_raises_auth_error_with_login_guidance(self):
        request = self._build_tiktok_request()
        fake_account_file = Path("/tmp/tiktok_brand.json")
        fake_module = types.ModuleType("uploader.tk_uploader.main_chrome")
        fake_module.tiktok_setup = AsyncMock(return_value=False)
        fake_module.TiktokVideo = object

        with patch.dict(sys.modules, {"uploader.tk_uploader.main_chrome": fake_module}):
            with patch("sau_cli.resolve_account_file", return_value=fake_account_file):
                with self.assertRaises(sau_cli.CliOperationError) as ctx:
                    asyncio.run(sau_cli.upload_tiktok_video(request))

        error = ctx.exception
        self.assertEqual(error.category, "auth_error")
        self.assertEqual(error.platform, "tiktok")
        self.assertEqual(error.action, "upload-video")
        self.assertEqual(error.next_action, "Run sau tiktok login --account brand first")
        self.assertEqual(error.message, "TikTok cookie is missing or expired")

    def test_upload_tiktok_video_precheck_exception_is_normalized_to_auth_error(self):
        request = self._build_tiktok_request()
        fake_account_file = Path("/tmp/tiktok_brand.json")
        fake_module = types.ModuleType("uploader.tk_uploader.main_chrome")
        fake_module.tiktok_setup = AsyncMock(side_effect=RuntimeError("adapter boom"))
        fake_module.TiktokVideo = object

        with patch.dict(sys.modules, {"uploader.tk_uploader.main_chrome": fake_module}):
            with patch("sau_cli.resolve_account_file", return_value=fake_account_file):
                with self.assertRaises(sau_cli.CliOperationError) as ctx:
                    asyncio.run(sau_cli.upload_tiktok_video(request))

        error = ctx.exception
        self.assertEqual(error.category, "auth_error")
        self.assertEqual(error.platform, "tiktok")
        self.assertEqual(error.action, "upload-video")
        self.assertEqual(error.next_action, "Run sau tiktok login --account brand first")
        self.assertEqual(error.message, "TikTok cookie validation failed")
        self.assertNotIn("adapter boom", error.message)
        self.assertNotIn("adapter boom", str(error))

    def test_check_tiktok_account_precheck_exception_is_normalized_to_auth_error(self):
        fake_module = types.ModuleType("uploader.tk_uploader.main_chrome")
        fake_module.tiktok_setup = AsyncMock(side_effect=RuntimeError("check boom"))

        with tempfile.TemporaryDirectory() as tmp_dir:
            fake_account_file = Path(tmp_dir) / "tiktok_brand.json"
            fake_account_file.write_text("{}")

            with patch.dict(sys.modules, {"uploader.tk_uploader.main_chrome": fake_module}):
                with patch("sau_cli.resolve_account_file", return_value=fake_account_file):
                    with self.assertRaises(sau_cli.CliOperationError) as ctx:
                        asyncio.run(sau_cli.check_tiktok_account("brand"))

        error = ctx.exception
        self.assertEqual(error.category, "auth_error")
        self.assertEqual(error.platform, "tiktok")
        self.assertEqual(error.action, "check")
        self.assertEqual(error.next_action, "Run sau tiktok login --account brand first")
        self.assertEqual(error.message, "TikTok cookie validation failed")
        self.assertNotIn("check boom", error.message)
        self.assertNotIn("check boom", str(error))


class SchedulerCliIntegrationTests(unittest.TestCase):
    def test_run_scheduled_jobs_uses_resolved_db_path(self):
        db_path = Path("/tmp/publish_scheduler.sqlite3")
        with patch("sau_cli.resolve_scheduler_db_path", return_value=db_path):
            with patch("sau_cli.initialize_db") as mock_init_db:
                with patch(
                    "uploader.publish_scheduler.runner.run_due_jobs",
                    new=AsyncMock(return_value=3),
                ) as mock_run_due:
                    completed = asyncio.run(sau_cli.run_scheduled_jobs())

        self.assertEqual(completed, 3)
        mock_init_db.assert_called_once_with(db_path)
        mock_run_due.assert_awaited_once_with(db_path)

    def test_dispatch_instagram_upload_note_with_schedule_enqueues_job(self):
        args = Namespace(
            platform="instagram",
            action="upload-note",
            account="brand",
            images=[Path("a.jpg"), Path("b.jpg")],
            title="Launch",
            note="copy",
            tags="tag1,tag2",
            schedule=datetime(2026, 3, 30, 20, 0, 0),
        )

        with patch(
            "sau_cli.enqueue_scheduled_job",
            return_value={
                "job_id": 1,
                "scheduled_local": "2026-03-30T20:00:00",
                "scheduled_timezone": "Asia/Shanghai",
                "scheduled_utc": "2026-03-30T12:00:00+00:00",
            },
        ) as mock_enqueue:
            with patch("sau_cli.upload_instagram_note", new=AsyncMock()) as mock_upload:
                with patch("builtins.print") as mock_print:
                    code = asyncio.run(sau_cli.dispatch(args))

        self.assertEqual(code, 0)
        mock_enqueue.assert_called_once()
        mock_upload.assert_not_awaited()
        mock_print.assert_called_once_with(
            "instagram upload-note scheduled: account=brand at 2026-03-30 20:00 Asia/Shanghai"
        )

    def test_dispatch_instagram_upload_video_with_schedule_enqueues_job(self):
        args = Namespace(
            platform="instagram",
            action="upload-video",
            account="brand",
            file=Path("demo.mp4"),
            title="Launch",
            desc="copy",
            tags="tag1,tag2",
            schedule=datetime(2026, 3, 30, 20, 0, 0),
        )

        with patch(
            "sau_cli.enqueue_scheduled_job",
            return_value={
                "job_id": 1,
                "scheduled_local": "2026-03-30T20:00:00",
                "scheduled_timezone": "Asia/Shanghai",
                "scheduled_utc": "2026-03-30T12:00:00+00:00",
            },
        ) as mock_enqueue:
            with patch("sau_cli.upload_instagram_video", new=AsyncMock()) as mock_upload:
                with patch("builtins.print") as mock_print:
                    code = asyncio.run(sau_cli.dispatch(args))

        self.assertEqual(code, 0)
        mock_enqueue.assert_called_once()
        mock_upload.assert_not_awaited()
        mock_print.assert_called_once_with(
            "instagram upload-video scheduled: account=brand at 2026-03-30 20:00 Asia/Shanghai"
        )

    def test_dispatch_instagram_upload_video_without_schedule_submits_immediately(self):
        args = Namespace(
            platform="instagram",
            action="upload-video",
            account="brand",
            file=Path("demo.mp4"),
            title="Launch",
            desc="copy",
            tags="tag1,tag2",
            schedule=0,
        )

        with patch("sau_cli.enqueue_scheduled_job") as mock_enqueue:
            with patch("sau_cli.upload_instagram_video", new=AsyncMock()) as mock_upload:
                with patch("builtins.print") as mock_print:
                    code = asyncio.run(sau_cli.dispatch(args))

        self.assertEqual(code, 0)
        mock_enqueue.assert_not_called()
        mock_upload.assert_awaited_once()
        mock_print.assert_called_once_with("Instagram video upload submitted: demo.mp4")

    def test_dispatch_facebook_upload_video_with_schedule_enqueues_job(self):
        args = Namespace(
            platform="facebook",
            action="upload-video",
            account="brand",
            file=Path("demo.mp4"),
            title="Launch",
            desc="copy",
            tags="tag1",
            schedule=datetime(2026, 3, 30, 20, 0, 0),
            thumbnail=None,
        )

        with patch(
            "sau_cli.enqueue_scheduled_job",
            return_value={
                "job_id": 1,
                "scheduled_local": "2026-03-30T20:00:00",
                "scheduled_timezone": "Asia/Shanghai",
                "scheduled_utc": "2026-03-30T12:00:00+00:00",
            },
        ) as mock_enqueue:
            with patch("sau_cli.upload_facebook_video", new=AsyncMock()) as mock_upload:
                with patch("builtins.print") as mock_print:
                    code = asyncio.run(sau_cli.dispatch(args))

        self.assertEqual(code, 0)
        mock_enqueue.assert_called_once()
        mock_upload.assert_not_awaited()
        mock_print.assert_called_once_with(
            "facebook upload-video scheduled: account=brand at 2026-03-30 20:00 Asia/Shanghai"
        )

    def test_dispatch_facebook_upload_video_without_schedule_submits_immediately(self):
        args = Namespace(
            platform="facebook",
            action="upload-video",
            account="brand",
            file=Path("demo.mp4"),
            title="Launch",
            desc="copy",
            tags="tag1",
            schedule=0,
            thumbnail=None,
        )

        with patch("sau_cli.enqueue_scheduled_job") as mock_enqueue:
            with patch("sau_cli.upload_facebook_video", new=AsyncMock()) as mock_upload:
                with patch("builtins.print") as mock_print:
                    code = asyncio.run(sau_cli.dispatch(args))

        self.assertEqual(code, 0)
        mock_enqueue.assert_not_called()
        mock_upload.assert_awaited_once()
        mock_print.assert_called_once_with("Facebook video upload submitted: demo.mp4")

    def test_dispatch_facebook_upload_note_with_schedule_enqueues_job(self):
        args = Namespace(
            platform="facebook",
            action="upload-note",
            account="brand",
            images=[Path("a.jpg")],
            title="Launch",
            note="copy",
            tags="tag1",
            schedule=datetime(2026, 3, 30, 20, 0, 0),
        )

        with patch(
            "sau_cli.enqueue_scheduled_job",
            return_value={
                "job_id": 1,
                "scheduled_local": "2026-03-30T20:00:00",
                "scheduled_timezone": "Asia/Shanghai",
                "scheduled_utc": "2026-03-30T12:00:00+00:00",
            },
        ) as mock_enqueue:
            with patch("sau_cli.upload_facebook_note", new=AsyncMock()) as mock_upload:
                with patch("builtins.print") as mock_print:
                    code = asyncio.run(sau_cli.dispatch(args))

        self.assertEqual(code, 0)
        mock_enqueue.assert_called_once()
        mock_upload.assert_not_awaited()
        mock_print.assert_called_once_with(
            "facebook upload-note scheduled: account=brand at 2026-03-30 20:00 Asia/Shanghai"
        )

    def test_enqueue_scheduled_job_rejects_past_schedule(self):
        db_path = Path("/tmp/publish_scheduler.sqlite3")
        now = datetime(2026, 3, 30, 12, 0, tzinfo=timezone.utc)

        with self.assertRaises(sau_cli.CliOperationError) as ctx:
            sau_cli.enqueue_scheduled_job(
                db_path=db_path,
                platform="instagram",
                account_name="brand",
                action="upload-note",
                payload={"title": "Launch"},
                raw_schedule=datetime(2026, 3, 30, 11, 0, 0),
                now=now,
                local_timezone=timezone.utc,
            )

        error = ctx.exception
        self.assertEqual(error.category, "schedule_error")
        self.assertEqual(error.platform, "instagram")
        self.assertEqual(error.action, "upload-note")
        self.assertIn("must be in the future", error.message)

    def test_normalize_schedule_for_storage_uses_zoneinfo_rules_when_available(self):
        winter = sau_cli.normalize_schedule_for_storage(
            datetime(2026, 1, 15, 12, 0, 0),
            local_timezone="America/New_York",
        )
        summer = sau_cli.normalize_schedule_for_storage(
            datetime(2026, 7, 15, 12, 0, 0),
            local_timezone="America/New_York",
        )

        self.assertEqual(winter["scheduled_timezone"], "America/New_York")
        self.assertEqual(winter["scheduled_utc"], "2026-01-15T17:00:00+00:00")
        self.assertEqual(summer["scheduled_timezone"], "America/New_York")
        self.assertEqual(summer["scheduled_utc"], "2026-07-15T16:00:00+00:00")

    def test_normalize_schedule_for_storage_rejects_ambiguous_local_time(self):
        with self.assertRaises(ValueError) as ctx:
            sau_cli.normalize_schedule_for_storage(
                datetime(2026, 11, 1, 1, 30, 0),
                local_timezone=ZoneInfo("America/New_York"),
            )

        self.assertIn("ambiguous", str(ctx.exception))

    def test_normalize_schedule_for_storage_rejects_nonexistent_local_time(self):
        with self.assertRaises(ValueError) as ctx:
            sau_cli.normalize_schedule_for_storage(
                datetime(2026, 3, 8, 2, 30, 0),
                local_timezone=ZoneInfo("America/New_York"),
            )

        self.assertIn("does not exist", str(ctx.exception))

    def test_enqueue_scheduled_job_surfaces_schedule_error_for_ambiguous_local_time(self):
        with self.assertRaises(sau_cli.CliOperationError) as ctx:
            sau_cli.enqueue_scheduled_job(
                db_path=Path("/tmp/publish_scheduler.sqlite3"),
                platform="instagram",
                account_name="brand",
                action="upload-note",
                payload={"title": "Launch"},
                raw_schedule=datetime(2026, 11, 1, 1, 30, 0),
                now=datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc),
                local_timezone=ZoneInfo("America/New_York"),
            )

        error = ctx.exception
        self.assertEqual(error.category, "schedule_error")
        self.assertEqual(error.platform, "instagram")
        self.assertEqual(error.action, "upload-note")
        self.assertIn("ambiguous", error.message)
        self.assertIn("choose an unambiguous local time", error.next_action)
