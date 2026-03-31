# Overseas Platform Phase 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 补齐 `Instagram` / `Facebook Page` 的真实发帖能力与定时发帖链路，并新增浏览器自动化 `X/Twitter` 平台的登录、校验和文本/图文/视频发帖能力。

**Architecture:** 保持 [sau_cli.py](/root/social-auto-upload/.worktrees/overseas-platform-phase2/sau_cli.py) 为唯一 CLI 入口，负责 parser、request 组装和调度策略；Phase 2 里所有 Instagram/Facebook 定时请求都统一由 CLI 落到本地 managed scheduler，不走 native scheduling。真实发布逻辑继续留在 `uploader/instagram_uploader/`、`uploader/facebook_uploader/`，新增 `uploader/x_uploader/` 负责 X 浏览器自动化；Meta Graph API 的 HTTP 能力继续沉在 `uploader/meta_api/`。

**Tech Stack:** Python 3.10+, `argparse`, `asyncio`, `dataclasses`, `pathlib`, `requests`, stdlib `sqlite3`, `unittest`, existing Patchright/Playwright browser automation stack

---

## File Structure

### New files

- `tests/test_x_uploader.py`
  - 锁定 X login/check/text/images/video posting 行为与错误归一化
- `uploader/x_uploader/__init__.py`
  - 导出 X uploader 主入口
- `uploader/x_uploader/main.py`
  - X 登录、校验、文本发帖、图文发帖、视频发帖

### Modified files

- `sau_cli.py`
  - 新增 `x` parser / dispatch，并把 Instagram/Facebook 即时/定时分流接到真实发布逻辑
- `tests/test_sau_overseas_cli.py`
  - 增加 X parser / dispatch 契约和 Instagram/Facebook 调度/即时发布新断言
- `tests/test_meta_api.py`
  - 增加 Instagram/Facebook 真发布所需 Meta client 请求与 payload 映射测试
- `tests/test_instagram_uploader.py`
  - 从 “guard + placeholder” 扩成真实 publish flow 和 schedule_error 边界测试
- `tests/test_facebook_uploader.py`
  - 从 “guard + placeholder” 扩成真实 publish flow 和 schedule_error 边界测试
- `tests/test_publish_scheduler.py`
  - 增加 Instagram/Facebook 真发布 dispatch 覆盖
- `uploader/overseas_common.py`
  - 沉淀 Facebook request dataclass，并新增 X request dataclass / 结果模型
- `uploader/meta_api/client.py`
  - 新增 Instagram/Facebook 真发布所需 Graph API helper
- `uploader/meta_api/runtime.py`
  - 补充发布前 target 校验需要的 runtime helper
- `uploader/instagram_uploader/main.py`
  - 改为真实视频/图文发布 + 定时策略
- `uploader/facebook_uploader/main.py`
  - 改为真实视频/图文发布 + 定时策略
- `uploader/publish_scheduler/runner.py`
  - 对接完成后的 Instagram/Facebook 发布适配器；不新增 X schedule
- `README.md`
  - 更新能力矩阵与 X 平台说明
- `docs/CLI.md`
  - 增加 `sau x ...` 契约，并把 Instagram/Facebook 从 placeholder 文案改成真实发布文案
- `docs/install.md`
  - 增加 X 浏览器运行前置条件
- `docs/update.md`
  - 增加 X 自检命令与 Phase 2 自检说明

## Task 1: 用测试锁定 Phase 2 CLI 合约和 X 平台入口

**Files:**
- Modify: `tests/test_sau_overseas_cli.py`
- Reference: `sau_cli.py`
- Reference: `docs/superpowers/specs/2026-03-31-overseas-platform-phase2-design.md`

- [ ] **Step 1: 为 X parser 写失败测试**

在 `tests/test_sau_overseas_cli.py` 中增加 parser 测试，锁定以下命令：

