import asyncio
import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from uploader.instagram_uploader import main as ig_main
from uploader.overseas_common import (
    CliOperationError,
    InstagramNoteUploadRequest,
    InstagramVideoUploadRequest,
)


class InstagramCaptionTests(unittest.TestCase):
    def test_build_caption_combines_title_note_and_tags(self):
        caption = ig_main.build_instagram_caption("Launch", "Body", ["tag1", "tag2"])
        self.assertEqual(caption, "Launch\n\nBody\n\n#tag1 #tag2")


    def test_build_caption_omits_empty_note_and_tags(self):
        caption = ig_main.build_instagram_caption("Solo Title", "", [])
        self.assertEqual(caption, "Solo Title")

    def test_build_caption_ignores_whitespace_only_title(self):
        caption = ig_main.build_instagram_caption("   ", "Body", ["tag1"])
        self.assertEqual(caption, "Body\n\n#tag1")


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

    def test_build_instagram_carousel_request_uses_child_container_ids(self):
        request = InstagramNoteUploadRequest(
            account_name="brand",
            image_files=[],
            title="Title",
            note="Body",
            tags=[],
            publish_date=0,
        )
        payload = ig_main.build_instagram_carousel_request(
            request,
            child_container_ids=["child-1", "child-2"],
        )

        self.assertEqual(payload["media_type"], "CAROUSEL")
        self.assertEqual(payload["children"], ["child-1", "child-2"])

    def test_build_instagram_video_request_uses_video_url(self):
        request = InstagramVideoUploadRequest(
            account_name="brand",
            video_file=Path("/tmp/demo.mp4"),
            title="Launch",
            description="Body",
            tags=["tag1"],
            publish_date=0,
        )
        payload = ig_main.build_instagram_video_request(
            request,
            video_url="https://cdn/demo.mp4",
        )

        self.assertEqual(
            payload,
            {
                "media_type": "REELS",
                "video_url": "https://cdn/demo.mp4",
                "caption": "Launch\n\nBody\n\n#tag1",
            },
        )


class InstagramAuthFlowTests(unittest.TestCase):
    def test_login_instagram_account_persists_state_using_meta_flow(self):
        with TemporaryDirectory() as tmp_dir:
            account_file = Path(tmp_dir) / "instagram_brand.json"
            with patch("uploader.instagram_uploader.main.META_APP_ID", "app-id"):
                with patch("uploader.instagram_uploader.main.META_APP_SECRET", "app-secret"):
                    with patch(
                        "uploader.instagram_uploader.main.resolve_account_file",
                        return_value=account_file,
                        create=True,
                    ):
                        with patch("uploader.instagram_uploader.main.build_login_url", return_value="https://login"):
                            with patch("uploader.instagram_uploader.main.announce_login_url_and_try_open"):
                                with patch("uploader.instagram_uploader.main.wait_for_auth_code", return_value="auth-code"):
                                    with patch(
                                        "uploader.instagram_uploader.main.exchange_code_for_token",
                                        return_value={"access_token": "token", "expires_in": 3600},
                                    ):
                                        with patch(
                                            "uploader.instagram_uploader.main.fetch_instagram_profile",
                                            return_value={
                                                "user_id": "178414000",
                                                "account_type": "BUSINESS",
                                                "username": "brand_name",
                                            },
                                        ):
                                            result = asyncio.run(ig_main.login_instagram_account("brand"))
                        self.assertTrue(result["success"])
                        self.assertEqual(result["account_file"], str(account_file))
                        self.assertTrue(account_file.exists())
                        payload = json.loads(account_file.read_text(encoding="utf-8"))
                        self.assertEqual(payload["platform"], "instagram")
                        self.assertEqual(payload["account_name"], "brand")
                        self.assertEqual(payload["instagram_user_id"], "178414000")

    def test_check_instagram_account_normalizes_profile_mismatch_as_capability_error(self):
        with TemporaryDirectory() as tmp_dir:
            account_file = Path(tmp_dir) / "instagram_brand.json"
            account_file.write_text(
                json.dumps(
                    {
                        "platform": "instagram",
                        "account_name": "brand",
                        "login_mode": "meta_api",
                        "access_token": "token",
                        "expires_at": None,
                        "granted_scopes": [],
                        "instagram_user_id": "178414000",
                        "instagram_username": "brand_name",
                        "account_type": "BUSINESS",
                        "publish_mode": "managed",
                    }
                ),
                encoding="utf-8",
            )
            with patch(
                "uploader.instagram_uploader.main.resolve_account_file",
                return_value=account_file,
                create=True,
            ):
                with patch(
                    "uploader.instagram_uploader.main.fetch_instagram_profile",
                    return_value={"user_id": "999999"},
                ):
                    with self.assertRaises(CliOperationError) as ctx:
                        asyncio.run(ig_main.check_instagram_account("brand"))

        self.assertEqual(getattr(ctx.exception, "category", None), "capability_error")
        self.assertEqual(getattr(ctx.exception, "platform", None), "instagram")
        self.assertEqual(getattr(ctx.exception, "action", None), "check")
        self.assertFalse(getattr(ctx.exception, "retryable", True))


