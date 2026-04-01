# 安装说明

这个文档分成两部分：

- `For Humans`：给正常使用仓库的开发者、创作者、CLI 用户看
- `For AI Agents`：给 OpenClaw、Codex、Claude Code 一类 agent 看

如果你是“正在使用 agent 客户端的人”，想先给 agent 一段启动提示词，而不是直接阅读下面的执行细节，先看：

- [Agent Bootstrap Prompt](./agent-bootstrap.md)

## For Humans

### 1. 克隆项目

```bash
git clone https://github.com/dreammis/social-auto-upload.git
cd social-auto-upload
```

### 2. 创建虚拟环境

推荐使用 `uv`：

Windows PowerShell：

```powershell
uv venv
.venv\Scripts\activate
```

Linux / macOS：

```bash
uv venv
source .venv/bin/activate
```

### 3. 安装主线依赖

当前主线依赖已经放到 `pyproject.toml`，推荐直接执行：

```bash
uv pip install -e .
```

安装完成后，会注册 `sau` 命令。

### 4. 安装 patchright Chromium

当前主线使用 `patchright` 驱动浏览器。

国内用户推荐先指定镜像，再安装 Chromium。

Windows PowerShell：

```powershell
$env:PLAYWRIGHT_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright"; patchright install chromium
```

Linux / macOS：

```bash
PLAYWRIGHT_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright" patchright install chromium
```

### 5. 配置 conf.py

复制一份配置：

```bash
cp conf.example.py conf.py
```

Windows 也可以直接手动复制并重命名。

当前通常还会用到这些配置项：

- `LOCAL_CHROME_PATH`
- `LOCAL_CHROME_HEADLESS`
- `DEBUG_MODE`
- `META_APP_ID`
- `META_APP_SECRET`
- `META_CALLBACK_HOST`
- `META_CALLBACK_PORT`
- `META_CALLBACK_PATH`
- `META_CALLBACK_URL`
- `INSTAGRAM_MEDIA_PUBLIC_URL_MAP`

`XHS_SERVER` 目前只和小红书旧流程相关。

Meta（Instagram / Facebook）配置说明：

- `META_APP_ID` / `META_APP_SECRET`：Meta App 凭据，可直接写在 `conf.py`，也可用同名环境变量覆盖
- `META_CALLBACK_HOST` / `META_CALLBACK_PORT` / `META_CALLBACK_PATH`：本地 OAuth 回调监听地址
- `META_CALLBACK_URL`：完整回调 URL，默认由上面三项拼接
- `INSTAGRAM_MEDIA_PUBLIC_URL_MAP`：把本地图片/视频路径映射成 Instagram 可访问的公网 URL
- Instagram 仅支持 Business/Creator 账号链路
- Facebook 仅支持 Page 目标链路
- X 走浏览器自动化链路，首次登录前请确认本机 Chromium/Chrome 可正常打开 `https://x.com/`

### 6. 验证 CLI 是否可用

```bash
sau --help
sau douyin --help
sau kuaishou --help
sau xiaohongshu --help
sau bilibili --help
sau tiktok --help
sau x --help
sau instagram --help
sau facebook --help
sau scheduler --help
```

如果命令找不到，优先确认：

- 当前虚拟环境是否已激活
- 是否执行过 `uv pip install -e .`

### 7. 抖音主线示例

```bash
sau douyin login --account <account_name>
sau douyin check --account <account_name>
sau douyin upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
sau douyin upload-note --account <account_name> --images videos/1.png videos/2.png --title "图文标题" --note "图文正文"
```

### 8. 快手主线示例

```bash
sau kuaishou login --account <account_name>
sau kuaishou check --account <account_name>
sau kuaishou upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
sau kuaishou upload-note --account <account_name> --images videos/1.png videos/2.png videos/3.png --title "图文标题" --note "图文正文"
```

### 9. 小红书主线示例

```bash
sau xiaohongshu login --account <account_name>
sau xiaohongshu check --account <account_name>
sau xiaohongshu upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
sau xiaohongshu upload-note --account <account_name> --images videos/1.png videos/2.png videos/3.png --title "图文标题" --note "图文正文"
```

### 10. Bilibili 主线示例

```bash
sau bilibili login --account <account_name>
sau bilibili check --account <account_name>
sau bilibili upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tid 249
```

### 11. TikTok 主线示例

```bash
sau tiktok login --account <account_name>
sau tiktok check --account <account_name>
sau tiktok upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
```

### 12. X 主线示例

```bash
sau x login --account <account_name>
sau x check --account <account_name>
sau x post-text --account <account_name> --text "示例内容"
sau x post-images --account <account_name> --images videos/1.png videos/2.png --text "图文示例"
sau x post-video --account <account_name> --file videos/demo.mp4 --text "视频示例"
```

补充：

- X 登录默认使用有头浏览器，便于手动完成登录
- X 当前不支持 `--schedule`

