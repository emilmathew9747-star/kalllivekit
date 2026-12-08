"""Tests for the native browser toolset.

These run against a real headless Chromium and a local static site, so they
exercise the same code path the voice agent uses. Run with ``uv run pytest``.
"""

from __future__ import annotations

import functools
import threading
from collections.abc import AsyncIterator, Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import browser_toolset
from browser_toolset import BrowserToolset

INDEX_HTML = """\
<!doctype html>
<html>
  <head><title>Kall Test Page</title></head>
  <body>
    <h1>Welcome to the test page</h1>
    <p>Some body text about shipping and returns.</p>
    <label for="name">Name</label>
    <input id="name" placeholder="Your name" />
    <button
      id="greet"
      onclick="document.getElementById('out').innerText =
        'Hello ' + document.getElementById('name').value"
    >Greet</button>
    <p id="out"></p>
    <a href="/second.html">Second page</a>
  </body>
</html>
"""

SECOND_HTML = """\
<!doctype html>
<html>
  <head><title>Second Page</title></head>
  <body><h1>The second page</h1><a href="/">Back home</a></body>
</html>
"""


class _NullAsyncContext:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *exc_info) -> bool:
        return False


class FakeRunContext:
    """Minimal stand-in for livekit.agents.RunContext."""

    def __init__(self) -> None:
        self.updates: list[str] = []
        self.interruptions_disallowed = False

    async def update(self, message: object, **_kwargs: object) -> None:
        self.updates.append(str(message))

    def with_filler(self, *_args: object, **_kwargs: object) -> _NullAsyncContext:
        return _NullAsyncContext()

    def disallow_interruptions(self) -> None:
        self.interruptions_disallowed = True


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args: object) -> None:
        pass


@pytest.fixture
def site_url(tmp_path: Path) -> Iterator[str]:
    (tmp_path / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    (tmp_path / "second.html").write_text(SECOND_HTML, encoding="utf-8")

    handler = functools.partial(_QuietHandler, directory=str(tmp_path))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
async def toolset() -> AsyncIterator[BrowserToolset]:
    tools = BrowserToolset()
    await tools.setup()
    try:
        yield tools
    finally:
        await tools.aclose()


async def test_open_describe_and_find(toolset: BrowserToolset, site_url: str) -> None:
    ctx = FakeRunContext()

    opened = await toolset.browser_open(ctx, f"{site_url}/")
    assert "Kall Test Page" in opened
    assert "Welcome to the test page" in opened
    assert "Greet" in opened

    described = await toolset.browser_describe_page(ctx)
    assert "Welcome to the test page" in described
    assert "shipping" in described.lower()

    found = await toolset.browser_find(ctx, "Greet")
    assert "Matches" in found
    assert "Greet" in found


async def test_type_click_and_follow_link(
    toolset: BrowserToolset, site_url: str
) -> None:
    ctx = FakeRunContext()
    await toolset.browser_open(ctx, f"{site_url}/")

    await toolset.browser_type(ctx, "#name", "Ada")
    clicked = await toolset.browser_click(ctx, "#greet")
    assert "Kall Test Page" in clicked

    described = await toolset.browser_describe_page(ctx)
    assert "Hello Ada" in described

    navigated = await toolset.browser_click(ctx, "a[href='/second.html']")
    assert "Second Page" in navigated

    described = await toolset.browser_describe_page(ctx)
    assert "The second page" in described


async def test_rejects_non_http_urls(toolset: BrowserToolset) -> None:
    ctx = FakeRunContext()
    result = await toolset.browser_open(ctx, "file:///etc/passwd")
    assert "http and https" in result


async def test_screenshot_and_close(
    toolset: BrowserToolset, site_url: str, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(browser_toolset, "OUTPUT_DIR", tmp_path / "shots")
    await toolset.browser_open(FakeRunContext(), f"{site_url}/")

    result = await toolset.browser_screenshot(FakeRunContext(), name="home")
    saved = tmp_path / "shots" / "home.png"
    assert saved.exists()
    assert str(saved) in result

    assert await toolset.browser_close(FakeRunContext()) == "Browser closed."
