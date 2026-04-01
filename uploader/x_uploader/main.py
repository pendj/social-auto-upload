from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Iterable

from patchright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright

from conf import LOCAL_CHROME_PATH
from uploader.overseas_common import (
    CliOperationError,
    XImagePostRequest,
    XTextPostRequest,
    XVideoPostRequest,
    resolve_account_file,
)

X_HOME_URL = "https://x.com/home"
X_LOGIN_URL = "https://x.com/i/flow/login"
X_COMPOSE_URL = "https://x.com/compose/post"
X_LOGIN_TIMEOUT_SECONDS = 300
X_UI_POLL_INTERVAL_SECONDS = 1.0
X_COMPOSE_SELECTORS = (
    "[data-testid='SideNav_NewTweet_Button']",
    "a[href='/compose/post']",
)
X_TEXTBOX_SELECTORS = (
    "[data-testid='tweetTextarea_0']",
    "div[role='textbox']",
)
X_FILE_INPUT_SELECTOR = "input[type='file']"
X_POST_BUTTON_SELECTORS = (
    "[data-testid='tweetButtonInline']",
    "[data-testid='tweetButton']",
)


def _raise_x_error(
    *,
    category: str,
    action: str,
    account_name: str,
    retryable: bool,
    next_action: str,
    message: str,
) -> None:
    raise CliOperationError(
        category=category,
        platform="x",
        action=action,
        account_name=account_name,
        retryable=retryable,
        next_action=next_action,
        message=message,
    )


def _normalize_text(text: str) -> str:
    return text.strip()


def _ensure_non_empty_text(*, action: str, account_name: str, text: str) -> str:
    normalized_text = _normalize_text(text)
    if not normalized_text:
        _raise_x_error(
            category="publish_error",
            action=action,
            account_name=account_name,
            retryable=False,
            next_action=f"rerun sau x {action} --account {account_name} with non-empty text",
            message="X text content cannot be empty",
        )
    return normalized_text


def _ensure_existing_files(*, action: str, account_name: str, files: Iterable[Path]) -> list[Path]:
    resolved_files = [Path(file) for file in files]
    for file_path in resolved_files:
        if not file_path.exists():
            _raise_x_error(
                category="publish_error",
                action=action,
                account_name=account_name,
                retryable=False,
                next_action="check the media file path and rerun the command",
                message=f"media file does not exist: {file_path}",
            )
    return resolved_files


def _ensure_valid_image_count(*, account_name: str, image_files: list[Path]) -> None:
    if len(image_files) < 1 or len(image_files) > 4:
        _raise_x_error(
            category="publish_error",
            action="post-images",
            account_name=account_name,
            retryable=False,
            next_action="rerun sau x post-images with between 1 and 4 images",
            message="X image posts require between 1 and 4 images",
        )


def _resolve_account_state_file(account_name: str) -> Path:
    return resolve_account_file("x", account_name)


def _is_auth_issue(exc: Exception) -> bool:
    message = str(exc).lower()
    markers = ("login", "sign in", "session", "cookie", "storage state", "not authenticated")
    return any(marker in message for marker in markers)


def _is_capability_issue(exc: Exception) -> bool:
    message = str(exc).lower()
    markers = ("compose", "textbox", "tweetbutton", "file input", "upload")
    return any(marker in message for marker in markers)


def _normalize_runtime_error(action: str, account_name: str, exc: Exception) -> None:
    if isinstance(exc, CliOperationError):
        raise exc
    if _is_auth_issue(exc):
        category = "auth_error"
        retryable = True
        next_action = f"rerun sau x login --account {account_name}"
    elif _is_capability_issue(exc):
        category = "capability_error"
        retryable = False
        next_action = "check whether the current X web compose flow changed"
    else:
        category = "publish_error" if action.startswith("post-") else "auth_error"
        retryable = action.startswith("post-")
        next_action = f"rerun sau x {action} --account {account_name}"
    _raise_x_error(
        category=category,
        action=action,
        account_name=account_name,
        retryable=retryable,
        next_action=next_action,
        message=str(exc),
    )