```python
def test_x_login_parser(self):
    parser = sau_cli.build_parser()
    args = parser.parse_args(["x", "login", "--account", "brand"])
    self.assertEqual(args.platform, "x")
    self.assertEqual(args.action, "login")


def test_x_post_text_parser(self):
    parser = sau_cli.build_parser()
    args = parser.parse_args(["x", "post-text", "--account", "brand", "--text", "hello"])
    self.assertEqual(args.text, "hello")


def test_x_post_video_rejects_schedule_flag(self):
    with tempfile.TemporaryDirectory() as tmp_dir:
        video = Path(tmp_dir) / "clip.mp4"
        video.write_bytes(b"video")
        parser = sau_cli.build_parser()
        with self.assertRaises(SystemExit):
            parser.parse_args([
                "x", "post-video",
                "--account", "brand",
                "--file", str(video),
                "--text", "launch",
                "--schedule", "2026-04-01 20:00",
            ])
```

- [ ] **Step 2: 为 dispatch 行为写失败测试**

继续加 dispatch/request 映射测试：

```python
def test_dispatch_x_post_images_builds_request(self):
    args = Namespace(
        platform="x",
        action="post-images",
        account="brand",
        images=[Path("a.jpg"), Path("b.jpg")],
        text="launch",
    )
    with patch("sau_cli.post_x_images", new=AsyncMock()) as mock_post:
        asyncio.run(sau_cli.dispatch(args))
    request = mock_post.await_args.args[0]
    self.assertEqual(request.account_name, "brand")
    self.assertEqual(request.text, "launch")
    self.assertEqual(request.image_files, [Path("a.jpg"), Path("b.jpg")])
```

同时加 Instagram/Facebook 即时发布和调度分流断言，确认 Phase 2 目标仍保持：

- `instagram upload-video --schedule` 会 enqueue 到本地 scheduler
- `facebook upload-note --schedule` 会 enqueue 到本地 scheduler

- [ ] **Step 3: 跑测试确认失败**

Run:

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
/root/.local/bin/uv run python -m unittest tests.test_sau_overseas_cli -v
```

Expected:

- FAIL，提示 `x` parser / dispatch 尚未实现，或即时/调度行为断言仍旧不满足

- [ ] **Step 4: 提交测试变更**

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
git add tests/test_sau_overseas_cli.py
git commit -m "test: define phase2 cli contract"
```

## Task 2: 扩共享请求模型和 Meta client，补真发布基础能力

**Files:**
- Modify: `uploader/overseas_common.py`
- Modify: `uploader/meta_api/client.py`
- Modify: `uploader/meta_api/runtime.py`
- Modify: `tests/test_meta_api.py`

- [ ] **Step 1: 为 Meta 真发布 helper 写失败测试**

在 `tests/test_meta_api.py` 中补充最小 client 测试，锁定需要的 helper：

```python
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
```

- [ ] **Step 2: 在 `uploader/overseas_common.py` 补共享 request dataclass**

补齐并统一：

```python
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


@dataclass(slots=True)
class XTextPostRequest:
    account_name: str
    text: str


@dataclass(slots=True)
class XImagePostRequest:
    account_name: str
    image_files: list[Path]
    text: str


@dataclass(slots=True)
class XVideoPostRequest:
    account_name: str
    video_file: Path
    text: str
```

- [ ] **Step 3: 在 `uploader/meta_api/client.py` 补真发布 helper**

至少新增并对外导出这些 helper：

- `create_instagram_media_container(...)`
- `publish_instagram_media(...)`
- `publish_facebook_photo(...)`
- `publish_facebook_video(...)`

要求：

- 每个 helper 都做 `response.raise_for_status()`
- 每个 helper 都校验 `response.json()` 必须是 dict
- 缺关键字段时抛 `RuntimeError`

- [ ] **Step 4: 在 `uploader/meta_api/runtime.py` 补发布前 runtime helper**

增加轻量 helper，避免 Instagram/Facebook adapter 重复做 runtime 字段解析：

