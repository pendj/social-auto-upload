import json
import socket
import tempfile
import threading
import time
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.request import urlopen
from urllib.parse import parse_qs, urlparse

from uploader.meta_api.auth import (
    FACEBOOK_LOGIN_SCOPES,
    INSTAGRAM_LOGIN_SCOPES,
    announce_login_url_and_try_open,
    build_login_url,
    wait_for_auth_code,
)
from uploader.meta_api.client import (
    create_instagram_media_container,
    exchange_code_for_token,
    fetch_facebook_pages,
    fetch_instagram_profile,
    publish_facebook_photo,
    publish_facebook_video,
    publish_instagram_media,
)
from uploader.meta_api.runtime import (
    build_instagram_account_state,
    choose_facebook_page,
    get_facebook_publish_target,
    get_instagram_publish_target,
    save_account_state,
    validate_facebook_account_state,
    validate_instagram_account_state,
)


class MetaRuntimeTests(unittest.TestCase):
    def test_choose_facebook_page_prefers_explicit_page_id(self):
        pages = [
            {"id": "1", "name": "One", "access_token": "tok1"},
            {"id": "2", "name": "Two", "access_token": "tok2"},
        ]
        selected = choose_facebook_page(pages, page_id="2")
        self.assertEqual(selected["id"], "2")

    def test_save_account_state_writes_json(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            account_file = Path(tmp_dir) / "instagram_brand.json"
            save_account_state(account_file, {"platform": "instagram", "account_name": "brand"})
            payload = json.loads(account_file.read_text(encoding="utf-8"))

        self.assertEqual(payload["platform"], "instagram")

    def test_validate_instagram_account_state_rejects_non_professional_accounts(self):
        with self.assertRaisesRegex(Exception, "Business or Creator"):
            validate_instagram_account_state(
                {
                    "platform": "instagram",
                    "account_name": "brand",
                    "access_token": "tok",
                    "instagram_user_id": "1784",
                    "account_type": "PERSONAL",
                }
            )

    def test_choose_facebook_page_requires_page_id_when_multiple_candidates(self):
        pages = [
            {"id": "1", "name": "One", "access_token": "tok1"},
            {"id": "2", "name": "Two", "access_token": "tok2"},
        ]
        with self.assertRaisesRegex(Exception, "requires --page-id"):
            choose_facebook_page(pages)

    def test_build_instagram_account_state_sets_meta_login_mode(self):
        payload = build_instagram_account_state(
            account_name="brand",
            access_token="tok",
            instagram_user_id="1784",
            account_type="business",
            expires_in=120,
        )
        self.assertEqual(payload["login_mode"], "meta_api")
        self.assertEqual(payload["account_type"], "BUSINESS")
        self.assertIsInstance(payload["expires_at"], str)

    def test_validate_facebook_account_state_requires_page_target(self):
        with self.assertRaisesRegex(Exception, "missing page_id target"):
            validate_facebook_account_state(
                {
                    "platform": "facebook",
                    "account_name": "brand",
                    "user_access_token": "tok",
                    "page_access_token": "page-tok",
                }
            )

    def test_get_instagram_publish_target_returns_user_id_and_token(self):
        target = get_instagram_publish_target(
            {
                "platform": "instagram",
                "account_name": "brand",
                "access_token": "tok",
                "instagram_user_id": "1784",
                "account_type": "BUSINESS",
            }
        )

        self.assertEqual(target, ("1784", "tok"))

    def test_get_instagram_publish_target_requires_instagram_user_id(self):
        with self.assertRaisesRegex(RuntimeError, "missing instagram_user_id target"):
            get_instagram_publish_target(
                {
                    "platform": "instagram",
                    "account_name": "brand",
                    "access_token": "tok",
                    "account_type": "BUSINESS",
                }
            )

    def test_get_facebook_publish_target_returns_page_id_and_page_access_token(self):
        target = get_facebook_publish_target(
            {
                "platform": "facebook",
                "account_name": "brand",
                "user_access_token": "user-tok",
                "page_id": "123",
                "page_access_token": "page-tok",
            }
        )

        self.assertEqual(target, ("123", "page-tok"))

    def test_get_facebook_publish_target_requires_page_access_token(self):
        with self.assertRaisesRegex(RuntimeError, "missing page_access_token target"):
            get_facebook_publish_target(
                {
                    "platform": "facebook",
                    "account_name": "brand",
                    "user_access_token": "user-tok",
                    "page_id": "123",
                }
            )


class MetaAuthTests(unittest.TestCase):
    def test_build_login_url_contains_client_id_redirect_uri_and_state(self):
        url = build_login_url(
            app_id="123",
            redirect_uri="http://127.0.0.1:18080/meta/callback",
            scopes=["pages_show_list"],
            state="abc",
        )
        parsed = urlparse(url)
        query = parse_qs(parsed.query)

        self.assertEqual(query["client_id"], ["123"])
        self.assertEqual(query["redirect_uri"], ["http://127.0.0.1:18080/meta/callback"])
        self.assertEqual(query["state"], ["abc"])

    def test_login_scope_constants_match_phase1_contract(self):
        self.assertEqual(
            INSTAGRAM_LOGIN_SCOPES,
            ["instagram_business_basic", "instagram_business_content_publish"],
        )
        self.assertEqual(
            FACEBOOK_LOGIN_SCOPES,
            ["pages_show_list", "pages_manage_posts", "pages_read_engagement"],
        )

    @patch("uploader.meta_api.auth.webbrowser.open", return_value=False)
    def test_announce_login_url_prints_fallback_hint_when_browser_not_opened(self, _mock_open):
        out = StringIO()
        opened = announce_login_url_and_try_open("https://example.com/login", out=out)
        self.assertFalse(opened)
        message = out.getvalue()
        self.assertIn("Open this URL to continue Meta login", message)
        self.assertIn("Browser did not open automatically", message)

    def test_wait_for_auth_code_reads_code_from_local_callback(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            host, port = probe.getsockname()

        def _send_callback() -> None:
            time.sleep(0.1)
            with urlopen(f"http://{host}:{port}/meta/callback?code=demo-code", timeout=2):
                pass

        sender = threading.Thread(target=_send_callback, daemon=True)
        sender.start()

        code = wait_for_auth_code(host=host, port=port, path="/meta/callback", timeout=3)
        sender.join(timeout=1)
        self.assertEqual(code, "demo-code")


class MetaClientTests(unittest.TestCase):
    @patch("uploader.meta_api.client.requests.post")
    def test_exchange_code_for_token_uses_meta_oauth_endpoint(self, mock_post):
        response = MagicMock()
        response.json.return_value = {"access_token": "tok", "expires_in": 3600}
        mock_post.return_value = response

        payload = exchange_code_for_token(
            app_id="123",
            app_secret="secret",
            redirect_uri="http://127.0.0.1:18080/meta/callback",
            code="abc",
        )

        self.assertEqual(payload["access_token"], "tok")
        self.assertTrue(mock_post.call_args.args[0].endswith("/oauth/access_token"))

    @patch("uploader.meta_api.client.requests.get")
    def test_fetch_facebook_pages_hits_me_accounts_endpoint(self, mock_get):
        response = MagicMock()
        response.json.return_value = {"data": [{"id": "1", "access_token": "tok"}]}
        mock_get.return_value = response

        pages = fetch_facebook_pages("user-token")

        self.assertEqual(pages[0]["id"], "1")
        self.assertIn("/me/accounts", mock_get.call_args.args[0])

    @patch("uploader.meta_api.client.requests.get")
    def test_fetch_instagram_profile_returns_json(self, mock_get):
        response = MagicMock()
        response.json.return_value = {"user_id": "1784", "account_type": "BUSINESS"}
        mock_get.return_value = response

        profile = fetch_instagram_profile("ig-token")

        self.assertEqual(profile["user_id"], "1784")
        self.assertIn("graph.instagram.com", mock_get.call_args.args[0])

    @patch("uploader.meta_api.client.requests.post")
    def test_create_instagram_media_container_posts_expected_payload(self, mock_post):
        response = MagicMock()
        response.json.return_value = {"id": "1789"}
        mock_post.return_value = response

        container = create_instagram_media_container(
            instagram_user_id="1784",
            access_token="tok",
            payload={"image_url": "https://cdn/a.jpg", "caption": "Launch"},
        )

        self.assertEqual(container["id"], "1789")
        self.assertIn("/1784/media", mock_post.call_args.args[0])
        self.assertEqual(
            mock_post.call_args.kwargs["data"],
            {
                "image_url": "https://cdn/a.jpg",
                "caption": "Launch",
                "access_token": "tok",
            },
        )

    @patch("uploader.meta_api.client.requests.post")
    def test_create_instagram_media_container_requires_id_in_response(self, mock_post):
        response = MagicMock()
        response.json.return_value = {}
        mock_post.return_value = response

        with self.assertRaisesRegex(RuntimeError, "missing required field 'id'"):
            create_instagram_media_container(
                instagram_user_id="1784",
                access_token="tok",
                payload={"image_url": "https://cdn/a.jpg"},
            )

    @patch("uploader.meta_api.client.requests.post")
    def test_publish_instagram_media_posts_to_media_publish_endpoint(self, mock_post):
        response = MagicMock()
        response.json.return_value = {"id": "1790"}
        mock_post.return_value = response

        result = publish_instagram_media(
            instagram_user_id="1784",
            access_token="tok",
            creation_id="1789",
        )

        self.assertEqual(result["id"], "1790")
        self.assertIn("/1784/media_publish", mock_post.call_args.args[0])
        self.assertEqual(
            mock_post.call_args.kwargs["data"],
            {
                "creation_id": "1789",
                "access_token": "tok",
            },
        )

    @patch("uploader.meta_api.client.requests.post")
    def test_publish_instagram_media_requires_id_in_response(self, mock_post):
        response = MagicMock()
        response.json.return_value = {}
        mock_post.return_value = response

        with self.assertRaisesRegex(RuntimeError, "missing required field 'id'"):
            publish_instagram_media(
                instagram_user_id="1784",
                access_token="tok",
                creation_id="1789",
            )

    @patch("uploader.meta_api.client.requests.post")
    def test_publish_facebook_photo_posts_to_page_photos(self, mock_post):
        response = MagicMock()
        response.json.return_value = {"post_id": "123_456"}
        mock_post.return_value = response

        result = publish_facebook_photo(
            page_id="123",
            page_access_token="tok",
            payload={"url": "https://cdn/a.jpg", "caption": "Launch", "published": True},
        )

        self.assertEqual(result["post_id"], "123_456")
        self.assertIn("/123/photos", mock_post.call_args.args[0])
        self.assertEqual(
            mock_post.call_args.kwargs["data"],
            {
                "url": "https://cdn/a.jpg",
                "caption": "Launch",
                "published": True,
                "access_token": "tok",
            },
        )

    @patch("uploader.meta_api.client.requests.post")
    def test_publish_facebook_photo_requires_post_id_or_id_in_response(self, mock_post):
        response = MagicMock()
        response.json.return_value = {}
        mock_post.return_value = response

        with self.assertRaisesRegex(RuntimeError, "missing required field 'post_id' or 'id'"):
            publish_facebook_photo(
                page_id="123",
                page_access_token="tok",
                payload={"url": "https://cdn/a.jpg"},
            )

    @patch("uploader.meta_api.client.requests.post")
    def test_publish_facebook_photo_uploads_local_source_as_multipart(self, mock_post):
        response = MagicMock()
        response.json.return_value = {"id": "photo-1"}
        mock_post.return_value = response

        with tempfile.TemporaryDirectory() as tmp_dir:
            image_path = Path(tmp_dir) / "a.jpg"
            image_path.write_bytes(b"image-bytes")

            result = publish_facebook_photo(
                page_id="123",
                page_access_token="tok",
                payload={"source": image_path, "caption": "Launch", "published": True},
            )

        self.assertEqual(result["id"], "photo-1")
        self.assertIn("/123/photos", mock_post.call_args.args[0])
        self.assertEqual(
            mock_post.call_args.kwargs["data"],
            {
                "caption": "Launch",
                "published": True,
                "access_token": "tok",
            },
        )
        self.assertNotIn("source", mock_post.call_args.kwargs["data"])
        self.assertIn("files", mock_post.call_args.kwargs)
        uploaded_file = mock_post.call_args.kwargs["files"]["source"]
        self.assertEqual(uploaded_file.name, str(image_path))

    @patch("uploader.meta_api.client.requests.post")
    def test_publish_facebook_video_posts_to_page_videos(self, mock_post):
        response = MagicMock()
        response.json.return_value = {"id": "789"}
        mock_post.return_value = response

        result = publish_facebook_video(
            page_id="123",
            page_access_token="tok",
            payload={"file_url": "https://cdn/a.mp4", "description": "Launch"},
        )

        self.assertEqual(result["id"], "789")
        self.assertIn("/123/videos", mock_post.call_args.args[0])
        self.assertEqual(
            mock_post.call_args.kwargs["data"],
            {
                "file_url": "https://cdn/a.mp4",
                "description": "Launch",
                "access_token": "tok",
            },
        )

    @patch("uploader.meta_api.client.requests.post")
    def test_publish_facebook_video_uploads_local_source_as_multipart(self, mock_post):
        response = MagicMock()
        response.json.return_value = {"id": "video-1"}
        mock_post.return_value = response

        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "a.mp4"
            video_path.write_bytes(b"video-bytes")

            result = publish_facebook_video(
                page_id="123",
                page_access_token="tok",
                payload={"source": video_path, "description": "Launch"},
            )

        self.assertEqual(result["id"], "video-1")
        self.assertIn("/123/videos", mock_post.call_args.args[0])
        self.assertEqual(
            mock_post.call_args.kwargs["data"],
            {
                "description": "Launch",
                "access_token": "tok",
            },
        )
        self.assertNotIn("source", mock_post.call_args.kwargs["data"])
        self.assertIn("files", mock_post.call_args.kwargs)
        uploaded_file = mock_post.call_args.kwargs["files"]["source"]
        self.assertEqual(uploaded_file.name, str(video_path))

    @patch("uploader.meta_api.client.requests.post")
    def test_publish_facebook_video_requires_id_in_response(self, mock_post):
        response = MagicMock()
        response.json.return_value = {}
        mock_post.return_value = response

        with self.assertRaisesRegex(RuntimeError, "missing required field 'id'"):
            publish_facebook_video(
                page_id="123",
                page_access_token="tok",
                payload={"file_url": "https://cdn/a.mp4"},
            )


if __name__ == "__main__":
    unittest.main()