async def _launch_browser(playwright: Playwright, *, headless: bool) -> Browser:
    if LOCAL_CHROME_PATH:
        return await playwright.chromium.launch(headless=headless, executable_path=LOCAL_CHROME_PATH)
    return await playwright.chromium.launch(headless=headless, channel="chrome")


async def _locator_exists(page: Page, selector: str) -> bool:
    return bool(await page.locator(selector).count())


async def _wait_for_first_selector(page: Page, selectors: tuple[str, ...], timeout_seconds: float = 15.0):
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        for selector in selectors:
            locator = page.locator(selector).first
            if await locator.count():
                return locator
        await asyncio.sleep(X_UI_POLL_INTERVAL_SECONDS)
    raise RuntimeError(f"X page missing expected selectors: {selectors}")


async def _page_requires_login(page: Page) -> bool:
    current_url = page.url.lower()
    if "/i/flow/login" in current_url or "/login" in current_url:
        return True
    if await page.get_by_text("Sign in", exact=False).count():
        return True
    return False


async def _open_compose_entry(page: Page) -> None:
    if not await _locator_exists(page, X_TEXTBOX_SELECTORS[0]):
        try:
            compose_button = await _wait_for_first_selector(page, X_COMPOSE_SELECTORS, timeout_seconds=10.0)
            await compose_button.click()
        except Exception:
            await page.goto(X_COMPOSE_URL, wait_until="domcontentloaded")
    await _wait_for_first_selector(page, X_TEXTBOX_SELECTORS, timeout_seconds=15.0)


async def _open_authenticated_context(
    account_name: str,
    *,
    action: str,
) -> tuple[Playwright, Browser, BrowserContext, Page]:
    account_file = _resolve_account_state_file(account_name)
    if not account_file.exists():
        _raise_x_error(
            category="auth_error",
            action=action,
            account_name=account_name,
            retryable=False,
            next_action=f"run sau x login --account {account_name} first",
            message="X login state file is missing",
        )

    try:
        playwright = await async_playwright().start()
        browser = await _launch_browser(playwright, headless=True)
        context = await browser.new_context(storage_state=str(account_file))
        page = await context.new_page()
        await page.goto(X_HOME_URL, wait_until="domcontentloaded")
        if await _page_requires_login(page):
            await browser.close()
            await playwright.stop()
            _raise_x_error(
                category="auth_error",
                action=action,
                account_name=account_name,
                retryable=True,
                next_action=f"rerun sau x login --account {account_name}",
                message="X session is no longer valid",
            )
        return playwright, browser, context, page
    except Exception as exc:
        _normalize_runtime_error(action, account_name, exc)


async def _close_playwright(playwright: Playwright | None) -> None:
    if playwright is not None:
        await playwright.stop()


async def _close_browser(browser: Browser | None) -> None:
    if browser is not None:
        await browser.close()


async def _close_playwright_context(context: BrowserContext | None) -> None:
    if context is not None:
        await context.close()


async def _resolve_post_button(page: Page):
    return await _wait_for_first_selector(page, X_POST_BUTTON_SELECTORS, timeout_seconds=15.0)


async def _resolve_textbox(page: Page):
    return await _wait_for_first_selector(page, X_TEXTBOX_SELECTORS, timeout_seconds=15.0)


async def _fill_compose_text(page: Page, text: str) -> None:
    if not text:
        return
    textbox = await _resolve_textbox(page)
    await textbox.click()
    try:
        await textbox.fill(text)
    except Exception:
        await page.keyboard.type(text)


async def _attach_media(page: Page, media_files: list[Path]) -> None:
    if not media_files:
        return
    file_input = page.locator(X_FILE_INPUT_SELECTOR).first
    if not await file_input.count():
        raise RuntimeError("x compose file input is not available")
    await file_input.set_input_files([str(file_path) for file_path in media_files])