- `get_instagram_publish_target(payload: dict) -> tuple[str, str]`
- `get_facebook_publish_target(payload: dict) -> tuple[str, str]`

- [ ] **Step 5: 跑共享层测试**

Run:

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
/root/.local/bin/uv run python -m unittest tests.test_meta_api -v
```

Expected:

- PASS，Meta runtime/client 测试全绿

- [ ] **Step 6: 提交共享层改动**

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
git add uploader/overseas_common.py uploader/meta_api/client.py uploader/meta_api/runtime.py tests/test_meta_api.py
git commit -m "feat: add phase2 publish primitives"
```

## Task 3: 实现 Facebook Page 真实发帖和定时策略

**Files:**
- Modify: `uploader/facebook_uploader/main.py`
- Modify: `tests/test_facebook_uploader.py`
- Modify: `tests/test_sau_overseas_cli.py`

- [ ] **Step 1: 先写 Facebook adapter 的失败测试**

在 `tests/test_facebook_uploader.py` 中新增最小 publish-path 覆盖：

```python
@patch("uploader.facebook_uploader.main.publish_facebook_photo")
@patch("uploader.facebook_uploader.main._load_facebook_account_state")
def test_upload_note_publishes_single_photo_immediately(self, mock_state, mock_publish):
    mock_state.return_value = {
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
    self.assertEqual(result["post_id"], "123_456")
```

再补一个 schedule 边界测试：

- adapter 如果收到未来 `publish_date`，明确抛 `schedule_error`
- CLI 的 `--schedule` 由上层分流到 managed scheduler，adapter 不再负责调度策略

- [ ] **Step 2: 实现 Facebook publish 行为**

在 `uploader/facebook_uploader/main.py` 内完成：

- 单图 note -> `publish_facebook_photo(... published=True ...)`
- 多图 note -> 先逐张 unpublished 上传，再收口到最终 feed/photo post
- video -> `publish_facebook_video(...)`
- 删除或收口 `should_use_facebook_native_schedule()` 这类 Phase 2 不再需要的策略接口，让 scheduler policy 收敛到 CLI

要求：

- publish 前先做 runtime state 校验和本地文件存在性校验
- 一旦进入真实 publish 路径，就不能再用 “not implemented yet” 作为正常结果

- [ ] **Step 3: 跑 Facebook 测试**

Run:

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
/root/.local/bin/uv run python -m unittest tests.test_facebook_uploader tests.test_sau_overseas_cli -v
```

Expected:

- PASS，Facebook adapter 与 CLI 分流覆盖通过

- [ ] **Step 4: 提交 Facebook 改动**

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
git add uploader/facebook_uploader/main.py tests/test_facebook_uploader.py tests/test_sau_overseas_cli.py
git commit -m "feat: implement facebook page publishing"
```

## Task 4: 实现 Instagram 真实发帖和定时策略

**Files:**
- Modify: `uploader/instagram_uploader/main.py`
- Modify: `tests/test_instagram_uploader.py`
- Modify: `tests/test_sau_overseas_cli.py`

- [ ] **Step 1: 先写 Instagram adapter 的失败测试**

在 `tests/test_instagram_uploader.py` 中新增最小真实 publish 覆盖：

```python
@patch("uploader.instagram_uploader.main.publish_instagram_media")
@patch("uploader.instagram_uploader.main.create_instagram_media_container")
@patch("uploader.instagram_uploader.main._load_instagram_account_state")
def test_upload_note_publishes_single_image_immediately(self, mock_state, mock_create, mock_publish):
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
        result = asyncio.run(ig_main.upload_instagram_note(request))
    self.assertEqual(result["id"], "publish-1")
```

再补：

- 轮播 children/container publish 测试
- video publish 测试
- adapter 收到未来 `publish_date` 时的 `schedule_error` 测试

- [ ] **Step 2: 实现 Instagram publish 行为**

在 `uploader/instagram_uploader/main.py` 内完成：

