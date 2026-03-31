import asyncio
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import sau_cli


class OverseasCliParserTests(unittest.TestCase):
    def test_tiktok_login_parser(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(["tiktok", "login", "--account", "brand"])
        self.assertEqual(args.platform, "tiktok")
        self.assertEqual(args.action, "login")
        self.assertEqual(args.account, "brand")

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
