import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from uploader.facebook_uploader import main as fb_main


class FacebookCaptionTests(unittest.TestCase):
    def test_build_facebook_caption_combines_title_note_and_tags(self):
        caption = fb_main.build_facebook_caption("Launch", "Body", ["tag1"])
        self.assertEqual(caption, "Launch\n\nBody\n\n#tag1")


class FacebookPayloadTests(unittest.TestCase):
    def test_build_facebook_photo_payloads_marks_single_photo_published_with_caption(self):
        request = SimpleNamespace(title="Launch", note="Body", tags=["tag1"])
        payloads = fb_main.build_facebook_photo_payloads(
            request,
            image_urls=["https://cdn/a.jpg"],
        )

        self.assertEqual(
            payloads,
            [
                {
                    "url": "https://cdn/a.jpg",
                    "caption": "Launch\n\nBody\n\n#tag1",
                    "published": True,
                }
            ],
        )

    def test_build_facebook_photo_payloads_marks_intermediate_photos_unpublished(self):
        request = SimpleNamespace(title="Launch", note="Body", tags=["tag1"])
        payloads = fb_main.build_facebook_photo_payloads(
            request,
            image_urls=["https://cdn/a.jpg", "https://cdn/b.jpg"],
        )

        self.assertFalse(payloads[0]["published"])
        self.assertEqual(payloads[-1]["caption"], "Launch\n\nBody\n\n#tag1")


class FacebookScheduleStrategyTests(unittest.TestCase):
    def test_should_not_use_facebook_native_schedule_for_scheduled_video_until_supported(self):
        request = SimpleNamespace(
            video_file="demo.mp4",
            publish_date=datetime.now() + timedelta(days=1),
        )
        self.assertFalse(fb_main.should_use_facebook_native_schedule(request))