- 单图 note -> 创建单图 container 再 publish
- 多图 note -> 创建 children container，再创建 carousel container，再 publish
- video -> 创建 video container 再 publish
- `publish_date` 存在时，不在 adapter 内部分流，而是明确抛 `schedule_error`

要求：

- 继续复用 `build_instagram_caption()`
- 保留现有 auth/capability 错误归一化风格
- 不能再把 “local files not implemented” 当作稳定返回

- [ ] **Step 3: 跑 Instagram 测试**

Run:

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
/root/.local/bin/uv run python -m unittest tests.test_instagram_uploader tests.test_sau_overseas_cli -v
```

Expected:

- PASS，Instagram adapter 与 CLI 分流覆盖通过

- [ ] **Step 4: 提交 Instagram 改动**

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
git add uploader/instagram_uploader/main.py tests/test_instagram_uploader.py tests/test_sau_overseas_cli.py
git commit -m "feat: implement instagram publishing"
```

## Task 5: 新增 X/Twitter 浏览器自动化 uploader 与 CLI

**Files:**
- Create: `uploader/x_uploader/__init__.py`
- Create: `uploader/x_uploader/main.py`
- Create: `tests/test_x_uploader.py`
- Modify: `sau_cli.py`
- Modify: `tests/test_sau_overseas_cli.py`

- [ ] **Step 1: 先写 X uploader 与 CLI 的失败测试**

在 `tests/test_x_uploader.py` 中加最小 contract：

```python
def test_check_x_account_returns_false_when_cookie_file_missing(self):
    with TemporaryDirectory() as tmp_dir:
        account_file = Path(tmp_dir) / "x_brand.json"
        with patch("uploader.x_uploader.main.resolve_account_file", return_value=account_file):
            self.assertFalse(asyncio.run(x_main.check_x_account("brand")))


def test_post_text_requires_non_empty_text(self):
    request = XTextPostRequest(account_name="brand", text=" ")
    with self.assertRaises(CliOperationError) as ctx:
        asyncio.run(x_main.post_x_text(request))
    self.assertEqual(ctx.exception.category, "publish_error")


def test_post_images_accepts_empty_text_with_valid_image_count(self):
    with TemporaryDirectory() as tmp_dir:
        image = Path(tmp_dir) / "a.jpg"
        image.write_bytes(b"img")
        request = XImagePostRequest(account_name="brand", image_files=[image], text="")
        with patch("uploader.x_uploader.main._post_with_context", new=AsyncMock(return_value={"post_id": "1"})):
            result = asyncio.run(x_main.post_x_images(request))
    self.assertEqual(result["post_id"], "1")
```

在 `tests/test_sau_overseas_cli.py` 中加：

- `sau x login`
- `sau x check`
- `sau x post-text`
- `sau x post-images`
- `sau x post-video`

的 parser / dispatch 覆盖

- [ ] **Step 2: 实现 X browser uploader**

在 `uploader/x_uploader/main.py` 实现：

- `login_x_account(account_name: str, headless: bool = False) -> dict`
- `check_x_account(account_name: str) -> bool`
- `post_x_text(request: XTextPostRequest) -> dict`
- `post_x_images(request: XImagePostRequest) -> dict`
- `post_x_video(request: XVideoPostRequest) -> dict`

要求：

- runtime state 存在 `cookies/x_<account>.json`
- login 走浏览器交互并保存 storage state
- check 复用存储态打开 X，验证会话有效且能进入 compose 入口
- 发帖前验证文本/媒体文件存在性
- `post-images` 允许 1 到 4 张图片
- `post-images` / `post-video` 允许空文本，`post-text` 不允许空文本
- 用 `CliOperationError` 归一化登录失效、页面找不到、上传失败等问题

- [ ] **Step 3: 在 `sau_cli.py` 接入 X**

新增 parser：

```python
x_parser = platform_parsers.add_parser("x", help="X operations")
```

