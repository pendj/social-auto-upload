import asyncio
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from sau_cli import CliOperationError, InstagramNoteUploadRequest, InstagramVideoUploadRequest
from uploader.instagram_uploader import main as ig_main


class InstagramCaptionTests(unittest.TestCase):
    def test_build_caption_combines_title_note_and_tags(self):
        caption = ig_main.build_instagram_caption("Launch", "Body", ["tag1", "tag2"])
        self.assertEqual(caption, "Launch\n\nBody\n\n#tag1 #tag2")


    def test_build_caption_omits_empty_note_and_tags(self):
        caption = ig_main.build_instagram_caption("Solo Title", "", [])
        self.assertEqual(caption, "Solo Title")


class InstagramPayloadTests(unittest.TestCase):
    def test_build_instagram_note_request_uses_single_image_payload_for_one_image(self):
        request = InstagramNoteUploadRequest(
            account_name="brand",
            image_files=[],
            title="Launch",
            note="Body",
            tags=["tag1"],
            publish_date=0,
        )
        payload = ig_main.build_instagram_note_request(
            request,
            image_urls=["https://cdn/a.jpg"],
        )

        self.assertEqual(
            payload,
            {
                "image_url": "https://cdn/a.jpg",
                "caption": "Launch\n\nBody\n\n#tag1",
            },
        )

    def test_build_instagram_note_request_uses_carousel_for_multiple_images(self):
        request = InstagramNoteUploadRequest(
            account_name="brand",
            image_files=[],
            title="Title",
            note="Body",
            tags=[],
            publish_date=0,
        )
        payload = ig_main.build_instagram_note_request(
            request,
            image_urls=["https://cdn/a.jpg", "https://cdn/b.jpg"],
        )

        self.assertEqual(payload["media_type"], "CAROUSEL")
        self.assertEqual(payload["children"], ["https://cdn/a.jpg", "https://cdn/b.jpg"])


class InstagramUploadGuardTests(unittest.TestCase):
    def test_upload_video_checks_account_state_before_reporting_staging_gap(self):
        request = InstagramVideoUploadRequest(
            account_name="brand",
            video_file=Path("/tmp/video.mp4"),
            title="Launch",
            description="",
            tags=[],
            publish_date=0,
        )

        with patch(
            "uploader.instagram_uploader.main._load_instagram_account_state",
            side_effect=RuntimeError("instagram account state missing instagram_user_id target"),
        ):
            with self.assertRaises(CliOperationError) as ctx:
                asyncio.run(ig_main.upload_instagram_video(request))

        self.assertEqual(ctx.exception.category, "capability_error")
        self.assertEqual(ctx.exception.action, "upload-video")

    def test_upload_note_raises_schedule_error_for_future_publish(self):
        future_time = datetime.now() + timedelta(days=1)
        request = InstagramNoteUploadRequest(
            account_name="brand",
            image_files=[Path("/tmp/img1.png"), Path("/tmp/img2.png")],
            title="Launch",
            note="",
            tags=[],
            publish_date=future_time,
        )

        with self.assertRaises(CliOperationError) as ctx:
            asyncio.run(ig_main.upload_instagram_note(request))

        self.assertEqual(ctx.exception.category, "schedule_error")
        self.assertFalse(ctx.exception.retryable)

    def test_upload_video_raises_capability_error_without_staging_after_account_check(self):
        with TemporaryDirectory() as tmp_dir:
            video_file = Path(tmp_dir) / "video.mp4"
            video_file.write_bytes(b"video")
            request = InstagramVideoUploadRequest(
                account_name="brand",
                video_file=video_file,
                title="Launch",
                description="",
                tags=[],
                publish_date=0,
            )

            with patch(
                "uploader.instagram_uploader.main._load_instagram_account_state",
                return_value={"access_token": "tok", "instagram_user_id": "1784"},
            ):
                with self.assertRaises(CliOperationError) as ctx:
                    asyncio.run(ig_main.upload_instagram_video(request))

        self.assertEqual(ctx.exception.category, "capability_error")
        self.assertFalse(ctx.exception.retryable)