### 13. Instagram 主线示例

```bash
sau instagram login --account brand
sau instagram check --account brand
sau instagram upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
sau instagram upload-note --account <account_name> --images videos/1.png videos/2.png --title "图文标题" --note "图文正文"
```

补充：

- Instagram 当前已接入真实上传链路
- 发布本地媒体前，需要配置 `INSTAGRAM_MEDIA_PUBLIC_URL_MAP`

### 14. Facebook 主线示例

```bash
sau facebook login --account brand --page-id 123456
sau facebook check --account brand
sau facebook upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
sau facebook upload-note --account <account_name> --images videos/1.png videos/2.png --title "图文标题" --note "图文正文"
```

补充：

- Facebook 当前已接入真实上传链路
- 定时发布由 `sau scheduler run-due` 负责触发

### 15. Scheduler 主线示例

```bash
sau scheduler run-due
```

补充说明：

- `creator` 之类的名字只是示例值，真正传的是用户自定义的 `account_name`
- 一个 `account_name` 对应一个账号文件，可以准备多个账号并发使用
- 浏览器平台统一元数据约定：
- 视频使用 `title + desc + tags`
- 图文使用 `title + note + tags`
- 用户不需要手动安装 `biliup`
- 首次运行 Bilibili 相关命令时，程序会自动下载 `biliup`
- 后续运行会自动检查上游 release 并自动更新
- Bilibili 登录建议由用户自己在本地真实终端里执行；如果终端里的二维码显示不完整，可直接打开当前目录下的 `qrcode.png` 扫码
- 如果国内网络访问 GitHub Release 较慢，可先用 `https://gh-proxy.com/` 或 `https://gh-proxy.org/` 辅助访问对应 release 地址排障
- 示例：
  - `https://gh-proxy.org/https://github.com/biliup/biliup/releases/download/v1.1.29/biliupR-v1.1.29-aarch64-linux.tar.xz`

## For AI Agents

如果你是一个可执行命令的 agent，请优先按下面顺序处理：

1. 先假设仓库根目录就是当前工作目录
2. 优先使用 `uv` 管理环境，不要默认回退到旧的 `requirements.txt`
3. 安装命令优先使用：

```bash
uv pip install -e .
```

4. 如需浏览器驱动，优先使用：

Windows PowerShell：

```powershell
$env:PLAYWRIGHT_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright"; patchright install chromium
```

Linux / macOS：

```bash
PLAYWRIGHT_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright" patchright install chromium
```

5. 安装完成后，优先检查：

```bash
sau --help
sau douyin --help
sau kuaishou --help
sau xiaohongshu --help
sau bilibili --help
sau tiktok --help
sau instagram --help
sau facebook --help
sau scheduler --help
```

6. 如果用户的目标是抖音或快手的登录、cookie 校验、视频上传、图文上传，优先走 CLI：

```bash
sau douyin login
sau douyin check
sau douyin upload-video
sau douyin upload-note

sau kuaishou login
sau kuaishou check
sau kuaishou upload-video
sau kuaishou upload-note

sau xiaohongshu login
sau xiaohongshu check
sau xiaohongshu upload-video
sau xiaohongshu upload-note

sau bilibili login
sau bilibili check
sau bilibili upload-video

sau tiktok login
sau tiktok check
sau tiktok upload-video

sau instagram login
sau instagram check
sau instagram upload-video
sau instagram upload-note

sau facebook login
sau facebook check
sau facebook upload-video
sau facebook upload-note

sau scheduler run-due
```

7. 如果用户明确在使用 skill 系统，再引导其阅读：

- `skills/douyin-upload/SKILL.md`
- `skills/douyin-upload/references/cli-contract.md`
- `skills/kuaishou-upload/SKILL.md`
- `skills/kuaishou-upload/references/cli-contract.md`
- `skills/xiaohongshu-upload/SKILL.md`
- `skills/xiaohongshu-upload/references/cli-contract.md`
- `skills/bilibili-upload/SKILL.md`
- `skills/bilibili-upload/references/cli-contract.md`

### 对 agent 的额外说明

- 当登录流程生成本地二维码图片时，不要只把图片路径发给用户
- 这类二维码图片本身就是给用户扫码的，agent 应优先直接展示/发送本地图片给用户扫码
- 如果环境支持查看本地图片，优先用查看图片能力把二维码展示出来；路径只作为补充信息
- Bilibili 登录当前不建议 agent 在非交互环境里直接代跑
- 正确做法是让用户自己在本地终端执行 `sau bilibili login --account <name>`；如果二维码显示不完整，再提示用户打开 `qrcode.png`
- `requirements.txt` 目前是历史兼容文件，不是主安装入口
- `uploader/` 是核心实现目录
- `sau_cli.py` 是当前 CLI 主入口
- `docs/legacy-web.md` 是历史 Web 版本说明，不保证当前可用
- Bilibili 首次运行时可能自动下载 `biliup`
