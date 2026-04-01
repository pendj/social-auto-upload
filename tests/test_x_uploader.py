import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, MagicMock, patch

from uploader.overseas_common import CliOperationError, XImagePostRequest, XTextPostRequest, XVideoPostRequest
from uploader.x_uploader import main as x_main


class XAccountTests(unittest.TestCase):
    def test_login_x_account_persists_storage_state_after_browser_login(self):
        with TemporaryDirectory() as tmp_dir:
            account_file = Path(tmp_dir) / "x_brand.json"
            fake_playwright = MagicMock()
            fake_browser = AsyncMock()
            fake_context = AsyncMock()
            fake_page = AsyncMock()
            fake_page.url = "https://x.com/home"
            fake_browser.new_context.return_value = fake_context
            fake_context.new_page.return_value = fake_page
            fake_async_playwright = MagicMock()
            fake_async_playwright.__aenter__ = AsyncMock(return_value=fake_playwright)
            fake_async_playwright.__aexit__ = AsyncMock(return_value=None)

            with patch("uploader.x_uploader.main.resolve_account_file", return_value=account_file):
                with patch("uploader.x_uploader.main.async_playwright", return_value=fake_async_playwright):
                    with patch("uploader.x_uploader.main._launch_browser", new=AsyncMock(return_value=fake_browser)):
                        with patch("uploader.x_uploader.main._page_requires_login", new=AsyncMock(return_value=False)):
                            with patch("uploader.x_uploader.main._open_compose_entry", new=AsyncMock()) as mock_compose:
                                result = asyncio.run(x_main.login_x_account("brand"))

        self.assertTrue(result["success"])
        self.assertEqual(result["account_file"], str(account_file))
        fake_context.storage_state.assert_awaited_once_with(path=str(account_file))
        mock_compose.assert_awaited_once_with(fake_page)

    def test_check_x_account_returns_false_when_cookie_file_missing(self):
        with TemporaryDirectory() as tmp_dir:
            account_file = Path(tmp_dir) / "x_brand.json"
            with patch("uploader.x_uploader.main.resolve_account_file", return_value=account_file):
                self.assertFalse(asyncio.run(x_main.check_x_account("brand")))

    def test_open_authenticated_context_uses_storage_state_file(self):
        with TemporaryDirectory() as tmp_dir:
            account_file = Path(tmp_dir) / "x_brand.json"
            account_file.write_text("{}", encoding="utf-8")
            fake_playwright_driver = AsyncMock()
            fake_browser = AsyncMock()
            fake_context = AsyncMock()
            fake_page = AsyncMock()
            fake_page.url = "https://x.com/home"
            fake_browser.new_context.return_value = fake_context
            fake_context.new_page.return_value = fake_page
            fake_async_playwright = MagicMock()
            fake_async_playwright.start = AsyncMock(return_value=fake_playwright_driver)

            with patch("uploader.x_uploader.main.resolve_account_file", return_value=account_file):
                with patch("uploader.x_uploader.main.async_playwright", return_value=fake_async_playwright):
                    with patch("uploader.x_uploader.main._launch_browser", new=AsyncMock(return_value=fake_browser)):
                        with patch("uploader.x_uploader.main._page_requires_login", new=AsyncMock(return_value=False)):
                            playwright, browser, context, page = asyncio.run(
                                x_main._open_authenticated_context("brand", action="check")
                            )

        self.assertIs(playwright, fake_playwright_driver)
        self.assertIs(browser, fake_browser)
        self.assertIs(context, fake_context)
        self.assertIs(page, fake_page)
        fake_browser.new_context.assert_awaited_once_with(storage_state=str(account_file))

    def test_check_x_account_validates_compose_entry_with_saved_state(self):
        with TemporaryDirectory() as tmp_dir:
            account_file = Path(tmp_dir) / "x_brand.json"
            account_file.write_text("{}", encoding="utf-8")

            with patch("uploader.x_uploader.main.resolve_account_file", return_value=account_file):
                with patch(
                    "uploader.x_uploader.main._open_authenticated_context",
                    new=AsyncMock(return_value=("pw", "browser", "context", "page")),
                ) as mock_open:
                    with patch("uploader.x_uploader.main._open_compose_entry", new=AsyncMock()) as mock_compose:
                        with patch("uploader.x_uploader.main._close_playwright_context", new=AsyncMock()):
                            with patch("uploader.x_uploader.main._close_browser", new=AsyncMock()):
                                with patch("uploader.x_uploader.main._close_playwright", new=AsyncMock()):
                                    result = asyncio.run(x_main.check_x_account("brand"))

        self.assertTrue(result)
        mock_open.assert_awaited_once_with("brand", action="check")
        mock_compose.assert_awaited_once_with("page")

    def test_login_x_account_normalizes_browser_failures_as_auth_error(self):
        fake_async_playwright = MagicMock()
        fake_async_playwright.__aenter__ = AsyncMock(return_value=MagicMock())
        fake_async_playwright.__aexit__ = AsyncMock(return_value=None)
        with TemporaryDirectory() as tmp_dir:
            account_file = Path(tmp_dir) / "x_brand.json"

            with patch("uploader.x_uploader.main.resolve_account_file", return_value=account_file):
                with patch("uploader.x_uploader.main.async_playwright", return_value=fake_async_playwright):
                    with patch(
                        "uploader.x_uploader.main._launch_browser",
                        new=AsyncMock(side_effect=RuntimeError("session expired")),
                    ):
                        with self.assertRaises(CliOperationError) as ctx:
                            asyncio.run(x_main.login_x_account("brand"))

        self.assertEqual(ctx.exception.category, "auth_error")
        self.assertEqual(ctx.exception.action, "login")
        self.assertTrue(ctx.exception.retryable)
        self.assertEqual(ctx.exception.next_action, "rerun sau x login --account brand")

    def test_check_x_account_returns_false_when_saved_session_is_invalid(self):
        with TemporaryDirectory() as tmp_dir:
            account_file = Path(tmp_dir) / "x_brand.json"
            account_file.write_text("{}", encoding="utf-8")
            auth_error = CliOperationError(
                category="auth_error",
                platform="x",
                action="check",
                account_name="brand",
                retryable=True,
                next_action="rerun sau x login --account brand",
                message="saved session expired",
            )

            with patch("uploader.x_uploader.main.resolve_account_file", return_value=account_file):
                with patch(
                    "uploader.x_uploader.main._open_authenticated_context",
                    new=AsyncMock(side_effect=auth_error),
                ):
                    self.assertFalse(asyncio.run(x_main.check_x_account("brand")))


