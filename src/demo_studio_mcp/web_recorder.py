"""
Scripted web recordings for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Plays Playwright actions behind a visible cursor. Only http(s) URLs are
allowed unless DEMO_STUDIO_ALLOW_FILE_URLS=1.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import urlparse

from demo_studio_mcp.binaries import launch_browser
from demo_studio_mcp.models import WebAction

ROOT = Path(__file__).resolve().parent
OVERLAY = ROOT / "templates" / "cursor_overlay.js"


class RecordingError(Exception):
    def __init__(self, index: int, selector: str, message: str, video: Path | None):
        super().__init__(message)
        self.index = index
        self.selector = selector
        self.video = video


def url_allowed(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme in ("http", "https"):
        return True
    if parsed.scheme == "file" and os.environ.get("DEMO_STUDIO_ALLOW_FILE_URLS") == "1":
        return True
    return False


def record_walkthrough(url: str, actions: list[WebAction], viewport: tuple[int, int], output_dir: Path) -> Path:
    if not url_allowed(url):
        raise RuntimeError("url must be http or https (file URLs need DEMO_STUDIO_ALLOW_FILE_URLS=1)")
    for action in actions:
        if action.url and not url_allowed(action.url):
            raise RuntimeError(f"action url is not allowed: {action.url}")
    from playwright.sync_api import sync_playwright

    output_dir.mkdir(parents=True, exist_ok=True)
    video_path: Path | None = None
    with sync_playwright() as playwright:
        browser = launch_browser(playwright, headless=True)
        context = browser.new_context(
            viewport={"width": viewport[0], "height": viewport[1]},
            record_video_dir=str(output_dir),
            record_video_size={"width": viewport[0], "height": viewport[1]},
        )
        page = context.new_page()
        if OVERLAY.is_file():
            page.add_init_script(path=str(OVERLAY))
        try:
            page.goto(url, timeout=15000, wait_until="domcontentloaded")
            for index, action in enumerate(actions):
                try:
                    _act(page, action)
                except Exception as exc:
                    print(f"web action {index} failed: {exc}", file=sys.stderr)
                    context.close()
                    browser.close()
                    video_path = _latest_video(output_dir)
                    raise RecordingError(index, action.selector or action.url or action.type, str(exc), video_path) from exc
        finally:
            if video_path is None:
                context.close()
                browser.close()
                video_path = _latest_video(output_dir)
    if video_path is None or not video_path.is_file():
        raise RuntimeError("Playwright did not write a video")
    return video_path


def _act(page, action: WebAction) -> None:
    timeout = action.timeout_ms or 10000
    kind = action.type
    if kind == "goto":
        if not action.url:
            raise RuntimeError("goto requires url")
        page.goto(action.url, timeout=timeout, wait_until="domcontentloaded")
        return
    if kind == "wait":
        page.wait_for_timeout(action.ms or 0)
        return
    if kind == "wait_for":
        if not action.selector:
            raise RuntimeError("wait_for requires selector")
        page.wait_for_selector(action.selector, timeout=timeout)
        return
    if kind in ("click", "fill", "hover", "scroll") and action.selector:
        _move(page, action.selector, timeout)
    if kind == "click":
        page.evaluate("() => window.__demoCursor && window.__demoCursor.click()")
        page.click(action.selector or "", timeout=timeout)
    elif kind == "fill":
        shown = "***" if action.selector and "password" in action.selector.lower() else (action.text or "")
        print(f"fill {action.selector} text={shown}", file=sys.stderr)
        page.evaluate("(on) => window.__demoCursor && window.__demoCursor.typePulse(on)", True)
        page.fill(action.selector or "", action.text or "", timeout=timeout)
        page.evaluate("(on) => window.__demoCursor && window.__demoCursor.typePulse(on)", False)
    elif kind == "press":
        page.keyboard.press(action.key or "Enter")
    elif kind == "hover":
        page.hover(action.selector or "", timeout=timeout)
    elif kind == "scroll":
        if action.selector:
            page.locator(action.selector).evaluate("(el, dy) => el.scrollBy(0, dy)", action.dy or 0)
        else:
            page.mouse.wheel(0, action.dy or 0)
    else:
        raise RuntimeError(f"unsupported action {kind}")


def _move(page, selector: str, timeout: int) -> None:
    box = page.locator(selector).bounding_box(timeout=timeout)
    if not box:
        raise RuntimeError(f"selector not visible: {selector}")
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    page.evaluate("([x, y]) => window.__demoCursor && window.__demoCursor.moveTo(x, y)", [x, y])


def _latest_video(folder: Path) -> Path | None:
    videos = sorted(folder.glob("*.webm"), key=lambda path: path.stat().st_mtime)
    if not videos:
        videos = sorted(folder.glob("*.mp4"), key=lambda path: path.stat().st_mtime)
    return videos[-1] if videos else None
