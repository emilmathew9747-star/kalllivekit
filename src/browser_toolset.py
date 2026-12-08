"""Native Playwright tools that give the voice agent direct browser control.

This is the fast, speech-tuned half of the browser stack. It owns a single
Chromium instance per agent job and exposes a small set of tools
(navigate, describe, find, click, type, screenshot, close) whose return values
are short sentences the LLM can say out loud.

The browser is visible when the agent runs on a desktop, so you can watch it
work, and headless automatically inside Docker, CI, and LiveKit Cloud. Override
with ``BROWSER_HEADLESS=true`` or ``BROWSER_HEADLESS=false``.

Long-tail Playwright features (network, console, PDF, tabs, ...) live in
``browser_mcp.py`` behind a handoff so this agent's tool list stays small.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv
from livekit.agents import RunContext, function_tool
from livekit.agents.llm import ToolFlag, Toolset
from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
)
from playwright.async_api import (
    TimeoutError as PlaywrightTimeoutError,
)

# Load local overrides (for example BROWSER_HEADLESS) before reading the config
# below. Existing environment variables win, so Docker and CI stay headless.
load_dotenv(".env.local")

logger = logging.getLogger("browser_toolset")

_FALSE_VALUES = {"0", "false", "no", "off", ""}


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in _FALSE_VALUES


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _default_headless() -> bool:
    """Visible on a desktop, headless where there is no screen to draw on."""
    explicit = os.getenv("BROWSER_HEADLESS")
    if explicit is not None:
        return explicit.strip().lower() not in _FALSE_VALUES

    # Containers, CI, and LiveKit Cloud have no display.
    if (
        Path("/.dockerenv").exists()
        or os.getenv("CI")
        or os.getenv("LIVEKIT_DEPLOYMENT")
    ):
        return True

    # A Linux host without an X/Wayland display cannot show a window.
    if sys.platform.startswith("linux") and not os.getenv("DISPLAY"):
        return True

    # Windows and macOS desktops: show the browser so the user can watch.
    return False


HEADLESS = _default_headless()
ACTION_TIMEOUT_MS = _env_int("BROWSER_TIMEOUT_MS", 15_000)
NAV_TIMEOUT_MS = _env_int("BROWSER_NAV_TIMEOUT_MS", 30_000)
MAX_ELEMENTS = _env_int("BROWSER_MAX_ELEMENTS", 20)
NO_SANDBOX = _env_bool("BROWSER_NO_SANDBOX", False)


def _default_output_dir() -> Path:
    """Save screenshots where the user can find them: the Desktop when present."""
    raw = os.getenv("BROWSER_OUTPUT_DIR")
    if raw:
        return Path(raw).expanduser()
    desktop = Path.home() / "Desktop"
    if desktop.is_dir():
        return desktop / "Kall Screenshots"
    return Path("output/browser")


def _friendly_screenshot_location(path: Path) -> str:
    """A spoken-friendly location, e.g. 'your Desktop in the Kall Screenshots folder'."""
    desktop = Path.home() / "Desktop"
    try:
        relative = path.resolve().relative_to(desktop.resolve())
    except (ValueError, OSError):
        return f'"{path}"'
    if relative.parent == Path("."):
        return f'your Desktop as "{path.name}"'
    return f'your Desktop in the "{relative.parent}" folder as "{path.name}"'


OUTPUT_DIR = _default_output_dir()
VIEWPORT = {"width": 1280, "height": 800}

# JavaScript that walks the page, tags visible interactive elements with a
# stable ``data-kall-ref``, and returns a compact, speech-friendly snapshot.
_SNAPSHOT_JS = r"""
(maxElements) => {
  const collapse = (s) => (s || "").replace(/\s+/g, " ").trim();
  const truncate = (s, n) => collapse(s).slice(0, n);

  const isVisible = (el) => {
    const style = window.getComputedStyle(el);
    if (!style || style.visibility === "hidden" || style.display === "none") return false;
    if (style.opacity === "0") return false;
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  };

  const roleOf = (el) => {
    const explicit = el.getAttribute("role");
    if (explicit) return explicit;
    const tag = el.tagName.toLowerCase();
    if (tag === "a") return "link";
    if (tag === "button" || tag === "summary") return "button";
    if (tag === "select") return "combobox";
    if (tag === "textarea") return "textbox";
    if (el.isContentEditable) return "textbox";
    if (tag === "input") {
      const type = (el.getAttribute("type") || "text").toLowerCase();
      if (["submit", "button", "reset", "image"].includes(type)) return "button";
      if (type === "checkbox") return "checkbox";
      if (type === "radio") return "radio";
      if (type === "search") return "searchbox";
      return "textbox";
    }
    return tag;
  };

  const nameOf = (el) => {
    const aria = el.getAttribute("aria-label");
    if (aria) return truncate(aria, 120);

    const labelledBy = el.getAttribute("aria-labelledby");
    if (labelledBy) {
      const text = labelledBy
        .split(/\s+/)
        .map((id) => {
          const node = document.getElementById(id);
          return node ? node.innerText : "";
        })
        .join(" ");
      if (collapse(text)) return truncate(text, 120);
    }

    const tag = el.tagName.toLowerCase();
    if (["input", "textarea", "select"].includes(tag)) {
      const placeholder = el.getAttribute("placeholder");
      if (placeholder) return truncate(placeholder, 120);
      const id = el.id;
      if (id) {
        const label = document.querySelector(`label[for="${CSS.escape(id)}"]`);
        if (label && collapse(label.innerText)) return truncate(label.innerText, 120);
      }
    }

    const img = el.querySelector("img[alt]");
    if (img && img.getAttribute("alt")) return truncate(img.getAttribute("alt"), 120);

    const title = el.getAttribute("title");
    if (title) return truncate(title, 120);

    return truncate(el.innerText || el.textContent || "", 120);
  };

  document.querySelectorAll("[data-kall-ref]").forEach((el) => {
    el.removeAttribute("data-kall-ref");
  });

  const selector = [
    "a[href]",
    "button",
    "input",
    "select",
    "textarea",
    "summary",
    '[role="button"]',
    '[role="link"]',
    '[role="checkbox"]',
    '[role="radio"]',
    '[role="tab"]',
    '[role="menuitem"]',
    '[role="combobox"]',
    '[role="switch"]',
    '[contenteditable="true"]',
  ].join(",");

  const elements = [];
  for (const el of document.querySelectorAll(selector)) {
    if (elements.length >= maxElements) break;
    if (!isVisible(el)) continue;

    const ref = elements.length + 1;
    el.setAttribute("data-kall-ref", String(ref));
    elements.push({
      ref,
      tag: el.tagName.toLowerCase(),
      role: roleOf(el),
      name: nameOf(el),
      href: el.tagName.toLowerCase() === "a" ? truncate(el.getAttribute("href"), 200) : "",
      disabled: el.disabled === true || el.getAttribute("aria-disabled") === "true",
    });
  }

  const headings = Array.from(document.querySelectorAll("h1,h2,h3"))
    .filter(isVisible)
    .slice(0, 10)
    .map((h) => ({ level: h.tagName.toLowerCase(), text: truncate(h.innerText, 160) }));

  return {
    title: document.title,
    url: location.href,
    headings,
    bodyText: truncate(document.body ? document.body.innerText : "", 800),
    elements,
  };
}
"""


class BrowserToolset(Toolset):
    """Headless Chromium tools tuned for a realtime voice agent."""

    def __init__(self) -> None:
        super().__init__(id="browser")
        self._lock = asyncio.Lock()
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    # ------------------------------------------------------------------ setup

    async def setup(self) -> BrowserToolset:
        # The browser launches lazily on first use so a missing Chromium binary
        # never prevents the voice agent from starting.
        await super().setup()
        return self

    async def aclose(self) -> None:
        async with self._lock:
            await self._stop_browser()
        await super().aclose()

    async def _stop_browser(self) -> None:
        for closer in (
            getattr(self._context, "close", None),
            getattr(self._browser, "close", None),
            getattr(self._playwright, "stop", None),
        ):
            if closer is None:
                continue
            try:
                await closer()
            except Exception:
                logger.debug("browser teardown step failed", exc_info=True)
        self._page = None
        self._context = None
        self._browser = None
        self._playwright = None

    async def _ensure_page(self) -> Page:
        if self._page is not None and not self._page.is_closed():
            return self._page

        if self._playwright is None:
            self._playwright = await async_playwright().start()

        if self._browser is None or not self._browser.is_connected():
            launch_args = ["--disable-dev-shm-usage"]
            if NO_SANDBOX:
                launch_args.append("--no-sandbox")
            logger.info(
                "Launching Chromium (headless=%s, visible_window=%s)",
                HEADLESS,
                not HEADLESS,
            )
            self._browser = await self._playwright.chromium.launch(
                headless=HEADLESS, args=launch_args
            )

        if self._context is None:
            self._context = await self._browser.new_context(
                viewport=VIEWPORT,
                accept_downloads=False,
            )

        self._page = await self._context.new_page()
        self._page.set_default_timeout(ACTION_TIMEOUT_MS)
        self._page.set_default_navigation_timeout(NAV_TIMEOUT_MS)
        return self._page

    # ------------------------------------------------------------- primitives

    async def _snapshot(self, max_elements: int = MAX_ELEMENTS) -> dict[str, Any]:
        page = await self._ensure_page()
        data = await page.evaluate(_SNAPSHOT_JS, max_elements)
        if not isinstance(data, dict):
            return {
                "title": "",
                "url": page.url,
                "headings": [],
                "bodyText": "",
                "elements": [],
            }
        return data

    def _format_snapshot(
        self,
        snap: dict[str, Any],
        *,
        element_limit: int = MAX_ELEMENTS,
        include_body: bool = True,
    ) -> str:
        lines = [
            f"Page: {snap.get('title') or '(untitled)'}",
            f"URL: {snap.get('url', '')}",
        ]

        headings = snap.get("headings") or []
        if headings:
            lines.append(
                "Headings: "
                + "; ".join(f"{h['level']} {h['text']}" for h in headings[:8])
            )

        body = (snap.get("bodyText") or "").strip()
        if include_body and body:
            lines.append(f"Text: {body[:400]}")

        elements = snap.get("elements") or []
        if elements:
            lines.append("Interactive elements:")
            for el in elements[:element_limit]:
                label = el.get("role") or el.get("tag") or "element"
                href = el.get("href")
                detail = f" -> {href}" if href else ""
                disabled = " (disabled)" if el.get("disabled") else ""
                name = el.get("name") or "(no label)"
                lines.append(f'[{el["ref"]}] {label}{detail} "{name}"{disabled}')
        else:
            lines.append("No interactive elements found.")

        return "\n".join(lines)

    async def _resolve(self, target: str):
        page = await self._ensure_page()
        stripped = target.strip()
        if stripped.isdigit():
            return page.locator(f'[data-kall-ref="{stripped}"]').first
        return page.locator(stripped).first

    def _check_url(self, url: str) -> str:
        url = url.strip()
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise ValueError("Only http and https URLs are supported.")
        if not parsed.hostname:
            raise ValueError("That URL has no host.")

        allowed = [
            origin.strip().lower()
            for origin in os.getenv("BROWSER_ALLOWED_ORIGINS", "")
            .replace(";", ",")
            .split(",")
            if origin.strip()
        ]
        if allowed:
            host = parsed.hostname.lower()
            permitted = False
            for origin in allowed:
                if "://" in origin:
                    origin = urlparse(origin).hostname or origin
                origin = origin.lstrip(".").lower()
                if host == origin or host.endswith(f".{origin}"):
                    permitted = True
                    break
            if not permitted:
                raise ValueError(f"{host} is not on the allowed site list.")
        return url

    async def _settle(self, timeout_ms: int = 5_000) -> None:
        page = await self._ensure_page()
        with contextlib.suppress(PlaywrightTimeoutError):
            await page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)

    # ------------------------------------------------------------------ tools

    @function_tool(flags=ToolFlag.IGNORE_ON_ENTER)
    async def browser_open(self, ctx: RunContext, url: str) -> str:
        """Open a web page in the browser and return a short description of it.

        Call this when the user asks to go to, open, visit, or look something up
        on a website. Only http and https URLs are supported.

        Args:
            url: The full URL to open, for example "https://example.com".
        """
        try:
            url = self._check_url(url)
        except ValueError as exc:
            return str(exc)

        async with self._lock:
            try:
                page = await self._ensure_page()
                async with ctx.with_filler(
                    "One moment, I'm opening that page.", delay=3
                ):
                    await page.goto(
                        url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS
                    )
                snap = await self._snapshot()
                title = snap.get("title") or "(untitled)"
                return f'Opened "{title}".\n' + self._format_snapshot(
                    snap, element_limit=12, include_body=True
                )
            except PlaywrightTimeoutError:
                return "That page took too long to load. It may be slow or unavailable."
            except Exception as exc:
                logger.warning("browser_open failed: %s", exc)
                return (
                    "I couldn't open that page. Please check the address and try again."
                )

    @function_tool(flags=ToolFlag.IGNORE_ON_ENTER)
    async def browser_describe_page(self, ctx: RunContext) -> str:
        """Describe the page that is currently open.

        Returns the page title, URL, headings, a short text excerpt, and a
        numbered list of interactive elements. Call this before clicking or
        typing so you know which element number to use.
        """
        async with self._lock:
            try:
                snap = await self._snapshot()
                return self._format_snapshot(snap)
            except Exception as exc:
                logger.warning("browser_describe_page failed: %s", exc)
                return "I couldn't read the current page."

    @function_tool(flags=ToolFlag.IGNORE_ON_ENTER)
    async def browser_find(self, ctx: RunContext, text: str) -> str:
        """Find text or an element on the current page without reading it all.

        Use this to locate a link, button, field, or phrase. Returns matching
        element numbers when one matches, otherwise a short snippet of page text.

        Args:
            text: The text to look for, such as "Sign in" or "shipping address".
        """
        needle = text.strip()
        if not needle:
            return "Tell me what text to look for."

        async with self._lock:
            try:
                snap = await self._snapshot(max_elements=200)
            except Exception as exc:
                logger.warning("browser_find failed: %s", exc)
                return "I couldn't search the current page."

        folded = needle.casefold()
        matches = [
            el
            for el in snap.get("elements", [])
            if folded
            in " ".join(
                [
                    str(el.get("name", "")),
                    str(el.get("role", "")),
                    str(el.get("href", "")),
                ]
            ).casefold()
        ]
        if matches:
            lines = []
            for el in matches[:8]:
                label = el.get("role") or el.get("tag") or "element"
                lines.append(
                    f'[{el["ref"]}] {label} "{el.get("name") or "(no label)"}"'
                )
            return "Matches:\n" + "\n".join(lines)

        body = str(snap.get("bodyText", ""))
        index = body.casefold().find(folded)
        if index >= 0:
            start = max(0, index - 80)
            snippet = body[start : index + len(needle) + 120]
            return f'Found it in the page text: "...{snippet}..."'

        return f'No match for "{needle}" on this page.'

    @function_tool(flags=ToolFlag.IGNORE_ON_ENTER)
    async def browser_click(self, ctx: RunContext, target: str) -> str:
        """Click an element on the current page.

        Pass the bracketed element number from browser_describe_page or
        browser_find, for example "3". A CSS selector also works when you know it.

        Args:
            target: The element number from the page snapshot, or a CSS selector.
        """
        async with self._lock:
            try:
                locator = await self._resolve(target)
                await locator.click(timeout=ACTION_TIMEOUT_MS)
                await self._settle()
                snap = await self._snapshot(max_elements=8)
                return (
                    f'Clicked {target}. Now on "{snap.get("title") or "(untitled)"}" '
                    f"({snap.get('url', '')}).\n"
                    + self._format_snapshot(snap, element_limit=8, include_body=False)
                )
            except PlaywrightTimeoutError:
                return "I couldn't find that element to click. Let me describe the page again."
            except Exception as exc:
                logger.warning("browser_click failed: %s", exc)
                return "I couldn't click that. Let me describe the page again."

    @function_tool(flags=ToolFlag.IGNORE_ON_ENTER)
    async def browser_type(
        self,
        ctx: RunContext,
        target: str,
        text: str,
        submit: bool = False,
    ) -> str:
        """Type text into a field on the current page.

        Pass the bracketed element number from browser_describe_page. Set
        submit to true to press Enter after typing.

        Args:
            target: The element number from the page snapshot, or a CSS selector.
            text: The text to enter.
            submit: Whether to press Enter afterwards. Defaults to false.
        """
        async with self._lock:
            try:
                locator = await self._resolve(target)
                if submit:
                    ctx.disallow_interruptions()
                await locator.fill(text, timeout=ACTION_TIMEOUT_MS)
                if submit:
                    await locator.press("Enter", timeout=ACTION_TIMEOUT_MS)
                    await self._settle()
                    snap = await self._snapshot(max_elements=6)
                    return (
                        f"Entered the text and pressed Enter. Now on "
                        f'"{snap.get("title") or "(untitled)"}" ({snap.get("url", "")}).'
                    )
                return f"Entered the text into {target}."
            except PlaywrightTimeoutError:
                return "I couldn't find that field. Let me describe the page again."
            except Exception as exc:
                logger.warning("browser_type failed: %s", exc)
                return "I couldn't type into that field."

    @function_tool(flags=ToolFlag.IGNORE_ON_ENTER)
    async def browser_screenshot(
        self, ctx: RunContext, name: str = "", full_page: bool = False
    ) -> str:
        """Save a screenshot of the current page.

        Args:
            name: Optional file name without a directory. Defaults to a timestamp.
            full_page: Capture the whole scrollable page instead of the viewport.
        """
        async with self._lock:
            try:
                page = await self._ensure_page()
                safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip()).strip("-")
                if not safe_name:
                    safe_name = f"page-{int(time.time())}"
                if not safe_name.lower().endswith((".png", ".jpg", ".jpeg")):
                    safe_name += ".png"

                directory = OUTPUT_DIR
                try:
                    directory.mkdir(parents=True, exist_ok=True)
                    path = directory / safe_name
                except OSError:
                    path = Path(tempfile.gettempdir()) / safe_name

                await page.screenshot(path=str(path), full_page=full_page)
                return f"Saved a screenshot to {_friendly_screenshot_location(path)}."
            except Exception as exc:
                logger.warning("browser_screenshot failed: %s", exc)
                return "I couldn't take a screenshot right now."

    @function_tool(flags=ToolFlag.IGNORE_ON_ENTER)
    async def browser_close(self, ctx: RunContext) -> str:
        """Close the browser and all of its pages."""
        async with self._lock:
            await self._stop_browser()
        return "Browser closed."


def browser_handoff_instructions() -> str:
    """Shared text describing the native browser tools to an agent."""
    return (
        "You can control a real web browser. Use browser_open to visit a page, "
        "browser_describe_page to see its numbered elements, browser_find to locate "
        "something, browser_click and browser_type to interact, and browser_screenshot "
        "to save an image. Always describe what you found in plain speech, and confirm "
        "before submitting forms or doing anything irreversible."
    )


__all__ = ["BrowserToolset", "browser_handoff_instructions"]
