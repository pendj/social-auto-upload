import os
from pathlib import Path

BASE_DIR = Path(__file__).parent.resolve()
XHS_SERVER = "http://127.0.0.1:11901"  # only used by xhs-related flows
LOCAL_CHROME_PATH = ""  # optional, e.g. C:/Program Files/Google/Chrome/Application/chrome.exe
LOCAL_CHROME_HEADLESS = True  # default headless behavior for uploader/examples
DEBUG_MODE = True  # default debug behavior

META_APP_ID = ""
META_APP_SECRET = ""
META_CALLBACK_HOST = "127.0.0.1"
META_CALLBACK_PORT = 18080
META_CALLBACK_PATH = "/meta/callback"
META_CALLBACK_URL = f"http://{META_CALLBACK_HOST}:{META_CALLBACK_PORT}{META_CALLBACK_PATH}"
INSTAGRAM_MEDIA_PUBLIC_URL_MAP = {}  # e.g. {"/abs/path/image.jpg": "https://cdn.example.com/image.jpg"}

META_APP_ID = os.environ.get("META_APP_ID", META_APP_ID)
META_APP_SECRET = os.environ.get("META_APP_SECRET", META_APP_SECRET)
