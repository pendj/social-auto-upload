# Overseas Platform Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为主线 `sau` CLI 接入 `TikTok`、`Instagram Business/Creator`、`Facebook Page` 三个海外平台，并补齐 Meta 登录、账号状态文件、TikTok 视频发布、Instagram/Facebook 视频与图片帖发布、以及统一的 `--schedule` 执行链路。

**Architecture:** 保持 [sau_cli.py](/root/social-auto-upload/sau_cli.py) 作为唯一 CLI 入口和 request 组装层，不引入新的 CLI 框架。新增 `uploader/meta_api/` 负责 Meta 登录、token 和目标资源发现；新增 `uploader/instagram_uploader/`、`uploader/facebook_uploader/` 负责平台适配；新增 `uploader/publish_scheduler/` 负责 SQLite 调度；TikTok 继续复用 [uploader/tk_uploader/main_chrome.py](/root/social-auto-upload/uploader/tk_uploader/main_chrome.py) 的浏览器自动化能力。

**Tech Stack:** Python 3.10+, `argparse`, `asyncio`, `dataclasses`, `pathlib`, `requests`, stdlib `sqlite3`, stdlib `http.server`, stdlib `webbrowser`, `unittest`, existing Patchright-based TikTok uploader

---

## File Structure

### New files

- `tests/test_sau_overseas_cli.py`
  - 锁定 `sau tiktok|instagram|facebook|scheduler` 的 parser / dispatch / request 契约
- `tests/test_meta_api.py`
  - 覆盖 Meta 登录 URL、回调交换、账号文件落盘、Page 选择规则
- `tests/test_instagram_uploader.py`
  - 覆盖 Instagram video / note adapter 的 payload 映射和错误归一化
- `tests/test_facebook_uploader.py`
  - 覆盖 Facebook Page video / note adapter 的 payload 映射和错误归一化
- `tests/test_publish_scheduler.py`
  - 覆盖 SQLite job store、run-due、状态迁移、重复执行保护
- `uploader/meta_api/__init__.py`
  - 对外导出 Meta runtime / auth / client 能力
- `uploader/meta_api/client.py`
  - 封装 Graph API 请求、错误解析、token 交换请求
- `uploader/meta_api/auth.py`
  - 生成授权 URL、启动本地 callback server、完成 code exchange
- `uploader/meta_api/runtime.py`
  - 加载/保存 Instagram/Facebook 账号文件，做 target discovery 和 `check` 验证
- `uploader/instagram_uploader/__init__.py`
  - 初始化包并导出主入口
- `uploader/instagram_uploader/main.py`
  - Instagram 登录检查、视频发布、图片帖发布、错误转换
- `uploader/facebook_uploader/__init__.py`
  - 初始化包并导出主入口
- `uploader/facebook_uploader/main.py`
  - Facebook Page 登录检查、视频发布、图片帖发布、错误转换
- `uploader/publish_scheduler/__init__.py`
  - 导出 scheduler store / runner
- `uploader/publish_scheduler/store.py`
  - SQLite schema、job CRUD、原子 claim
- `uploader/publish_scheduler/runner.py`
  - `run-due` 执行器，按平台调用实际发布逻辑

### Modified files

- `sau_cli.py:41-745`
  - 新增海外平台 request dataclass、parser、dispatch、scheduler 子命令
- `conf.py:1-7`
  - 新增 Meta app 配置和固定 callback URI 常量
- `conf.example.py:1-7`
  - 同步示例配置
- `uploader/tk_uploader/main_chrome.py:1-297`
  - 让 TikTok 登录和上传接线支持主线 CLI 的 headless / schedule 调用方式
- `README.md`
  - 把 TikTok CLI 状态更新为主线已接入，补 Instagram/Facebook Phase 1 说明
- `docs/CLI.md`
  - 增加海外命令契约和 `sau scheduler run-due`
- `docs/install.md`
  - 增加 Meta 配置和海外平台最小安装/登录说明
- `docs/update.md`
  - 增加海外平台自检步骤

## Task 1: 用测试锁定海外 CLI 与调度契约

**Files:**
- Create: `tests/test_sau_overseas_cli.py`
- Reference: `sau_cli.py`
- Reference: `docs/superpowers/specs/2026-03-26-overseas-platform-phase1-design.md`

- [ ] **Step 1: 写 parser 契约测试**

在 `tests/test_sau_overseas_cli.py` 中先写最小 parser 用例，锁定平台名、可选参数和 scheduler 子命令：