并接入 dispatch：

- `login`
- `check`
- `post-text`
- `post-images`
- `post-video`

要求：

- X 不暴露 `--schedule`
- 立即发布成功后打印平台明确的成功消息

- [ ] **Step 4: 跑 X 相关测试**

Run:

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
/root/.local/bin/uv run python -m unittest tests.test_x_uploader tests.test_sau_overseas_cli -v
```

Expected:

- PASS，X uploader 与 CLI 测试通过

- [ ] **Step 5: 提交 X 改动**

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
git add uploader/x_uploader/__init__.py uploader/x_uploader/main.py tests/test_x_uploader.py sau_cli.py tests/test_sau_overseas_cli.py
git commit -m "feat: add x browser publisher"
```

## Task 6: 补 scheduler / 文档并做最终回归验证

**Files:**
- Modify: `uploader/publish_scheduler/runner.py`
- Modify: `tests/test_publish_scheduler.py`
- Modify: `README.md`
- Modify: `docs/CLI.md`
- Modify: `docs/install.md`
- Modify: `docs/update.md`

- [ ] **Step 1: 完成 scheduler 对真实 Meta 发布的覆盖**

在 `tests/test_publish_scheduler.py` 增加断言：

- due Instagram/Facebook jobs 会 dispatch 到真实 adapter
- X 平台不会被 scheduler 注册为支持对象

然后在 `uploader/publish_scheduler/runner.py` 内保持：

- Instagram/Facebook scheduled job -> 真实 upload adapter，`publish_date=0`
- unsupported platform/action -> 明确抛错

- [ ] **Step 2: 更新文档**

要求：

- `README.md` 能力矩阵去掉 Instagram/Facebook 的 placeholder 口径
- `docs/CLI.md` 增加 `sau x ...`
- `docs/install.md` 增加 X 浏览器依赖和登录前置
- `docs/update.md` 增加 X 自检命令

- [ ] **Step 3: 跑最终测试**

Run:

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
/root/.local/bin/uv run python -m unittest \
  tests.test_sau_overseas_cli \
  tests.test_meta_api \
  tests.test_instagram_uploader \
  tests.test_facebook_uploader \
  tests.test_publish_scheduler \
  tests.test_x_uploader \
  tests.test_sau_browser_cli \
  tests.test_sau_bilibili_cli -v
```

Expected:

- PASS，新增海外/X 测试全绿
- PASS，既有 browser / bilibili CLI 不回归

- [ ] **Step 4: 跑最小 CLI 冒烟**

Run:

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
/root/.local/bin/uv run sau --help
/root/.local/bin/uv run sau instagram --help
/root/.local/bin/uv run sau facebook --help
/root/.local/bin/uv run sau x --help
/root/.local/bin/uv run sau scheduler --help
```

Expected:

- 所有 help 命令 exit 0

- [ ] **Step 5: 提交最终收尾**

```bash
cd /root/social-auto-upload/.worktrees/overseas-platform-phase2
git add uploader/publish_scheduler/runner.py tests/test_publish_scheduler.py README.md docs/CLI.md docs/install.md docs/update.md
git commit -m "docs: finalize overseas platform phase2"
```

## Verification Checklist

- `tests.test_sau_overseas_cli` 覆盖 `instagram` / `facebook` / `x` / `scheduler`
- `tests.test_meta_api` 覆盖新增 Meta publish helper
- `tests.test_instagram_uploader` 覆盖真实即时/定时发布路径
- `tests.test_facebook_uploader` 覆盖真实即时/定时发布路径
- `tests.test_x_uploader` 覆盖 X login/check/posting 路径
- `tests.test_publish_scheduler` 覆盖真实 Meta due-job dispatch
- `tests.test_sau_browser_cli` / `tests.test_sau_bilibili_cli` 不回归
- `sau --help`、`sau instagram --help`、`sau facebook --help`、`sau x --help`、`sau scheduler --help` 全部 exit 0
