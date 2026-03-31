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

        self.assertEqual(getattr(ctx.exception, "category", None), "capability_error")
        self.assertEqual(getattr(ctx.exception, "action", None), "upload-video")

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

        self.assertEqual(getattr(ctx.exception, "category", None), "capability_error")
        self.assertFalse(getattr(ctx.exception, "retryable", True))