```python
import tempfile
import unittest
from pathlib import Path

import sau_cli


class OverseasCliParserTests(unittest.TestCase):
    def test_build_parser_accepts_tiktok_login(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(["tiktok", "login", "--account", "brand"])
        self.assertEqual(args.platform, "tiktok")
        self.assertEqual(args.action, "login")

    def test_instagram_upload_note_accepts_optional_note_and_tags(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            image_path = Path(tmp_dir) / "one.jpg"
            image_path.write_bytes(b"img")
            parser = sau_cli.build_parser()
            args = parser.parse_args([
                "instagram", "upload-note",
                "--account", "brand",
                "--images", str(image_path),
                "--title", "Launch",
            ])
        self.assertEqual(args.note, "")
        self.assertEqual(args.tags, "")

    def test_facebook_login_accepts_page_id(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args([
            "facebook", "login",
            "--account", "brand",
            "--page-id", "123456",
        ])
        self.assertEqual(args.page_id, "123456")

    def test_scheduler_run_due_exists(self):
        parser = sau_cli.build_parser()
        args = parser.parse_args(["scheduler", "run-due"])
        self.assertEqual(args.platform, "scheduler")
        self.assertEqual(args.action, "run-due")
```

- [ ] **Step 2: 写 dispatch/request 映射测试**

继续在同一个测试文件里锁定 dispatch 行为：

```python
import asyncio
from argparse import Namespace
from unittest.mock import AsyncMock, patch


class OverseasCliDispatchTests(unittest.TestCase):
    def test_dispatch_tiktok_upload_video_builds_request(self):
        args = Namespace(
            platform="tiktok",
            action="upload-video",
            account="brand",
            file=Path("demo.mp4"),
            title="Launch",
            desc="desc",
            tags="a,b",
            schedule=0,
            thumbnail=None,
            debug=False,
            headless=True,
        )
        with patch("sau_cli.upload_tiktok_video", new=AsyncMock()) as mock_upload:
            asyncio.run(sau_cli.dispatch(args))
        request = mock_upload.await_args.args[0]
        self.assertEqual(request.account_name, "brand")
        self.assertEqual(request.description, "desc")
        self.assertEqual(request.tags, ["a", "b"])

    def test_dispatch_scheduler_run_due_calls_runner(self):
        args = Namespace(platform="scheduler", action="run-due")
        with patch("sau_cli.run_scheduled_jobs", new=AsyncMock(return_value=2)) as mock_runner:
            code = asyncio.run(sau_cli.dispatch(args))
        self.assertEqual(code, 0)
        mock_runner.assert_awaited_once()

    def test_main_prints_structured_auth_error(self):
        with patch(
            "sau_cli.login_instagram_account",
            new=AsyncMock(
                side_effect=sau_cli.CliOperationError(
                    category="auth_error",
                    platform="instagram",
                    action="login",
                    account_name="brand",
                    retryable=True,
                    next_action="rerun sau instagram login --account brand",
                    message="token exchange failed",
                )
            ),
        ):
            with patch("sys.stderr.write") as mock_write:
                code = sau_cli.main(["instagram", "login", "--account", "brand"])
        self.assertEqual(code, 1)
        joined = "".join(call.args[0] for call in mock_write.call_args_list)
        self.assertIn("auth_error", joined)
        self.assertIn("instagram", joined)
        self.assertIn("brand", joined)
```

- [ ] **Step 3: 跑测试确认失败**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_sau_overseas_cli -v
```

Expected:

- FAIL，提示 `tiktok` / `instagram` / `facebook` / `scheduler` parser 或 dispatch 尚未实现

- [ ] **Step 4: 提交测试脚手架**

```bash
cd /root/social-auto-upload
git add tests/test_sau_overseas_cli.py
git commit -m "test: define overseas cli contract"
```

## Task 2: 扩 `sau_cli.py` 和配置，建立海外主线路由

**Files:**
- Modify: `sau_cli.py:41-745`
- Modify: `conf.py:1-7`
- Modify: `conf.example.py:1-7`
- Test: `tests/test_sau_overseas_cli.py`

- [ ] **Step 1: 在 `conf.py` 和 `conf.example.py` 加 Meta 配置常量**

补齐固定 callback 和 app 配置：

```python
import os

META_APP_ID = ""
META_APP_SECRET = ""
META_CALLBACK_HOST = "127.0.0.1"
META_CALLBACK_PORT = 18080
META_CALLBACK_PATH = "/meta/callback"
META_CALLBACK_URL = f"http://{META_CALLBACK_HOST}:{META_CALLBACK_PORT}{META_CALLBACK_PATH}"

META_APP_ID = os.environ.get("META_APP_ID", META_APP_ID)
META_APP_SECRET = os.environ.get("META_APP_SECRET", META_APP_SECRET)
```

要求：

- `conf.example.py` 保留空字符串模板
- `conf.py` 和实际运行代码都允许用 `os.environ` 覆盖 `META_APP_ID` / `META_APP_SECRET`

- [ ] **Step 2: 在 `sau_cli.py` 增加海外 request dataclass 和调度辅助函数**

新增最小 request 模型：

```python
@dataclass(slots=True)
class TiktokVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int
    thumbnail_file: Path | None = None
    debug: bool = True
    headless: bool = True


@dataclass(slots=True)
class InstagramVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int


