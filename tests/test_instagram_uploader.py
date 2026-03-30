import asyncio
import unittest
from datetime import datetime
from pathlib import Path

from sau_cli import CliOperationError, InstagramNoteUploadRequest, InstagramVideoUploadRequest
from uploader.instagram_uploader.main import (
    build_instagram_caption,
    build_instagram_note_request,
    upload_instagram_video,
)


class InstagramUploaderTests(unittest.TestCase):
    def test_build_instagram_caption_combines_title_note_and_tags(self):
        caption = build_instagram_caption("Launch", "Body", ["tag1", "tag2"])
        self.assertEqual(caption, "Launch\n\nBody\n\n#tag1 #tag2")

    def test_build_instagram_note_request_uses_carousel_for_multiple_images(self):
        request = InstagramNoteUploadRequest(
            account_name="brand",
            image_files=[],
            title="Title",
            note="Body",
            tags=[],
            publish_date=0,
        )
        payload = build_instagram_note_request(
            request,
            image_urls=["https://cdn/a.jpg", "https://cdn/b.jpg"],
        )
        self.assertEqual(payload["media_type"], "CAROUSEL")

    def test_upload_instagram_video_rejects_scheduled_publish_until_scheduler_task(self):
        request = InstagramVideoUploadRequest(
            account_name="brand",
            video_file=Path("demo.mp4"),
            title="Launch",
            description="Body",
            tags=["tag1"],
            publish_date=datetime(2026, 3, 30, 20, 0),
        )

        with self.assertRaises(CliOperationError) as ctx:
            asyncio.run(upload_instagram_video(request))

        self.assertEqual(ctx.exception.category, "schedule_error")
        self.assertEqual(ctx.exception.platform, "instagram")
        self.assertEqual(ctx.exception.action, "upload-video")


if __name__ == "__main__":
    unittest.main()
