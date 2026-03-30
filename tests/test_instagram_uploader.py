import asyncio
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from sau_cli import CliOperationError, InstagramNoteUploadRequest, InstagramVideoUploadRequest
from uploader.instagram_uploader import main as ig_main


class InstagramCaptionTests(unittest.TestCase):
    def test_build_caption_orders_title_body_and_tags(self):
        caption = ig_main.build_instagram_caption(
            title="Launch Day",
            body="Shipping the new build today",
            tags=["Product", "launch", "  "],
        )

        self.assertEqual(caption, "Launch Day\n\nShipping the new build today\n\n#Product #launch")

    def test_build_caption_omits_empty_parts(self):
        caption = ig_main.build_instagram_caption(title="Solo Title", body="", tags=[])
        self.assertEqual(caption, "Solo Title")


class InstagramCarouselValidationTests(unittest.TestCase):
    def test_validate_carousel_accepts_between_two_and_ten_items(self):
        paths = [Path(f"/tmp/img{i}.png") for i in range(2, 5)]
        result = ig_main.validate_carousel_items(paths)
        self.assertEqual(result, paths)

    def test_validate_carousel_rejects_too_many_items(self):
        paths = [Path(f"/tmp/img{i}.png") for i in range(0, 11)]
        with self.assertRaises(ValueError):
            ig_main.validate_carousel_items(paths)


class InstagramUploadGuardsTests(unittest.TestCase):
    def test_upload_video_raises_capability_error_without_staging(self):
        request = InstagramVideoUploadRequest(
            account_name="brand",
            video_file=Path("/tmp/video.mp4"),
            title="Launch",
            description="",
            tags=[],
            publish_date=0,
        )

        with self.assertRaises(CliOperationError) as ctx:
            asyncio.run(ig_main.upload_instagram_video(request))

        self.assertEqual(ctx.exception.category, "capability_error")
        self.assertFalse(ctx.exception.retryable)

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
        self.assertTrue(ctx.exception.retryable)