@dataclass(slots=True)
class InstagramNoteUploadRequest:
    account_name: str
    image_files: list[Path]
    title: str
    note: str
    tags: list[str]
    publish_date: datetime | int


@dataclass(slots=True)
class FacebookLoginRequest:
    account_name: str
    page_id: str | None = None


@dataclass(slots=True)
class FacebookVideoUploadRequest:
    account_name: str
    video_file: Path
    title: str
    description: str
    tags: list[str]
    publish_date: datetime | int
    thumbnail_file: Path | None = None


@dataclass(slots=True)
class FacebookNoteUploadRequest:
    account_name: str
    image_files: list[Path]
    title: str
    note: str
    tags: list[str]
    publish_date: datetime | int
```

同时补 `resolve_scheduler_db_path()`：

```python
def resolve_scheduler_db_path() -> Path:
    return resolve_runtime_home() / "publish_scheduler.sqlite3"
```

并新增统一错误类型：

```python
@dataclass(slots=True)
class CliOperationError(Exception):
    category: str
    platform: str
    action: str
    account_name: str
    retryable: bool
    next_action: str
    message: str

    def __str__(self) -> str:
        retry_hint = "retryable" if self.retryable else "not_retryable"
        return (
            f"{self.category}: platform={self.platform} action={self.action} "
            f"account={self.account_name} {retry_hint} - {self.message}. "
            f"Next: {self.next_action}"
        )
```

- [ ] **Step 3: 扩 parser，新增 `tiktok` / `instagram` / `facebook` / `scheduler`**

按 spec 补 parser：

```python
    tiktok_parser = platform_parsers.add_parser("tiktok", help="TikTok operations")
    instagram_parser = platform_parsers.add_parser("instagram", help="Instagram operations")
    facebook_parser = platform_parsers.add_parser("facebook", help="Facebook operations")
    scheduler_parser = platform_parsers.add_parser("scheduler", help="Scheduler operations")
```

要求：

- `tiktok`: `login`, `check`, `upload-video`
- `instagram`: `login`, `check`, `upload-video`, `upload-note`
- `facebook`: `login`, `check`, `upload-video`, `upload-note`
- `facebook login` 额外支持 `--page-id`
- `scheduler`: `run-due`

- [ ] **Step 4: 在 dispatch 中先接入占位实现**

先把 CLI 路由打通到平台函数名，即使底层还未实现：

```python
    if args.platform == "scheduler" and args.action == "run-due":
        completed = await run_scheduled_jobs()
        print(f"processed {completed} scheduled jobs")
        return 0
```

```python
    if args.platform == "instagram" and args.action == "login":
        result = await login_instagram_account(args.account)
```

```python
    if args.platform == "facebook" and args.action == "login":
        result = await login_facebook_account(
            FacebookLoginRequest(account_name=args.account, page_id=args.page_id)
        )
```

- [ ] **Step 5: 在 CLI 骨架阶段就接入错误分类和用户输出格式**

要求：

- 所有海外平台路径统一抛 `CliOperationError`
- 分类只允许：
  - `auth_error`
  - `capability_error`
  - `publish_error`
  - `schedule_error`
- 错误字符串必须包含：
  - platform
  - action
  - account
  - retryable / not_retryable
  - next action

`main()` 中的最小收口：

```python
def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        return asyncio.run(dispatch(args))
    except CliOperationError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(
            f"publish_error: platform=unknown action=unknown account=unknown not_retryable - {exc}. "
            "Next: inspect traceback and fix the implementation",
            file=sys.stderr,
        )
        return 1
```

- [ ] **Step 6: 跑 CLI 契约测试直到通过**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_sau_overseas_cli -v
```

Expected:

- PASS，`test_sau_overseas_cli` 全绿

- [ ] **Step 7: 提交 CLI/配置骨架**

```bash
cd /root/social-auto-upload
git add sau_cli.py conf.py conf.example.py tests/test_sau_overseas_cli.py
git commit -m "feat: add overseas cli skeleton"
```

## Task 3: 实现 Meta auth/runtime 基础层

**Files:**
- Create: `uploader/meta_api/__init__.py`
- Create: `uploader/meta_api/client.py`
- Create: `uploader/meta_api/auth.py`
- Create: `uploader/meta_api/runtime.py`
- Create: `tests/test_meta_api.py`
- Modify: `sau_cli.py:139-170`

- [ ] **Step 1: 写 Meta 基础层测试**

在 `tests/test_meta_api.py` 中先锁定最小行为：

```python
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from uploader.meta_api.runtime import (
    build_facebook_account_state,
    build_instagram_account_state,
    choose_facebook_page,
    save_account_state,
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
```

再加 auth flow 测试：

```python
from uploader.meta_api.auth import build_login_url


class MetaAuthTests(unittest.TestCase):
    def test_build_login_url_contains_redirect_uri(self):
        url = build_login_url(
            app_id="123",
            redirect_uri="http://127.0.0.1:18080/meta/callback",
            scopes=["pages_show_list"],
            state="abc",
        )
        self.assertIn("client_id=123", url)
        self.assertIn("redirect_uri=", url)
        self.assertIn("state=abc", url)
```

