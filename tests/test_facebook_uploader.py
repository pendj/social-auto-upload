import asyncio
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from uploader.facebook_uploader import main as fb_main
from uploader.overseas_common import (
    CliOperationError,
    FacebookNoteUploadRequest,
    FacebookVideoUploadRequest,
)


class FacebookCaptionTests(unittest.TestCase):
    def test_build_facebook_caption_combines_title_note_and_tags(self):
        caption = fb_main.build_facebook_caption("Launch", "Body", ["tag1"])
        self.assertEqual(caption, "Launch\n\nBody\n\n#tag1")


class FacebookPayloadTests(unittest.TestCase):
    def test_build_facebook_photo_payloads_marks_single_photo_published_with_caption(self):
        request = FacebookNoteUploadRequest(
            account_name="brand",
            image_files=[],
            title="Launch",
            note="Body",
            tags=["tag1"],
            publish_date=0,
        )
        payloads = fb_main.build_facebook_photo_payloads(
            request,
            image_sources=[Path("/tmp/a.jpg")],
        )

        self.assertEqual(
            payloads,
            [
                {
                    "source": Path("/tmp/a.jpg"),
                    "caption": "Launch\n\nBody\n\n#tag1",
                    "published": True,
                }
            ],
        )

    def test_build_facebook_photo_payloads_marks_intermediate_photos_unpublished(self):
        request = FacebookNoteUploadRequest(
            account_name="brand",
            image_files=[],
            title="Launch",
            note="Body",
            tags=["tag1"],
            publish_date=0,
        )
        payloads = fb_main.build_facebook_photo_payloads(
            request,
            image_sources=[Path("/tmp/a.jpg"), Path("/tmp/b.jpg")],
        )

        self.assertFalse(payloads[0]["published"])
        self.assertEqual(payloads[0]["source"], Path("/tmp/a.jpg"))
        self.assertEqual(payloads[1]["source"], Path("/tmp/b.jpg"))
        self.assertEqual(payloads[-1]["caption"], "Launch\n\nBody\n\n#tag1")


class FacebookUploadTests(unittest.TestCase):
    @patch("uploader.facebook_uploader.main.publish_facebook_photo")
    @patch("uploader.facebook_uploader.main._load_facebook_account_state")
    def test_upload_note_publishes_single_photo_immediately(self, mock_state, mock_publish):
        mock_state.return_value = {
            "platform": "facebook",
            "account_name": "brand",
            "user_access_token": "user-token",
            "page_id": "123",
            "page_access_token": "tok",
        }
        mock_publish.return_value = {"post_id": "123_456"}

        with TemporaryDirectory() as tmp_dir:
            image = Path(tmp_dir) / "a.jpg"
            image.write_bytes(b"img")
            request = FacebookNoteUploadRequest(
                account_name="brand",
                image_files=[image],
                title="Launch",
                note="Body",
                tags=["tag1"],
                publish_date=0,
            )

            result = asyncio.run(fb_main.upload_facebook_note(request))

        self.assertEqual(result, {"post_id": "123_456"})
        mock_publish.assert_called_once_with(
            page_id="123",
            page_access_token="tok",
            payload={
                "source": image.resolve(),
                "caption": "Launch\n\nBody\n\n#tag1",
                "published": True,
            },
        )

    @patch("uploader.facebook_uploader.main._publish_facebook_multi_photo_post")
    @patch("uploader.facebook_uploader.main.publish_facebook_photo")
    @patch("uploader.facebook_uploader.main._load_facebook_account_state")
    def test_upload_note_publishes_multi_photo_post_immediately(
        self,
        mock_state,
        mock_publish_photo,
        mock_publish_post,
    ):
        mock_state.return_value = {
            "platform": "facebook",
            "account_name": "brand",
            "user_access_token": "user-token",
            "page_id": "123",
            "page_access_token": "tok",
        }
        mock_publish_photo.side_effect = [{"id": "media-1"}, {"id": "media-2"}]
        mock_publish_post.return_value = {"id": "123_789"}

        with TemporaryDirectory() as tmp_dir:
            first_image = Path(tmp_dir) / "a.jpg"
            second_image = Path(tmp_dir) / "b.jpg"
            first_image.write_bytes(b"img-a")
            second_image.write_bytes(b"img-b")
            request = FacebookNoteUploadRequest(
                account_name="brand",
                image_files=[first_image, second_image],
                title="Launch",
                note="Body",
                tags=["tag1"],
                publish_date=0,
            )

            result = asyncio.run(fb_main.upload_facebook_note(request))

        self.assertEqual(result, {"id": "123_789"})
        self.assertEqual(mock_publish_photo.call_count, 2)
        self.assertEqual(
            mock_publish_photo.call_args_list[0].kwargs,
            {
                "page_id": "123",
                "page_access_token": "tok",
                "payload": {"source": first_image.resolve(), "published": False},
            },
        )
        self.assertEqual(
            mock_publish_photo.call_args_list[1].kwargs,
            {
                "page_id": "123",
                "page_access_token": "tok",
                "payload": {"source": second_image.resolve(), "published": False},
            },
        )
        mock_publish_post.assert_called_once_with(
            page_id="123",
            page_access_token="tok",
            media_ids=["media-1", "media-2"],
            caption="Launch\n\nBody\n\n#tag1",
        )

    @patch("uploader.facebook_uploader.main.publish_facebook_video")
    @patch("uploader.facebook_uploader.main._load_facebook_account_state")
    def test_upload_video_publishes_immediately(self, mock_state, mock_publish):
        mock_state.return_value = {
            "platform": "facebook",
            "account_name": "brand",
            "user_access_token": "user-token",
            "page_id": "123",
            "page_access_token": "tok",
        }
        mock_publish.return_value = {"id": "video-1"}

        with TemporaryDirectory() as tmp_dir:
            video = Path(tmp_dir) / "demo.mp4"
            video.write_bytes(b"video")
            request = FacebookVideoUploadRequest(
                account_name="brand",
                video_file=video,
                title="Launch",
                description="Body",
                tags=["tag1"],
                publish_date=0,
            )

            result = asyncio.run(fb_main.upload_facebook_video(request))

        self.assertEqual(result, {"id": "video-1"})
        mock_publish.assert_called_once_with(
            page_id="123",
            page_access_token="tok",
            payload={
                "source": video.resolve(),
                "description": "Launch\n\nBody\n\n#tag1",
            },
        )

    def test_upload_note_raises_schedule_error_for_future_publish(self):
        future_time = datetime.now() + timedelta(days=1)
        request = FacebookNoteUploadRequest(
            account_name="brand",
            image_files=[Path("/tmp/img1.png")],
            title="Launch",
            note="Body",
            tags=["tag1"],
            publish_date=future_time,
        )

        with self.assertRaises(CliOperationError) as ctx:
            asyncio.run(fb_main.upload_facebook_note(request))

        self.assertEqual(ctx.exception.category, "schedule_error")
        self.assertFalse(ctx.exception.retryable)

    def test_upload_video_raises_schedule_error_for_future_publish(self):
        future_time = datetime.now() + timedelta(days=1)
        request = FacebookVideoUploadRequest(
            account_name="brand",
            video_file=Path("/tmp/demo.mp4"),
            title="Launch",
            description="Body",
            tags=["tag1"],
            publish_date=future_time,
        )

        with self.assertRaises(CliOperationError) as ctx:
            asyncio.run(fb_main.upload_facebook_video(request))

        self.assertEqual(ctx.exception.category, "schedule_error")
        self.assertFalse(ctx.exception.retryable)


if __name__ == "__main__":
    unittest.main()