async def _submit_post(page: Page) -> dict:
    post_button = await _resolve_post_button(page)
    await post_button.click()
    await page.wait_for_timeout(1500)
    current_url = page.url
    post_id = ""
    if "/status/" in current_url:
        post_id = current_url.rstrip("/").split("/status/")[-1]
    return {"post_id": post_id}


async def _post_with_context(
    *,
    account_name: str,
    action: str,
    text: str,
    image_files: list[Path] | None = None,
    video_file: Path | None = None,
) -> dict:
    playwright: Playwright | None = None
    browser: Browser | None = None
    context: BrowserContext | None = None
    try:
        playwright, browser, context, page = await _open_authenticated_context(account_name, action=action)
        await _open_compose_entry(page)
        await _fill_compose_text(page, text)
        media_files = image_files or ([video_file] if video_file else [])
        await _attach_media(page, media_files)
        return await _submit_post(page)
    except Exception as exc:
        _normalize_runtime_error(action, account_name, exc)
    finally:
        await _close_playwright_context(context)
        await _close_browser(browser)
        await _close_playwright(playwright)


async def login_x_account(account_name: str, headless: bool = False) -> dict:
    account_file = _resolve_account_state_file(account_name)
    try:
        async with async_playwright() as playwright:
            browser = await _launch_browser(playwright, headless=headless)
            try:
                context = await browser.new_context()
                page = await context.new_page()
                await page.goto(X_LOGIN_URL, wait_until="domcontentloaded")
                deadline = time.monotonic() + X_LOGIN_TIMEOUT_SECONDS
                while time.monotonic() < deadline:
                    if not await _page_requires_login(page):
                        await _open_compose_entry(page)
                        await context.storage_state(path=str(account_file))
                        return {
                            "success": True,
                            "message": "X login completed",
                            "account_file": str(account_file),
                        }
                    await asyncio.sleep(X_UI_POLL_INTERVAL_SECONDS)
            finally:
                await browser.close()
    except Exception as exc:
        _normalize_runtime_error("login", account_name, exc)

    _raise_x_error(
        category="auth_error",
        action="login",
        account_name=account_name,
        retryable=True,
        next_action=f"rerun sau x login --account {account_name}",
        message="Timed out waiting for X login to complete",
    )


async def check_x_account(account_name: str) -> bool:
    account_file = _resolve_account_state_file(account_name)
    if not account_file.exists():
        return False

    playwright: Playwright | None = None
    browser: Browser | None = None
    context: BrowserContext | None = None
    try:
        playwright, browser, context, page = await _open_authenticated_context(account_name, action="check")
        await _open_compose_entry(page)
        return True
    except CliOperationError as exc:
        if exc.category == "auth_error":
            return False
        raise
    finally:
        await _close_playwright_context(context)
        await _close_browser(browser)
        await _close_playwright(playwright)


async def post_x_text(request: XTextPostRequest) -> dict:
    text = _ensure_non_empty_text(action="post-text", account_name=request.account_name, text=request.text)
    return await _post_with_context(
        account_name=request.account_name,
        action="post-text",
        text=text,
    )


async def post_x_images(request: XImagePostRequest) -> dict:
    image_files = _ensure_existing_files(
        action="post-images",
        account_name=request.account_name,
        files=request.image_files,
    )
    _ensure_valid_image_count(account_name=request.account_name, image_files=image_files)
    return await _post_with_context(
        account_name=request.account_name,
        action="post-images",
        text=_normalize_text(request.text),
        image_files=image_files,
    )


async def post_x_video(request: XVideoPostRequest) -> dict:
    _ensure_existing_files(
        action="post-video",
        account_name=request.account_name,
        files=[request.video_file],
    )
    return await _post_with_context(
        account_name=request.account_name,
        action="post-video",
        text=_normalize_text(request.text),
        video_file=request.video_file,
    )
