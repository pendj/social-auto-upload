import asyncio
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import sau_cli

try:
    CliOperationError = sau_cli.CliOperationError
except AttributeError:
    class CliOperationError(Exception):
        def __init__(self, category, platform, action, account_name, retryable, next_action, message):
            self.category = category
            self.platform = platform
            self.action = action
            self.account_name = account_name
            self.retryable = retryable
            self.next_action = next_action
            self.message = message

        def __str__(self):
            retry_hint = "retryable" if self.retryable else "not_retryable"
            return (
                f"{self.category}: platform={self.platform} action={self.action} "
                f"account={self.account_name} {retry_hint} - {self.message}. "
                f"Next: {self.next_action}"
            )

    sau_cli.CliOperationError = CliOperationError


class OverseasCliParserTests(unittest.TestCase):
    def test_tiktok_login_parser(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(["tiktok", "login", "--account", "brand"])
        self.assertEqual(args.platform, "tiktok")
        self.assertEqual(args.action, "login")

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

    def test_facebook_login_accepts_page_id(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(
            ["facebook", "login", "--account", "brand", "--page-id", "123456"]
        )
        self.assertEqual(args.page_id, "123456")

    def test_scheduler_run_due_parser(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(["scheduler", "run-due"])
        self.assertEqual(args.platform, "scheduler")
        self.assertEqual(args.action, "run-due")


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
        auth_error = CliOperationError(
            category="auth_error",
            platform="instagram",
            action="login",
            account_name="brand",
            retryable=True,
            next_action="rerun sau instagram login --account brand",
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