class InstagramUploadGuardTests(unittest.TestCase):
    def test_upload_video_checks_account_state_before_reporting_publish_error(self):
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

        self.assertEqual(getattr(ctx.exception, "category", None), "capability_error")
        self.assertEqual(getattr(ctx.exception, "action", None), "upload-video")

    @patch("uploader.instagram_uploader.main.publish_instagram_media")
    @patch("uploader.instagram_uploader.main.create_instagram_media_container")
    @patch("uploader.instagram_uploader.main._load_instagram_account_state")
    def test_upload_note_publishes_single_image_immediately(
        self,
        mock_state,
        mock_create,
        mock_publish,
    ):
        mock_state.return_value = {"access_token": "tok", "instagram_user_id": "1784"}
        mock_create.return_value = {"id": "container-1"}
        mock_publish.return_value = {"id": "publish-1"}

        with TemporaryDirectory() as tmp_dir:
            image = Path(tmp_dir) / "a.jpg"
            image.write_bytes(b"img")
            request = InstagramNoteUploadRequest(
                account_name="brand",
                image_files=[image],
                title="Launch",
                note="Body",
                tags=["tag1"],
                publish_date=0,
            )

            with patch.object(
                ig_main,
                "INSTAGRAM_MEDIA_PUBLIC_URL_MAP",
                {str(image.resolve()): "https://cdn.example.com/a.jpg"},
            ):
                result = asyncio.run(ig_main.upload_instagram_note(request))

        self.assertEqual(result["id"], "publish-1")
        mock_create.assert_called_once_with(
            instagram_user_id="1784",
            access_token="tok",
            payload={
                "image_url": "https://cdn.example.com/a.jpg",
                "caption": "Launch\n\nBody\n\n#tag1",
            },
        )
        mock_publish.assert_called_once_with(
            instagram_user_id="1784",
            access_token="tok",
            creation_id="container-1",
        )

    @patch("uploader.instagram_uploader.main.publish_instagram_media")
    @patch("uploader.instagram_uploader.main.create_instagram_media_container")
    @patch("uploader.instagram_uploader.main._load_instagram_account_state")
    def test_upload_note_publishes_carousel_immediately(
        self,
        mock_state,
        mock_create,
        mock_publish,
    ):
        mock_state.return_value = {"access_token": "tok", "instagram_user_id": "1784"}
        mock_create.side_effect = [
            {"id": "child-1"},
            {"id": "child-2"},
            {"id": "carousel-1"},
        ]
        mock_publish.return_value = {"id": "publish-1"}

        with TemporaryDirectory() as tmp_dir:
            first_image = Path(tmp_dir) / "a.jpg"
            second_image = Path(tmp_dir) / "b.jpg"
            first_image.write_bytes(b"img-a")
            second_image.write_bytes(b"img-b")
            request = InstagramNoteUploadRequest(
                account_name="brand",
                image_files=[first_image, second_image],
                title="Launch",
                note="Body",
                tags=["tag1"],
                publish_date=0,
            )

            with patch.object(
                ig_main,
                "INSTAGRAM_MEDIA_PUBLIC_URL_MAP",
                {
                    str(first_image.resolve()): "https://cdn.example.com/a.jpg",
                    str(second_image.resolve()): "https://cdn.example.com/b.jpg",
                },
            ):
                result = asyncio.run(ig_main.upload_instagram_note(request))

        self.assertEqual(result["id"], "publish-1")
        self.assertEqual(mock_create.call_count, 3)
        self.assertEqual(
            mock_create.call_args_list[0].kwargs,
            {
                "instagram_user_id": "1784",
                "access_token": "tok",
                "payload": {
                    "image_url": "https://cdn.example.com/a.jpg",
                    "is_carousel_item": True,
                },
            },
        )
        self.assertEqual(
            mock_create.call_args_list[1].kwargs,
            {
                "instagram_user_id": "1784",
                "access_token": "tok",
                "payload": {
                    "image_url": "https://cdn.example.com/b.jpg",
                    "is_carousel_item": True,
                },
            },
        )
        self.assertEqual(
            mock_create.call_args_list[2].kwargs,
            {
                "instagram_user_id": "1784",
                "access_token": "tok",
                "payload": {
                    "media_type": "CAROUSEL",
                    "children": ["child-1", "child-2"],
                    "caption": "Launch\n\nBody\n\n#tag1",
                },
            },
        )
        mock_publish.assert_called_once_with(
            instagram_user_id="1784",
            access_token="tok",
            creation_id="carousel-1",
        )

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

        self.assertEqual(getattr(ctx.exception, "category", None), "schedule_error")
        self.assertFalse(getattr(ctx.exception, "retryable", True))

    @patch("uploader.instagram_uploader.main.publish_instagram_media")
    @patch("uploader.instagram_uploader.main.create_instagram_media_container")
    @patch("uploader.instagram_uploader.main._load_instagram_account_state")
    def test_upload_video_publishes_immediately(
        self,
        mock_state,
        mock_create,
        mock_publish,
    ):
        mock_state.return_value = {"access_token": "tok", "instagram_user_id": "1784"}
        mock_create.return_value = {"id": "container-1"}
        mock_publish.return_value = {"id": "publish-1"}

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

            with patch.object(
                ig_main,
                "INSTAGRAM_MEDIA_PUBLIC_URL_MAP",
                {str(video_file.resolve()): "https://cdn.example.com/a.mp4"},
            ):
                result = asyncio.run(ig_main.upload_instagram_video(request))

        self.assertEqual(result["id"], "publish-1")
        mock_create.assert_called_once_with(
            instagram_user_id="1784",
            access_token="tok",
            payload={
                "media_type": "REELS",
                "video_url": "https://cdn.example.com/a.mp4",
                "caption": "Launch",
            },
        )
        mock_publish.assert_called_once_with(
            instagram_user_id="1784",
            access_token="tok",
            creation_id="container-1",
        )

    @patch("uploader.instagram_uploader.main._load_instagram_account_state")
    def test_upload_note_raises_capability_error_when_public_media_config_missing(self, mock_state):
        mock_state.return_value = {"access_token": "tok", "instagram_user_id": "1784"}

        with TemporaryDirectory() as tmp_dir:
            image_file = Path(tmp_dir) / "image.jpg"
            image_file.write_bytes(b"image")
            request = InstagramNoteUploadRequest(
                account_name="brand",
                image_files=[image_file],
                title="Launch",
                note="Body",
                tags=["tag1"],
                publish_date=0,
            )

            with patch.object(ig_main, "INSTAGRAM_MEDIA_PUBLIC_URL_MAP", {}):
                with self.assertRaises(CliOperationError) as ctx:
                    asyncio.run(ig_main.upload_instagram_note(request))

        self.assertEqual(getattr(ctx.exception, "category", None), "capability_error")
        self.assertEqual(getattr(ctx.exception, "action", None), "upload-note")
        self.assertIn("INSTAGRAM_MEDIA_PUBLIC_URL_MAP", getattr(ctx.exception, "message", ""))

    @patch("uploader.instagram_uploader.main.create_instagram_media_container")
    @patch("uploader.instagram_uploader.main._load_instagram_account_state")
    def test_upload_video_normalizes_meta_auth_failures(self, mock_state, mock_create):
        mock_state.return_value = {"access_token": "tok", "instagram_user_id": "1784"}
        mock_create.side_effect = RuntimeError("access token expired")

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

            with patch.object(
                ig_main,
                "INSTAGRAM_MEDIA_PUBLIC_URL_MAP",
                {str(video_file.resolve()): "https://cdn.example.com/a.mp4"},
            ):
                with self.assertRaises(CliOperationError) as ctx:
                    asyncio.run(ig_main.upload_instagram_video(request))

        self.assertEqual(getattr(ctx.exception, "category", None), "auth_error")
        self.assertEqual(getattr(ctx.exception, "action", None), "upload-video")

    @patch("uploader.instagram_uploader.main.create_instagram_media_container")
    @patch("uploader.instagram_uploader.main._load_instagram_account_state")
    def test_upload_note_normalizes_meta_capability_failures(self, mock_state, mock_create):
        mock_state.return_value = {"access_token": "tok", "instagram_user_id": "1784"}
        mock_create.side_effect = RuntimeError("instagram account state missing instagram_user_id target")

        with TemporaryDirectory() as tmp_dir:
            image_file = Path(tmp_dir) / "image.jpg"
            image_file.write_bytes(b"image")
            request = InstagramNoteUploadRequest(
                account_name="brand",
                image_files=[image_file],
                title="Launch",
                note="Body",
                tags=["tag1"],
                publish_date=0,
            )

            with patch.object(
                ig_main,
                "INSTAGRAM_MEDIA_PUBLIC_URL_MAP",
                {str(image_file.resolve()): "https://cdn.example.com/a.jpg"},
            ):
                with self.assertRaises(CliOperationError) as ctx:
                    asyncio.run(ig_main.upload_instagram_note(request))

        self.assertEqual(getattr(ctx.exception, "category", None), "capability_error")
        self.assertEqual(getattr(ctx.exception, "action", None), "upload-note")
