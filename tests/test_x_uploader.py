import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from uploader.overseas_common import CliOperationError, XImagePostRequest, XTextPostRequest, XVideoPostRequest
from uploader.x_uploader import main as x_main


class XAccountTests(unittest.TestCase):
    def test_check_x_account_returns_false_when_cookie_file_missing(self):
        with TemporaryDirectory() as tmp_dir:
            account_file = Path(tmp_dir) / "x_brand.json"
            with patch("uploader.x_uploader.main.resolve_account_file", return_value=account_file):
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