class XPostingValidationTests(unittest.TestCase):
    def test_post_text_requires_non_empty_text(self):
        request = XTextPostRequest(account_name="brand", text=" ")

        with self.assertRaises(CliOperationError) as ctx:
            asyncio.run(x_main.post_x_text(request))

        self.assertEqual(ctx.exception.category, "publish_error")
        self.assertEqual(ctx.exception.action, "post-text")

    def test_post_images_accepts_empty_text_with_valid_image_count(self):
        with TemporaryDirectory() as tmp_dir:
            image = Path(tmp_dir) / "a.jpg"
            image.write_bytes(b"img")
            request = XImagePostRequest(account_name="brand", image_files=[image], text="")

            with patch(
                "uploader.x_uploader.main._post_with_context",
                new=AsyncMock(return_value={"post_id": "1"}),
            ) as mock_post:
                result = asyncio.run(x_main.post_x_images(request))

        self.assertEqual(result["post_id"], "1")
        mock_post.assert_awaited_once()

    def test_post_images_rejects_more_than_four_images(self):
        with TemporaryDirectory() as tmp_dir:
            image_files: list[Path] = []
            for index in range(5):
                image = Path(tmp_dir) / f"{index}.jpg"
                image.write_bytes(b"img")
                image_files.append(image)

            request = XImagePostRequest(account_name="brand", image_files=image_files, text="launch")

            with self.assertRaises(CliOperationError) as ctx:
                asyncio.run(x_main.post_x_images(request))

        self.assertEqual(ctx.exception.category, "publish_error")
        self.assertEqual(ctx.exception.action, "post-images")

    def test_post_images_requires_existing_files(self):
        with TemporaryDirectory() as tmp_dir:
            missing_file = Path(tmp_dir) / "missing-image.png"
            request = XImagePostRequest(
                account_name="brand",
                image_files=[missing_file],
                text="launch",
            )

            with self.assertRaises(CliOperationError) as ctx:
                asyncio.run(x_main.post_x_images(request))

        self.assertEqual(ctx.exception.category, "publish_error")
        self.assertEqual(ctx.exception.action, "post-images")

    def test_post_video_requires_existing_file(self):
        with TemporaryDirectory() as tmp_dir:
            missing_file = Path(tmp_dir) / "missing-clip.mp4"
            request = XVideoPostRequest(
                account_name="brand",
                video_file=missing_file,
                text="",
            )

            with self.assertRaises(CliOperationError) as ctx:
                asyncio.run(x_main.post_x_video(request))

        self.assertEqual(ctx.exception.category, "publish_error")
        self.assertEqual(ctx.exception.action, "post-video")

    def test_post_video_allows_empty_text_with_existing_file(self):
        with TemporaryDirectory() as tmp_dir:
            video = Path(tmp_dir) / "clip.mp4"
            video.write_bytes(b"video")
            request = XVideoPostRequest(account_name="brand", video_file=video, text="")

            with patch(
                "uploader.x_uploader.main._post_with_context",
                new=AsyncMock(return_value={"post_id": "video-1"}),
            ) as mock_post:
                result = asyncio.run(x_main.post_x_video(request))

        self.assertEqual(result["post_id"], "video-1")
        mock_post.assert_awaited_once()

    def test_post_with_context_reraises_existing_cli_operation_error(self):
        existing_error = CliOperationError(
            category="auth_error",
            platform="x",
            action="post-text",
            account_name="brand",
            retryable=True,
            next_action="rerun sau x login --account brand",
            message="saved session expired",
        )

        with patch(
            "uploader.x_uploader.main._open_authenticated_context",
            new=AsyncMock(side_effect=existing_error),
        ):
            with patch("uploader.x_uploader.main._close_playwright_context", new=AsyncMock()):
                with patch("uploader.x_uploader.main._close_browser", new=AsyncMock()):
                    with patch("uploader.x_uploader.main._close_playwright", new=AsyncMock()):
                        with self.assertRaises(CliOperationError) as ctx:
                            asyncio.run(
                                x_main._post_with_context(
                                    account_name="brand",
                                    action="post-text",
                                    text="launch",
                                )
                            )

        self.assertIs(ctx.exception, existing_error)

    def test_post_with_context_normalizes_compose_failures_as_capability_error(self):
        with patch(
            "uploader.x_uploader.main._open_authenticated_context",
            new=AsyncMock(return_value=("pw", "browser", "context", "page")),
        ):
            with patch(
                "uploader.x_uploader.main._open_compose_entry",
                new=AsyncMock(side_effect=RuntimeError("compose entry missing")),
            ):
                with patch("uploader.x_uploader.main._close_playwright_context", new=AsyncMock()):
                    with patch("uploader.x_uploader.main._close_browser", new=AsyncMock()):
                        with patch("uploader.x_uploader.main._close_playwright", new=AsyncMock()):
                            with self.assertRaises(CliOperationError) as ctx:
                                asyncio.run(
                                    x_main._post_with_context(
                                        account_name="brand",
                                        action="post-text",
                                        text="launch",
                                    )
                                )

        self.assertEqual(ctx.exception.category, "capability_error")
        self.assertEqual(ctx.exception.action, "post-text")
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(
            ctx.exception.next_action,
            "check whether the current X web compose flow changed",
        )