- [ ] **Step 2: 先跑测试确认失败**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_meta_api -v
```

Expected:

- FAIL，因为 `uploader.meta_api` 还不存在

- [ ] **Step 3: 实现 `runtime.py` 的账号文件与 Page 选择逻辑**

实现以下最小函数：

```python
def save_account_state(account_file: Path, payload: dict) -> None:
    account_file.parent.mkdir(parents=True, exist_ok=True)
    account_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def choose_facebook_page(pages: list[dict], page_id: str | None = None) -> dict:
    candidates = [page for page in pages if page.get("access_token")]
    if not candidates:
        raise RuntimeError("facebook login failed: no publishable pages returned")
    if page_id:
        for candidate in candidates:
            if candidate.get("id") == page_id:
                return candidate
        raise RuntimeError(f"facebook login failed: page_id {page_id} not found")
    if len(candidates) > 1:
        joined = ", ".join(f"{item['id']}:{item['name']}" for item in candidates)
        raise RuntimeError(
            f"facebook login requires --page-id because multiple pages are available: {joined}"
        )
    return candidates[0]
```

并实现：

- `build_instagram_account_state(...)`
- `build_facebook_account_state(...)`
- `load_account_state(...)`
- `validate_instagram_account_state(...)`
- `validate_facebook_account_state(...)`

- [ ] **Step 4: 实现 `client.py` 和 `auth.py` 的最小登录链路**

要求：

- `client.py` 使用 `requests`
- `auth.py` 使用 `http.server` + `threading.Event` 等待回调
- `build_login_url()` 拼接 scope / redirect / state
- Instagram 登录 scope 固定为：
  - `instagram_business_basic`
  - `instagram_business_content_publish`
- Facebook 登录 scope 固定为：
  - `pages_show_list`
  - `pages_manage_posts`
  - `pages_read_engagement`
- CLI 必须先打印授权 URL，再尝试 `webbrowser.open(login_url)`
- 如果浏览器未能自动打开，CLI 必须保留可手动点击/复制的 URL 提示
- `wait_for_auth_code()` 启动一次性本地 callback server
- `exchange_code_for_token()` 通过 `requests.post(...)` 交换 token
- Meta 相关失败必须转换成 `CliOperationError`，其中：
  - 登录/鉴权失败用 `auth_error`
  - Page/IG 目标缺失用 `capability_error`

最小代码骨架：

```python
def exchange_code_for_token(app_id: str, app_secret: str, redirect_uri: str, code: str) -> dict:
    response = requests.post(
        "https://graph.facebook.com/v23.0/oauth/access_token",
        data={
            "client_id": app_id,
            "client_secret": app_secret,
            "redirect_uri": redirect_uri,
            "code": code,
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()
```

并在登录入口实现：

```python
login_url = build_login_url(...)
print(f"Open this URL to continue Meta login: {login_url}")
opened = webbrowser.open(login_url)
if not opened:
    print("Browser did not open automatically. Paste the URL above into your browser.")
code = wait_for_auth_code(...)
```

- [ ] **Step 5: 跑 Meta 基础层测试直到通过**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_meta_api -v
```

Expected:

- PASS，Meta 基础层测试通过

- [ ] **Step 6: 提交 Meta 基础层**

```bash
cd /root/social-auto-upload
git add uploader/meta_api tests/test_meta_api.py sau_cli.py
git commit -m "feat: add meta auth runtime foundation"
```

## Task 4: 实现 Instagram adapter

**Files:**
- Create: `uploader/instagram_uploader/__init__.py`
- Create: `uploader/instagram_uploader/main.py`
- Create: `tests/test_instagram_uploader.py`
- Modify: `sau_cli.py:547-731`

- [ ] **Step 1: 写 Instagram adapter 测试**

在 `tests/test_instagram_uploader.py` 中先锁定 payload 映射：

```python
import unittest

from sau_cli import InstagramNoteUploadRequest, InstagramVideoUploadRequest
from uploader.instagram_uploader.main import (
    build_instagram_caption,
    build_instagram_note_request,
)


class InstagramUploaderTests(unittest.TestCase):
    def test_build_instagram_caption_combines_title_note_and_tags(self):
        caption = build_instagram_caption("Launch", "Body", ["tag1", "tag2"])
        self.assertEqual(caption, "Launch\\n\\nBody\\n\\n#tag1 #tag2")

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
```

- [ ] **Step 2: 跑测试确认失败**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_instagram_uploader -v
```

Expected:

- FAIL，因为 `uploader.instagram_uploader` 未实现

- [ ] **Step 3: 实现 Instagram caption/payload builder 和账号检查**

在 `uploader/instagram_uploader/main.py` 中实现：

```python
def build_instagram_caption(title: str, note: str, tags: list[str]) -> str:
    parts = [title.strip()]
    if note.strip():
        parts.append(note.strip())
    if tags:
        parts.append(" ".join(f"#{tag}" for tag in tags))
    return "\n\n".join(part for part in parts if part)
```

```python
def build_instagram_note_request(request: InstagramNoteUploadRequest, image_urls: list[str]) -> dict:
    caption = build_instagram_caption(request.title, request.note, request.tags)
    if len(image_urls) == 1:
        return {"image_url": image_urls[0], "caption": caption}
    return {
        "media_type": "CAROUSEL",
        "children": image_urls,
        "caption": caption,
    }
```

并实现：

- `async def login_instagram_account(account_name: str) -> dict`
- `async def check_instagram_account(account_name: str) -> bool`
- `async def upload_instagram_video(request: InstagramVideoUploadRequest) -> Path`
- `async def upload_instagram_note(request: InstagramNoteUploadRequest) -> Path`

要求：

- 登录调用 `uploader.meta_api.auth`
- `check` 调 `validate_instagram_account_state`
- 计划中的调度型发布先通过 `publish_date` 判断是立即发布还是入队
- Instagram API 拒绝、媒体状态失败、账号状态无效都要转换成 `CliOperationError`

- [ ] **Step 4: 把 Instagram 路由正式接到 `sau_cli.py`**

补齐 `dispatch()` 中的四个 action，保持输出风格和国内主线一致：

```python
print(f"Instagram login flow completed: {result['account_file']}")
print("valid" if is_valid else "invalid")
print(f"Instagram video upload submitted: {request.video_file}")
print(f"Instagram note upload submitted: {len(request.image_files)} images")
```

- [ ] **Step 5: 跑 Instagram 相关测试**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_instagram_uploader tests.test_sau_overseas_cli -v
```

Expected:

- PASS，Instagram adapter 和 CLI 路由测试通过

- [ ] **Step 6: 提交 Instagram adapter**

```bash
cd /root/social-auto-upload
git add uploader/instagram_uploader sau_cli.py tests/test_instagram_uploader.py tests/test_sau_overseas_cli.py
git commit -m "feat: add instagram uploader"
```

## Task 5: 实现 Facebook Page adapter

**Files:**
- Create: `uploader/facebook_uploader/__init__.py`
- Create: `uploader/facebook_uploader/main.py`
- Create: `tests/test_facebook_uploader.py`
- Modify: `sau_cli.py:547-731`

- [ ] **Step 1: 写 Facebook adapter 测试**

在 `tests/test_facebook_uploader.py` 中先锁定 caption 和 note payload：

```python
import unittest

from sau_cli import FacebookNoteUploadRequest
from uploader.facebook_uploader.main import build_facebook_caption, build_facebook_photo_payloads


class FacebookUploaderTests(unittest.TestCase):
    def test_build_facebook_caption_combines_title_note_and_tags(self):
        caption = build_facebook_caption("Launch", "Body", ["tag1"])
        self.assertEqual(caption, "Launch\\n\\nBody\\n\\n#tag1")

    def test_build_facebook_photo_payloads_marks_intermediate_photos_unpublished(self):
        payloads = build_facebook_photo_payloads(
            FacebookNoteUploadRequest(
                account_name="brand",
                image_files=[],
                title="Title",
                note="Body",
                tags=[],
                publish_date=0,
            ),
            image_urls=["https://cdn/a.jpg", "https://cdn/b.jpg"],
        )
        self.assertTrue(payloads[0]["published"] is False)

    def test_should_use_facebook_native_schedule_for_supported_request(self):
        request = FacebookVideoUploadRequest(
            account_name="brand",
            video_file=Path("demo.mp4"),
            title="Launch",
            description="desc",
            tags=[],
            publish_date=datetime(2026, 3, 30, 20, 0),
        )
        self.assertTrue(should_use_facebook_native_schedule(request))
```

- [ ] **Step 2: 跑测试确认失败**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_facebook_uploader -v
```

Expected:

- FAIL，因为 `uploader.facebook_uploader` 未实现

- [ ] **Step 3: 实现 Facebook payload builder 和账号检查**

在 `uploader/facebook_uploader/main.py` 中实现：

```python
def build_facebook_caption(title: str, note: str, tags: list[str]) -> str:
    parts = [title.strip()]
    if note.strip():
        parts.append(note.strip())
    if tags:
        parts.append(" ".join(f"#{tag}" for tag in tags))
    return "\n\n".join(part for part in parts if part)
```

```python
def build_facebook_photo_payloads(request: FacebookNoteUploadRequest, image_urls: list[str]) -> list[dict]:
    caption = build_facebook_caption(request.title, request.note, request.tags)
    if len(image_urls) == 1:
        return [{"url": image_urls[0], "caption": caption, "published": True}]
    payloads = [{"url": image_url, "published": False} for image_url in image_urls]
    payloads[-1]["caption"] = caption
    return payloads
```

并实现：

- `async def login_facebook_account(request: FacebookLoginRequest) -> dict`
- `async def check_facebook_account(account_name: str) -> bool`
- `async def upload_facebook_video(request: FacebookVideoUploadRequest) -> Path`
- `async def upload_facebook_note(request: FacebookNoteUploadRequest) -> Path`
- `def should_use_facebook_native_schedule(request) -> bool`

要求：

- `login` 使用 `choose_facebook_page(...)`
- `check` 必须验证 `page_id` + `page_access_token`
- note 多图场景先按多次 photo upload + feed post 组合
- Facebook 登录/发布失败也必须统一转成 `CliOperationError`
- Facebook 调度策略必须先判断能否走 native：
  - 如果当前内容类型和 adapter 已有明确 native schedule 实现，则直接调用 native path
  - 如果内容类型没有稳定 native path，再显式回退到 managed scheduler
- 这个决策不能留到执行时口头判断，必须沉淀成 `should_use_facebook_native_schedule(...)` 或等价函数，并有测试覆盖

- [ ] **Step 4: 把 Facebook 路由正式接到 `sau_cli.py`**

补齐 `dispatch()` 中的四个 action，并处理 `--page-id`。

- [ ] **Step 5: 跑 Facebook 相关测试**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_facebook_uploader tests.test_sau_overseas_cli -v
```

Expected:

- PASS，Facebook adapter 和 CLI 路由测试通过

- [ ] **Step 6: 提交 Facebook adapter**

```bash
cd /root/social-auto-upload
git add uploader/facebook_uploader sau_cli.py tests/test_facebook_uploader.py tests/test_sau_overseas_cli.py
git commit -m "feat: add facebook uploader"
```

## Task 6: 把 TikTok Chrome uploader 正式接入主线 CLI

**Files:**
- Modify: `uploader/tk_uploader/main_chrome.py:1-297`
- Modify: `sau_cli.py:41-745`
- Modify: `tests/test_sau_overseas_cli.py`

- [ ] **Step 1: 给 TikTok CLI 增补失败测试**

在 `tests/test_sau_overseas_cli.py` 中增加：

```python
class TiktokCliTests(unittest.TestCase):
    def test_tiktok_upload_video_accepts_schedule(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "demo.mp4"
            video_path.write_bytes(b"video")
            parser = sau_cli.build_parser()
            args = parser.parse_args([
                "tiktok", "upload-video",
                "--account", "brand",
                "--file", str(video_path),
                "--title", "Launch",
                "--schedule", "2026-03-30 20:00",
            ])
        self.assertIsNotNone(args.schedule)
```

- [ ] **Step 2: 跑测试确认失败**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_sau_overseas_cli -v
```

Expected:

- FAIL，TikTok parser/dispatch 仍未落地

- [ ] **Step 3: 让 `main_chrome.py` 支持 CLI 传入的登录参数**

把以下接口改成可传 `headless`：

```python
async def tiktok_setup(account_file, handle=False, headless=True):
    account_file = get_absolute_path(account_file, "tk_uploader")
    if not os.path.exists(account_file) or not await cookie_auth(account_file):
        if not handle:
            return False
        await get_tiktok_cookie(account_file, headless=headless)
    return True


async def get_tiktok_cookie(account_file, headless=True):
    options = {
        "args": ["--lang", "en-GB"],
        "headless": headless,
    }
```

并确认 `TiktokVideo.publish_date` 继续沿用现有 `set_schedule_time(...)` 逻辑。

- [ ] **Step 4: 在 `sau_cli.py` 中新增 TikTok 登录/检查/上传接线**

新增：

```python
async def login_tiktok_account(account_name: str, headless: bool = True) -> dict: ...
async def check_tiktok_account(account_name: str) -> bool: ...
async def upload_tiktok_video(request: TiktokVideoUploadRequest) -> Path: ...
```

核心实现要求：

- 账号文件使用 `cookies/tiktok_<account_name>.json`
- 调 `uploader.tk_uploader.main_chrome.tiktok_setup`
- 调 `uploader.tk_uploader.main_chrome.TiktokVideo`
- 失败提示用主线风格：`Run sau tiktok login --account ... first`
- TikTok cookie 缺失或过期转成 `auth_error`，CLI 不直接暴露原始底层异常

- [ ] **Step 5: 跑 TikTok 和海外 CLI 测试**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_sau_overseas_cli -v
```

Expected:

- PASS，TikTok CLI 契约测试通过

- [ ] **Step 6: 提交 TikTok CLI 集成**

```bash
cd /root/social-auto-upload
git add uploader/tk_uploader/main_chrome.py sau_cli.py tests/test_sau_overseas_cli.py
git commit -m "feat: add tiktok cli integration"
```

## Task 7: 实现 SQLite 调度层并接通 `--schedule`

**Files:**
- Create: `uploader/publish_scheduler/__init__.py`
- Create: `uploader/publish_scheduler/store.py`
- Create: `uploader/publish_scheduler/runner.py`
- Create: `tests/test_publish_scheduler.py`
- Modify: `sau_cli.py:139-170`
- Modify: `sau_cli.py:547-731`

- [ ] **Step 1: 写 scheduler 测试**

在 `tests/test_publish_scheduler.py` 中锁定存储与 run-due：

```python
import sqlite3
import tempfile
import unittest
from pathlib import Path

from uploader.publish_scheduler.store import create_job, initialize_db, claim_due_jobs


class SchedulerStoreTests(unittest.TestCase):
    def test_initialize_db_creates_jobs_table(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "scheduler.sqlite3"
            initialize_db(db_path)
            with sqlite3.connect(db_path) as conn:
                tables = {row[0] for row in conn.execute("select name from sqlite_master where type='table'")}
        self.assertIn("scheduled_jobs", tables)

    def test_claim_due_jobs_transitions_pending_to_running(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "scheduler.sqlite3"
            initialize_db(db_path)
            create_job(
                db_path,
                {
                    "platform": "instagram",
                    "account_name": "brand",
                    "action": "upload-note",
                    "payload_json": "{}",
                    "scheduled_local": "2000-01-01T08:00:00",
                    "scheduled_timezone": "Asia/Shanghai",
                    "scheduled_utc": "2000-01-01T00:00:00+00:00",
                },
            )
            jobs = claim_due_jobs(db_path, now_iso="2026-03-26T00:00:00+00:00", limit=10)
        self.assertEqual(len(jobs), 1)

    def test_create_job_persists_local_timezone_and_normalized_time(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "scheduler.sqlite3"
            initialize_db(db_path)
            job_id = create_job(
                db_path,
                {
                    "platform": "instagram",
                    "account_name": "brand",
                    "action": "upload-note",
                    "scheduled_local": "2026-03-30T20:00:00",
                    "scheduled_timezone": "Asia/Shanghai",
                    "scheduled_utc": "2026-03-30T12:00:00+00:00",
                    "payload_json": "{}",
                },
            )
            with sqlite3.connect(db_path) as conn:
                row = conn.execute(
                    "select scheduled_local, scheduled_timezone, scheduled_utc from scheduled_jobs where id=?",
                    (job_id,),
                ).fetchone()
        self.assertEqual(row, ("2026-03-30T20:00:00", "Asia/Shanghai", "2026-03-30T12:00:00+00:00"))
```

- [ ] **Step 2: 跑测试确认失败**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_publish_scheduler -v
```

Expected:

- FAIL，因为 scheduler 模块还不存在

- [ ] **Step 3: 实现 `store.py` 的 SQLite schema 和原子 claim**

实现最小 schema：

```sql
create table if not exists scheduled_jobs (
    id integer primary key autoincrement,
    platform text not null,
    account_name text not null,
    action text not null,
    payload_json text not null,
    scheduled_local text not null,
    scheduled_timezone text not null,
    scheduled_utc text not null,
    status text not null,
    attempts integer not null default 0,
    last_error text,
    created_at text not null,
    updated_at text not null
)
```

实现：

- `initialize_db(db_path: Path) -> None`
- `create_job(db_path: Path, payload: dict) -> int`
- `claim_due_jobs(db_path: Path, now_iso: str, limit: int) -> list[dict]`
- `mark_job_success(...)`
- `mark_job_failed(...)`

要求：

- `claim_due_jobs` 先选中 `pending`，再在同一个连接里更新为 `running`
- 所有时间比较统一基于 `scheduled_utc`

- [ ] **Step 4: 实现 `runner.py`，按平台复用现有 upload 函数**

核心骨架：

```python
async def run_due_jobs(db_path: Path, now: datetime | None = None) -> int:
    jobs = claim_due_jobs(db_path, now_iso=resolve_now(now), limit=20)
    completed = 0
    for job in jobs:
        try:
            await dispatch_scheduled_job(job)
        except Exception as exc:
            mark_job_failed(db_path, job["id"], str(exc))
        else:
            mark_job_success(db_path, job["id"])
            completed += 1
    return completed
```

调度 dispatch 要求：

- `instagram` 调 `upload_instagram_video` / `upload_instagram_note`
- `facebook` 调 `upload_facebook_video` / `upload_facebook_note`
- 仅当 TikTok request 带 `publish_date` 时直接走平台原生 schedule，不进入 SQLite managed queue

- [ ] **Step 5: 在 scheduler 入队路径中显式保存本地时区和归一化时间**

新增时间辅助函数，优先用 stdlib `datetime.now().astimezone().tzinfo` 解析本机时区：

```python
from datetime import timezone


def normalize_schedule_for_storage(raw_schedule: datetime) -> dict:
    local_now = datetime.now().astimezone()
    tzinfo = local_now.tzinfo
    scheduled_local = raw_schedule.replace(tzinfo=tzinfo)
    scheduled_utc = scheduled_local.astimezone(timezone.utc)
    return {
        "scheduled_local": scheduled_local.replace(tzinfo=None).isoformat(timespec="seconds"),
        "scheduled_timezone": str(tzinfo),
        "scheduled_utc": scheduled_utc.isoformat(timespec="seconds"),
    }
```

要求：

- Instagram/Facebook 入队时必须持久化 `scheduled_local`、`scheduled_timezone`、`scheduled_utc`
- `run-due` 只比较 `scheduled_utc`
- 成功入队后的 CLI 输出必须回显：
  - platform
  - account
  - local scheduled time
  - resolved timezone

示例输出：

```text
instagram upload-note scheduled: account=brand at 2026-03-30 20:00 Asia/Shanghai
```

- [ ] **Step 6: 在 `sau_cli.py` 中把 Instagram/Facebook 的 `--schedule` 改为入队**

要求：

- 如果 `publish_date` 非 0，Instagram / Facebook 的 `upload-*` 先创建 job，再打印 `scheduled`
- 入队打印必须包含解析后的时区
- TikTok 的 `upload-video --schedule` 仍直接调用 `upload_tiktok_video`
- `sau scheduler run-due` 使用 `resolve_scheduler_db_path()`
- Facebook 不能无条件入队：
  - `should_use_facebook_native_schedule(...)` 返回 `True` 时，直接调用 Facebook native schedule 发布
  - 只有返回 `False` 时，才创建 managed scheduler job

- [ ] **Step 7: 跑 scheduler 和 CLI 测试**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest tests.test_publish_scheduler tests.test_sau_overseas_cli -v
```

Expected:

- PASS，scheduler 存储与 CLI 行为测试通过

- [ ] **Step 8: 提交 scheduler**

```bash
cd /root/social-auto-upload
git add uploader/publish_scheduler sau_cli.py tests/test_publish_scheduler.py tests/test_sau_overseas_cli.py
git commit -m "feat: add publish scheduler"
```

## Task 8: 补文档并做最小回归验证

**Files:**
- Modify: `README.md`
- Modify: `docs/CLI.md`
- Modify: `docs/install.md`
- Modify: `docs/update.md`
- Reference: `conf.example.py`

- [ ] **Step 1: 更新 README 平台矩阵和 CLI 示例**

把 TikTok 的 `CLI` 列改成 `✅`，并新增 Instagram/Facebook Phase 1 说明：

```md
| TikTok | ✅ | ✅ | ❌ | ✅ | ✅ | ❌ | 当前主线走 Chrome 版实现 |
| Instagram | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | API-first，Business/Creator only |
| Facebook Page | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | API-first，Page only |
```

- [ ] **Step 2: 更新 CLI/install/update 文档**

要求：

- `docs/CLI.md` 增加 `sau tiktok|instagram|facebook|scheduler`
- `docs/install.md` 增加 Meta 配置说明和 login/check 示例
- `docs/update.md` 增加海外平台自检命令

最小示例：

```bash
sau instagram login --account brand
sau instagram check --account brand
sau facebook login --account brand --page-id 123456
sau facebook check --account brand
sau scheduler run-due
```

- [ ] **Step 3: 跑所有新增/相关测试**

Run:

```bash
cd /root/social-auto-upload
uv run python -m unittest \
  tests.test_sau_overseas_cli \
  tests.test_meta_api \
  tests.test_instagram_uploader \
  tests.test_facebook_uploader \
  tests.test_publish_scheduler \
  tests.test_sau_browser_cli \
  tests.test_sau_bilibili_cli -v
```

Expected:

- PASS，新增海外测试全绿
- PASS，既有 `sau_browser_cli` / `sau_bilibili_cli` 不回归

- [ ] **Step 4: 做最小 CLI 冒烟检查**

Run:

```bash
cd /root/social-auto-upload
uv run sau --help
uv run sau tiktok --help
uv run sau instagram --help
uv run sau facebook --help
uv run sau scheduler --help
```

Expected:

- 所有 help 命令退出码为 0

- [ ] **Step 5: 提交文档和最终验证**

```bash
cd /root/social-auto-upload
git add README.md docs/CLI.md docs/install.md docs/update.md
git commit -m "docs: document overseas platform cli"
```

## Verification Checklist

- `uv run python -m unittest tests.test_sau_overseas_cli -v`
- `uv run python -m unittest tests.test_meta_api -v`
- `uv run python -m unittest tests.test_instagram_uploader -v`
- `uv run python -m unittest tests.test_facebook_uploader -v`
- `uv run python -m unittest tests.test_publish_scheduler -v`
- `uv run python -m unittest tests.test_sau_browser_cli tests.test_sau_bilibili_cli -v`
- `uv run sau --help`
- `uv run sau tiktok --help`
- `uv run sau instagram --help`
- `uv run sau facebook --help`
- `uv run sau scheduler --help`
