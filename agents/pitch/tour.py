"""Film the real product: start a project from its repo, open it in Chrome, click through it, record the screen.

`running` starts the project and gives the address it answers on. `record` opens that address in headless Chrome,
scrolls, clicks a few safe buttons and saves the screen as a video. `film_repo` does both. Chrome is driven directly
over its DevTools websocket, so nothing new has to be installed.
"""

import asyncio
import base64
import ipaddress
import json
import os
import re
import secrets
import shutil
import signal
import socket
import sys
import tempfile
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp

WIDTH, HEIGHT, FPS = 1280, 704, 30
LONGEST = 75.0  # seconds: no recording is longer than this
AFTER_LOAD, AFTER_CLICK, LAST_HOLD = 2.0, 5.0, 1.5
SCRIPTS = ("dev", "start", "preview")
# Some projects start the page separately from the server behind it.
PAGE_SCRIPTS = (
    "web",
    "client",
    "ui",
    "frontend",
    "dev:web",
    "dev:client",
    "dev:ui",
    "dev:frontend",
)
STATIC_FOLDERS = ("", "web", "docs", "public", "dist", "build", "site")
INSTALL_SECONDS, ADDRESS_SECONDS, ANSWER_SECONDS, LOAD_SECONDS = 240, 20, 90, 15
SECRET_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "SEED")
LOCAL = re.compile(r"https?://(localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0):(\d{2,5})")
COLOURS = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
CHROMES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)
CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome")

Log = Callable[[str], None]


class TourError(Exception):
    """The message is plain English for the end user."""


def _quiet(_: str) -> None:
    pass


# --- starting the project -------------------------------------------------------------------------------------------


def child_env(env: dict[str, str] | None = None) -> dict[str, str]:
    """The environment for someone else's code: ours, minus anything that looks like a secret, and no browser."""
    env = dict(os.environ) if env is None else env
    kept = {
        name: value
        for name, value in env.items()
        if not name.startswith("PITCH_") and not any(word in name.upper() for word in SECRET_WORDS)
    }
    return kept | {"BROWSER": "none", "CI": "1", "NO_COLOR": "1"}


def _address(text: str) -> str | None:
    found = LOCAL.search(text)
    if not found:
        return None
    host = "127.0.0.1" if found[1] == "0.0.0.0" else found[1]
    return f"http://{host}:{found[2]}"


def _script(clone: Path) -> str | None:
    try:
        scripts = json.loads((clone / "package.json").read_text()).get("scripts") or {}
    except (OSError, ValueError, AttributeError):
        return None
    return next((name for name in SCRIPTS if isinstance(scripts, dict) and scripts.get(name)), None)


def _page_script(clone: Path, started: str) -> str | None:
    try:
        scripts = json.loads((clone / "package.json").read_text()).get("scripts") or {}
    except (OSError, ValueError, AttributeError):
        return None
    return next((name for name in PAGE_SCRIPTS if name != started and scripts.get(name)), None)


async def _has_page(url: str) -> bool:
    """False when the address answers but has no page to show (a server with only an API)."""
    try:
        async with (
            aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session,
            session.get(url) as reply,
        ):
            return reply.status < 400
    except (aiohttp.ClientError, TimeoutError, OSError):
        return False


def _static_folder(clone: Path) -> Path | None:
    return next(
        (clone / sub for sub in STATIC_FOLDERS if (clone / sub / "index.html").is_file()), None
    )


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def _start(*command: str, cwd: Path) -> asyncio.subprocess.Process:
    return await asyncio.create_subprocess_exec(
        *command,
        cwd=cwd,
        env=child_env(),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        start_new_session=True,
        limit=2**22,
    )


async def _stop(proc: asyncio.subprocess.Process) -> None:
    """Stop the process and everything it started: ask first, then force after 3 seconds."""
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGTERM)
    with suppress(TimeoutError):
        await asyncio.wait_for(proc.wait(), 3)
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)
    await proc.wait()
    with suppress(Exception):
        proc._transport.close()  # lets go of its pipes now, not when the event loop is already gone
    await asyncio.sleep(0)


async def _answers(
    url: str, seconds: float, proc: asyncio.subprocess.Process | None = None
) -> bool:
    """True once `url` answers with anything below 500; False if it never does or the process behind it ends."""
    until = time.monotonic() + seconds
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=3)) as session:
        while time.monotonic() < until:
            if proc is not None and proc.returncode is not None:
                return False
            try:
                async with session.get(url, allow_redirects=False) as reply:
                    if reply.status < 500:
                        return True
            except (aiohttp.ClientError, TimeoutError, OSError):
                pass
            await asyncio.sleep(0.4)
    return False


async def _pump(proc: asyncio.subprocess.Process, tail: deque[str], found: asyncio.Future) -> None:
    """Keep reading what the project prints (so it never blocks) and catch the first local address in it."""
    while True:
        try:
            line = await proc.stdout.readline()
        except ValueError:  # one enormous line
            continue
        if not line:
            break
        text = COLOURS.sub("", line.decode(errors="replace")).strip()
        if text:
            tail.append(text)
        if not found.done() and (url := _address(text)):
            found.set_result(url)
    if not found.done():
        found.set_result(None)


async def _install(clone: Path, log: Log) -> None:
    log("Installing the project (npm install)…")
    proc = await _start("npm", "install", "--no-audit", "--no-fund", cwd=clone)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), INSTALL_SECONDS)
    except TimeoutError:
        raise TourError(
            "Installing the project (npm install) took more than 4 minutes, so I stopped."
        ) from None
    finally:
        await asyncio.shield(_stop(proc))
    if proc.returncode:
        lines = [
            line
            for line in COLOURS.sub("", out.decode(errors="replace")).splitlines()
            if line.strip()
        ]
        why = next(
            (line for line in lines if "ERR!" in line or "error" in line.lower()),
            lines[-1] if lines else "",
        )
        raise TourError(
            f"I couldn't install the project (npm install failed). {why.strip()[:200]}".strip()
        )


@asynccontextmanager
async def _npm(clone: Path, script: str, log: Log, taken: str | None = None) -> AsyncIterator[str]:
    """`taken` is an address something else already answers at, so it can't be this script's."""
    if not shutil.which("npm"):
        raise TourError("This project needs npm to start, and npm isn't installed here.")
    if not (clone / "node_modules").is_dir():
        await _install(clone, log)
    log(f"Starting it (npm run {script})…")
    proc = await _start("npm", "run", script, cwd=clone)
    tail: deque[str] = deque(maxlen=20)
    found: asyncio.Future = asyncio.get_running_loop().create_future()
    pump = asyncio.create_task(_pump(proc, tail, found))
    try:
        written = None
        with suppress(OSError):
            written = _address((clone / "README.md").read_text(errors="replace"))
        if written == taken:
            written = None
        url, until = None, time.monotonic() + ADDRESS_SECONDS
        while url is None and time.monotonic() < until and proc.returncode is None:
            if found.done():
                url = found.result()
                break
            # Some servers never print their address, so also try the one the README gives.
            if written and await _answers(written, 1, proc):
                url = written
            else:
                await asyncio.sleep(0.5)
        if url is None and found.done():
            url = found.result()
        last = f" The last thing it said: {tail[-1][:200]}" if tail else ""
        if url is None and (proc.returncode is not None or pump.done()):
            raise TourError(
                f"I started the project (npm run {script}) but it stopped before a page came up.{last}"
            )
        if url is None:
            raise TourError(
                f"I started the project (npm run {script}) but couldn't find the address it runs at."
            )
        if not await _answers(url, ANSWER_SECONDS, proc):
            last = f" The last thing it said: {tail[-1][:200]}" if tail else ""
            raise TourError(
                f"I started the project (npm run {script}) but {url} never answered.{last}"
            )
        log(f"It's running at {url}.")
        yield url
    finally:
        await asyncio.shield(_stop(proc))
        pump.cancel()


@asynccontextmanager
async def _static(folder: Path, log: Log) -> AsyncIterator[str]:
    url = f"http://127.0.0.1:{_free_port()}"
    port = url.rsplit(":", 1)[1]
    proc = await _start(
        sys.executable, "-m", "http.server", port, "--bind", "127.0.0.1", cwd=folder
    )
    pump = asyncio.create_task(
        _pump(proc, deque(maxlen=5), asyncio.get_running_loop().create_future())
    )
    try:
        if not await _answers(url, 15, proc):
            raise TourError(
                "I found the project's page (index.html) but couldn't serve it on this machine."
            )
        log(f"It's running at {url}.")
        yield url
    finally:
        await asyncio.shield(_stop(proc))
        pump.cancel()


@asynccontextmanager
async def running(
    clone: Path, run_code: bool = True, log: Log = _quiet
) -> AsyncIterator[str | None]:
    """Start the project in `clone` (an already cloned repo folder) and yield the URL where it answers, or None if
    this kind of project can't be opened in a browser. Always stops what it started."""
    clone = Path(clone)
    script = _script(clone) if run_code else None
    folder = _static_folder(clone)
    if script:
        async with _npm(clone, script, log) as url:
            page = None if await _has_page(url) else _page_script(clone, script)
            if page:
                # The first address is only the server. The page is started by another script.
                async with _npm(clone, page, log, taken=url) as front:
                    yield front
            else:
                yield url
    elif folder:
        async with _static(folder, log) as url:
            yield url
    else:
        yield None


# --- Chrome ---------------------------------------------------------------------------------------------------------


def chrome_path() -> str | None:
    for path in CHROMES:
        if Path(path).exists():
            return path
    return next((found for name in CHROME_NAMES if (found := shutil.which(name))), None)


class _Chrome:
    """One page in Chrome, spoken to over the DevTools websocket."""

    def __init__(self, ws: aiohttp.ClientWebSocketResponse):
        self.ws = ws
        self.count = 0
        self.waiting: dict[int, asyncio.Future] = {}
        self.on: dict[str, Callable[[dict], None]] = {}
        self.jobs: set[asyncio.Task] = set()

    async def send(self, method: str, **params) -> dict:
        self.count += 1
        number = self.count
        self.waiting[number] = asyncio.get_running_loop().create_future()
        try:
            await self.ws.send_json({"id": number, "method": method, "params": params})
            reply = await asyncio.wait_for(self.waiting[number], 10)
        finally:
            self.waiting.pop(number, None)
        return reply.get("result") or {}

    def post(self, method: str, **params) -> None:
        """Send without waiting for the answer (used from inside event handlers)."""
        self.count += 1
        job = asyncio.ensure_future(
            self.ws.send_json({"id": self.count, "method": method, "params": params})
        )
        self.jobs.add(job)
        job.add_done_callback(
            lambda done: (self.jobs.discard(done), done.cancelled() or done.exception())
        )

    async def js(self, code: str):
        reply = await self.send("Runtime.evaluate", expression=code, returnByValue=True)
        return (reply.get("result") or {}).get("value")

    async def listen(self) -> None:
        try:
            async for message in self.ws:
                if message.type != aiohttp.WSMsgType.TEXT:
                    continue
                data = json.loads(message.data)
                if waiting := self.waiting.get(data.get("id")):
                    if not waiting.done():
                        waiting.set_result(data)
                elif handler := self.on.get(data.get("method")):
                    handler(data.get("params") or {})
        finally:
            for waiting in self.waiting.values():
                if not waiting.done():
                    waiting.set_exception(ConnectionError("Chrome went away."))


async def _devtools_port(proc: asyncio.subprocess.Process, profile: Path) -> int:
    """Chrome says where its DevTools are on stderr, and also writes it to a file in the profile."""
    until = time.monotonic() + 20
    while time.monotonic() < until and proc.returncode is None:
        with suppress(TimeoutError, ValueError):
            line = (await asyncio.wait_for(proc.stderr.readline(), 0.5)).decode(errors="replace")
            if found := re.search(r"DevTools listening on ws://[^:]+:(\d+)/", line):
                return int(found[1])
        with suppress(OSError, ValueError, IndexError):
            return int((profile / "DevToolsActivePort").read_text().split()[0])
    raise TourError("Chrome didn't start.")


async def _drain(stream: asyncio.StreamReader) -> None:
    with suppress(Exception):
        while await stream.read(65536):
            pass


@asynccontextmanager
async def _chrome() -> AsyncIterator[_Chrome]:
    path = chrome_path()
    if not path:
        raise TourError("Chrome isn't installed here.")
    profile = Path(tempfile.mkdtemp(prefix="pitch-tour-chrome-"))
    proc = await asyncio.create_subprocess_exec(
        path,
        "--headless=new",
        "--remote-debugging-port=0",
        f"--user-data-dir={profile}",
        f"--window-size={WIDTH},{HEIGHT}",
        "--hide-scrollbars",
        "--mute-audio",
        "--no-first-run",
        "--disable-extensions",
        "--force-device-scale-factor=1",
        "about:blank",
        env=child_env(),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    jobs: list[asyncio.Task] = []
    try:
        port = await _devtools_port(proc, profile)
        jobs.append(asyncio.create_task(_drain(proc.stderr)))
        async with aiohttp.ClientSession() as session:
            page = None
            for _ in range(40):
                async with session.get(f"http://127.0.0.1:{port}/json/list") as reply:
                    pages = [
                        tab
                        for tab in await reply.json(content_type=None)
                        if tab.get("type") == "page"
                    ]
                if pages:
                    page = pages[0]["webSocketDebuggerUrl"]
                    break
                await asyncio.sleep(0.25)
            if not page:
                raise TourError("Chrome didn't open a page.")
            async with session.ws_connect(page, max_msg_size=0) as ws:
                chrome = _Chrome(ws)
                jobs.append(asyncio.create_task(chrome.listen()))
                yield chrome
    finally:
        for job in jobs:
            job.cancel()
        await asyncio.shield(_stop(proc))
        shutil.rmtree(profile, ignore_errors=True)


# --- the tour -------------------------------------------------------------------------------------------------------

PREFER = r"\b(run|start|demo|try|play|scan|sweep|audit|test|check|generate|next|show|compare|replay|go)\b"
NEVER = (
    r"delete|remove|reset|sign|log ?in|log ?out|pay|buy|purge|clear|upload|download|share|settings"
)

TEXT_JS = "(document.body ? document.body.innerText : '')"

# Gets pop-ups out of the way before filming: cookie banners, sign-up boxes, donation boxes. It
# clicks their own close or answer button when there is one, and hides them when there isn't.
# Returns how many it dealt with.
CLEAR_JS = r"""
(() => {
  const words = /cookie|consent|gdpr|banner|popup|pop-up|modal|overlay|newsletter|subscribe|donat|dialog|interstitial/i;
  const way_out = /^(×|✕|x|close|dismiss|no,? thanks?|not now|maybe later|later|skip|reject( all)?|decline( all)?|accept( all)?|allow( all)?|agree|i agree|got it|ok(ay)?|i understand|continue)$/i;
  const view = innerWidth * innerHeight;
  let cleared = 0;
  for (const el of document.querySelectorAll('body *')) {
    const style = getComputedStyle(el);
    const floats = style.position === 'fixed' || style.position === 'sticky';
    const dialog = el.matches('dialog[open], [role=dialog], [role=alertdialog], [aria-modal=true]');
    if (!floats && !dialog) continue;
    const box = el.getBoundingClientRect();
    if (box.width < 40 || box.height < 30 || style.display === 'none' || style.visibility === 'hidden') continue;
    const share = (Math.min(box.right, innerWidth) - Math.max(box.left, 0)) * (Math.min(box.bottom, innerHeight) - Math.max(box.top, 0)) / view;
    const named = words.test(`${el.id} ${el.className && el.className.baseVal === undefined ? el.className : ''} ${el.getAttribute('aria-label') || ''}`);
    const menu = box.top <= 2 && box.height < 140 && !named;   // a site's own top bar stays
    if (menu || !(dialog || share >= 0.25 || (named && share >= 0.02))) continue;
    const exits = [...el.querySelectorAll('button, [role=button], a, input[type=button], input[type=submit]')].filter((b) => {
      const label = (b.innerText || b.value || b.getAttribute('aria-label') || b.title || '').replace(/\s+/g, ' ').trim();
      return way_out.test(label) || /close|dismiss/i.test(b.getAttribute('aria-label') || '');
    });
    if (exits.length) exits[0].click(); else el.style.setProperty('display', 'none', 'important');
    cleared += 1;
  }
  for (const root of [document.documentElement, document.body]) {
    if (root && getComputedStyle(root).overflow === 'hidden' && cleared) root.style.setProperty('overflow', 'auto', 'important');
  }
  return cleared;
})()
"""

# Picks the next thing worth clicking, remembers it in window.__tourNext and says where it is on the page.
PICK_JS = """
(() => {
  const seen = (window.__tourSeen = window.__tourSeen || new WeakSet());
  const done = new Set(%(done)s), prefer = /%(prefer)s/i, never = /%(never)s/i;
  const found = [];
  for (const el of document.querySelectorAll('button, [role=button], input[type=submit], a')) {
    if (seen.has(el)) continue;
    const link = el.tagName === 'A';
    if (link) {
      const href = (el.getAttribute('href') || '').trim();
      if ((href && !href.startsWith('#')) || el.target === '_blank') continue;
    }
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') continue;
    const box = el.getBoundingClientRect(), style = getComputedStyle(el);
    if (box.width < 4 || box.height < 4) continue;
    if (style.visibility === 'hidden' || style.display === 'none' || style.pointerEvents === 'none') continue;
    if (Number(style.opacity) < 0.1) continue;
    const tidy = (text) => (text || '').replace(/\\s+/g, ' ').trim();
    const label = tidy(el.innerText || el.value || el.getAttribute('aria-label') || el.title).slice(0, 60);
    const all = [label, el.getAttribute('aria-label'), el.title, el.id, el.name].map(tidy).join(' ');
    if (!label || never.test(all) || done.has(label)) continue;
    found.push({el, label, rank: prefer.test(label) ? 2 : link ? 0 : 1});
  }
  const best = found.sort((a, b) => b.rank - a.rank)[0];
  if (!best) return null;
  seen.add(best.el);
  window.__tourNext = best.el;
  const box = best.el.getBoundingClientRect();
  return {label: best.label, top: box.top, bottom: box.bottom, page: box.top + window.scrollY, tall: box.height};
})()
"""

# Where to put the mouse, or null if something else is on top of the button.
POINT_JS = """
(() => {
  const el = window.__tourNext;
  if (!el || !el.isConnected) return null;
  el.scrollIntoView({block: 'nearest', inline: 'nearest', behavior: 'instant'});
  const box = el.getBoundingClientRect();
  const x = box.left + box.width / 2, y = box.top + box.height / 2;
  const top = document.elementFromPoint(x, y);
  if (!top || !(el === top || el.contains(top) || top.contains(el))) return null;
  return {x, y};
})()
"""

# Starts noting everything the page adds or rewrites, so we can tell what a click changed.
WATCH_JS = """
(() => {
  if (window.__tourWatch) window.__tourWatch.disconnect();
  const changed = (window.__tourChanged = new Set());
  window.__tourWatch = new MutationObserver((list) => {
    for (const one of list) {
      if (one.type === 'characterData' && one.target.parentElement) changed.add(one.target.parentElement);
      for (const added of one.addedNodes) changed.add(added.nodeType === 1 ? added : added.parentElement);
    }
  });
  window.__tourWatch.observe(document.body, {childList: true, subtree: true, characterData: true});
})()
"""

# How far to scroll to show what changed below the bottom of the window (0 if it is all in view).
BELOW_JS = """
(() => {
  let first = null;
  for (const el of window.__tourChanged || []) {
    if (!el || !el.isConnected) continue;
    const box = el.getBoundingClientRect();
    if (box.width < 4 || box.height < 4 || box.bottom <= window.innerHeight - 8) continue;
    const top = Math.max(box.top, 0);
    if (first === null || top < first) first = top;
  }
  if (first === null) return 0;
  const room = document.documentElement.scrollHeight - window.innerHeight - window.scrollY;
  return Math.max(0, Math.min(first - 120, room));
})()
"""


def _tidy(text: str | None) -> str:
    return " ".join((text or "").split())


def _lines(text: str | None) -> list[str]:
    return [tidy for line in (text or "").splitlines() if (tidy := _tidy(line))]


class _Recording:
    """The pictures Chrome sends while we tour, each with the moment it arrived."""

    def __init__(self, chrome: _Chrome, folder: Path):
        self.chrome = chrome
        self.folder = folder
        self.frames: list[tuple[float, Path]] = []
        self.held: tuple[float, str] | None = (
            None  # the newest picture we skipped because it came too soon
        )
        self.first = asyncio.Event()

    def frame(self, event: dict) -> None:
        self.chrome.post("Page.screencastFrameAck", sessionId=event.get("sessionId"))
        now = time.monotonic()
        if self.frames and now - self.frames[-1][0] < 1 / FPS:
            self.held = (now, event["data"])
            return
        if self.held and now - self.held[0] >= 1 / FPS:
            self.save(*self.held)
        self.held = None
        self.save(now, event["data"])

    def save(self, at: float, data: str) -> None:
        path = self.folder / f"{len(self.frames):06d}.jpg"
        path.write_bytes(base64.b64decode(data))
        self.frames.append((at, path))
        self.first.set()

    def now(self) -> float:
        """Seconds into the video."""
        return round(time.monotonic() - self.frames[0][0], 2) if self.frames else 0.0

    def finish(self) -> float:
        """Keep the last skipped picture, and say how long the video is."""
        end = time.monotonic()
        if self.held:
            self.save(*self.held)
            self.held = None
        return min(end - self.frames[0][0], LONGEST)


async def _scroll(chrome: _Chrome, to: float, seconds: float) -> None:
    """Scroll the window to `to` in small steps, easing in and out, about 30 steps a second."""
    start = float(await chrome.js("window.scrollY") or 0)
    if abs(to - start) < 2:
        return
    steps = max(1, round(seconds * FPS))
    began = time.monotonic()
    for step in range(1, steps + 1):
        part = step / steps
        eased = part * part * (3 - 2 * part)
        await chrome.js(
            f"window.scrollTo({{top: {start + (to - start) * eased:.1f}, behavior: 'instant'}})"
        )
        await asyncio.sleep(max(0.0, began + step / FPS - time.monotonic()))


async def _move(chrome: _Chrome, start: tuple[float, float], to: tuple[float, float]) -> None:
    for step in range(1, 13):
        part = step / 12
        x, y = start[0] + (to[0] - start[0]) * part, start[1] + (to[1] - start[1]) * part
        await chrome.send("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
        await asyncio.sleep(1 / FPS)


async def _click_next(chrome: _Chrome, clicked: list[str], mouse: list[float]) -> str | None:
    """Scroll to the next safe button, move the mouse onto it and click. Returns its text, or None if none is left."""
    for _ in range(12):
        picked = await chrome.js(
            PICK_JS
            % {"done": json.dumps(clicked), "prefer": PREFER.replace("\\", "\\\\"), "never": NEVER}
        )
        if not picked:
            return None
        if picked["top"] < 60 or picked["bottom"] > HEIGHT - 60:
            deepest = (
                await chrome.js("document.documentElement.scrollHeight - window.innerHeight") or 0
            )
            target = min(max(picked["page"] + picked["tall"] / 2 - HEIGHT / 2, 0), max(deepest, 0))
            await _scroll(chrome, target, 0.6)
        point = await chrome.js(POINT_JS)
        if not point:
            continue  # covered by something else, or gone: try the next one
        await asyncio.sleep(0.2)
        await _move(chrome, (mouse[0], mouse[1]), (point["x"], point["y"]))
        mouse[:] = [point["x"], point["y"]]
        await asyncio.sleep(0.3)
        await chrome.js(WATCH_JS)
        press = {"x": point["x"], "y": point["y"], "button": "left", "clickCount": 1}
        await chrome.send("Input.dispatchMouseEvent", type="mousePressed", buttons=1, **press)
        await asyncio.sleep(0.06)
        await chrome.send("Input.dispatchMouseEvent", type="mouseReleased", buttons=0, **press)
        return picked["label"]
    return None


async def _tour(
    chrome: _Chrome, film: _Recording, url: str, most_clicks: int, steps: list[dict]
) -> None:
    await asyncio.sleep(AFTER_LOAD)
    tall = float(await chrome.js("document.documentElement.scrollHeight - window.innerHeight") or 0)
    if tall > 8:
        at = film.now()
        await _scroll(chrome, tall, 4.0)
        await asyncio.sleep(0.4)
        seen = _tidy(await chrome.js(TEXT_JS))
        await _scroll(chrome, 0, 1.5)
        steps.append({"at": at, "did": "Scrolled through the page", "text": seen[:300]})
        await asyncio.sleep(0.4)

    home = urlsplit(url).netloc
    clicked: list[str] = []
    mouse = [WIDTH / 2, HEIGHT / 2]
    for _ in range(max(0, most_clicks)):
        if film.now() > LONGEST - LAST_HOLD - AFTER_CLICK - 3:
            break
        before = set(_lines(await chrome.js(TEXT_JS)))
        at = film.now()
        label = await _click_next(chrome, clicked, mouse)
        if label is None:
            break
        clicked.append(label)
        pressed = time.monotonic()
        await asyncio.sleep(2.0)
        here = urlsplit(str(await chrome.js("location.href") or url))
        if here.scheme in ("http", "https") and here.netloc != home:
            # The button took us to another site: come back and stop clicking.
            await chrome.send("Page.navigate", url=url)
            await asyncio.sleep(2.0)
            steps.append({"at": at, "did": f'Clicked "{label}"', "text": ""})
            break
        down = float(await chrome.js(BELOW_JS) or 0)
        if down > 8:
            await _scroll(chrome, float(await chrome.js("window.scrollY") or 0) + down, 1.2)
        await asyncio.sleep(max(0.0, pressed + AFTER_CLICK - time.monotonic()))
        new = " ".join(line for line in _lines(await chrome.js(TEXT_JS)) if line not in before)
        steps.append({"at": at, "did": f'Clicked "{label}"', "text": new[:300]})
    await asyncio.sleep(LAST_HOLD)


async def _open(chrome: _Chrome, url: str) -> None:
    loaded = asyncio.Event()
    chrome.on["Page.loadEventFired"] = lambda _: loaded.set()
    chrome.on["Page.javascriptDialogOpening"] = lambda _: chrome.post(
        "Page.handleJavaScriptDialog", accept=False
    )
    answers: list[int] = []
    chrome.on["Network.responseReceived"] = lambda event: (
        answers.append(int(event.get("response", {}).get("status") or 0))
        if event.get("type") == "Document"
        else None
    )
    await chrome.send("Page.enable")
    await chrome.send("Runtime.enable")
    await chrome.send("Network.enable")
    await chrome.send(
        "Emulation.setDeviceMetricsOverride",
        width=WIDTH,
        height=HEIGHT,
        deviceScaleFactor=1,
        mobile=False,
    )
    # Film the light version of a site that has both: it reads better in a video.
    await chrome.send(
        "Emulation.setEmulatedMedia",
        features=[{"name": "prefers-color-scheme", "value": "light"}],
    )
    await chrome.send("Browser.setDownloadBehavior", behavior="deny")
    await chrome.send("Page.setDownloadBehavior", behavior="deny")
    loaded.clear()
    reply = await chrome.send("Page.navigate", url=url)
    if reply.get("errorText"):
        raise ConnectionError(reply["errorText"])
    try:
        await asyncio.wait_for(loaded.wait(), LOAD_SECONDS)
    except TimeoutError:
        # Some pages keep one slow request open forever; carry on if the page itself is there.
        if await chrome.js("document.readyState") not in ("interactive", "complete"):
            raise
    if not str(await chrome.js("location.href") or "").startswith("http"):
        raise ConnectionError("Chrome showed an error page.")
    await chrome.send("Network.disable")
    if answers and answers[0] >= 400:
        raise TourError(
            f"{url} answers with an error page ({answers[0]}), so there is no page to film."
        )


async def _run(*command: str) -> tuple[int, bytes, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    return proc.returncode or 0, out, err


async def _assemble(frames: list[tuple[float, Path]], seconds: float, video: Path) -> float:
    """Turn the pictures into a 30 fps video, holding each one until the next arrived and the last to the end."""
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise TourError(
            "I recorded the screen but ffmpeg isn't installed here, so I couldn't make the video."
        )
    lines = ["ffconcat version 1.0"]
    for n, (at, path) in enumerate(frames):
        until = frames[n + 1][0] if n + 1 < len(frames) else frames[0][0] + seconds
        lines += [f"file '{path.name}'", f"duration {max(until - at, 0.001):.4f}"]
    lines.append(
        f"file '{frames[-1][1].name}'"
    )  # the last `duration` only counts if a file follows it
    listing = frames[0][1].parent / "frames.txt"
    listing.write_text("\n".join(lines) + "\n")
    part = video.with_suffix(".part")
    grow = f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease:in_range=pc:out_range=tv"
    fit = f"{grow},pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2"
    code, _, err = await _run(
        *("ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing)),
        *("-vf", f"fps={FPS},{fit},format=yuv420p", "-t", f"{seconds:.3f}"),
        *(
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-color_range",
            "tv",
            "-an",
        ),
        *("-movflags", "+faststart", "-f", "mp4", str(part)),
    )
    if code or not part.exists():
        part.unlink(missing_ok=True)
        raise TourError(
            f"I recorded the screen but couldn't turn it into a video. {err.decode()[-200:]}".strip()
        )
    os.replace(part, video)
    code, out, _ = await _run(
        *(
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(video),
        )
    )
    try:
        return round(float(out.decode().strip()), 2)
    except ValueError:
        return round(seconds, 2)


async def is_public(url: str) -> bool:
    """True for an http(s) address whose host is on the open internet, not on this machine or network."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        found = await asyncio.get_running_loop().getaddrinfo(parts.hostname, None)
        return bool(found) and all(ipaddress.ip_address(one[4][0]).is_global for one in found)
    except (OSError, ValueError):
        return False


class _PublicOnly:
    """Checks every request Chrome makes for a stranger's page.

    A stranger's page must not reach this machine or its network, and must not leave the site it
    started on: the tour clicks buttons, and a button on one of our own pages could start work.
    """

    def __init__(self, chrome: "_Chrome", url: str):
        self.chrome = chrome
        self.home = urlsplit(url).hostname
        self.jobs: set[asyncio.Task] = set()

    def paused(self, event: dict) -> None:
        job = asyncio.ensure_future(self.decide(event))
        self.jobs.add(job)
        job.add_done_callback(self.jobs.discard)

    async def decide(self, event: dict) -> None:
        url = event.get("request", {}).get("url", "")
        inline = url.startswith(("data:", "blob:"))
        page = event.get("resourceType") == "Document"
        host = urlsplit(url).hostname or ""
        site = ".".join((self.home or "").split(".")[-2:])  # en.example.org is still example.org
        same_site = host == self.home or host == site or host.endswith("." + site)
        allowed = inline or (await is_public(url) and (not page or same_site))
        if allowed:
            self.chrome.post("Fetch.continueRequest", requestId=event["requestId"])
        else:
            # "Aborted" leaves the page where it is. Any other reason shows Chrome's error page,
            # which would then be in the video.
            why = "Aborted" if page else "BlockedByClient"
            self.chrome.post("Fetch.failRequest", requestId=event["requestId"], errorReason=why)


async def record(
    url: str,
    folder: Path,
    most_clicks: int = 4,
    log: Log = _quiet,
    public_only: bool = False,
    hold: float = 0.0,
    script: str = "",
) -> dict:
    """Open `url` in headless Chrome at 1280x704, record the screen while touring the page, and return
    {"video": "own-<12 hex>.mp4" (saved in `folder`), "seconds", "title", "text", "steps": [{"at", "did", "text"}]}.

    `public_only` is for a page a stranger asked for: nothing on this machine or network is opened.
    `hold` keeps filming that many seconds after the tour, for a page that plays by itself.
    `script` is run in the page once filming has started, for our own pages only.
    """
    folder = Path(folder)
    cannot = TourError(f"I couldn't open {url} in Chrome.")
    if public_only and not await is_public(url):
        raise TourError("I can only film a page that is public on the internet.")
    if not chrome_path():
        raise cannot
    pictures = Path(tempfile.mkdtemp(prefix="pitch-tour-frames-"))
    try:
        try:
            chrome_started = _chrome()
            chrome = await chrome_started.__aenter__()
        except (TourError, aiohttp.ClientError, OSError, TimeoutError) as error:
            raise cannot from error
        try:
            film = _Recording(chrome, pictures)
            chrome.on["Page.screencastFrame"] = film.frame
            try:
                if public_only:
                    guard = _PublicOnly(chrome, url)
                    chrome.on["Fetch.requestPaused"] = guard.paused
                    await chrome.send("Fetch.enable", patterns=[{"urlPattern": "*"}])
                await _open(chrome, url)
                # Pop-ups often arrive a moment after the page, so look twice before filming.
                for wait in (1.2, 1.0):
                    await asyncio.sleep(wait)
                    await chrome.send("Input.dispatchKeyEvent", type="keyDown", key="Escape")
                    await chrome.send("Input.dispatchKeyEvent", type="keyUp", key="Escape")
                    await chrome.js(CLEAR_JS)
                log("Recording the screen…")
                await chrome.send(
                    "Page.startScreencast",
                    format="jpeg",
                    quality=80,
                    everyNthFrame=1,
                    maxWidth=WIDTH,
                    maxHeight=HEIGHT,
                )
                await asyncio.wait_for(film.first.wait(), 5)
                if script:
                    await chrome.js(script)
            except (TimeoutError, ConnectionError, aiohttp.ClientError, OSError) as error:
                raise cannot from error
            steps: list[dict] = [{"at": 0.0, "did": "Opened the page", "text": ""}]
            title, text = "", ""
            with suppress(TimeoutError, ConnectionError, aiohttp.ClientError, OSError):
                async with asyncio.timeout(LONGEST - 0.5):
                    await asyncio.sleep(0.3)
                    title = _tidy(await chrome.js("document.title"))
                    tour = asyncio.ensure_future(_tour(chrome, film, url, most_clicks, steps))
                    try:
                        await asyncio.sleep(AFTER_LOAD - 0.4)
                        text = _tidy(await chrome.js(TEXT_JS))
                        steps[0]["text"] = text[:300]
                        await tour
                        await asyncio.sleep(max(0.0, hold))
                    finally:
                        tour.cancel()
                        with suppress(BaseException):
                            await tour
                    await chrome.send("Page.stopScreencast")
            seconds = film.finish()
        finally:
            await chrome_started.__aexit__(None, None, None)
        folder.mkdir(parents=True, exist_ok=True)
        name = f"own-{secrets.token_hex(6)}.mp4"
        length = await _assemble(film.frames, seconds, folder / name)
        return {
            "video": name,
            "seconds": length,
            "title": title,
            "text": text[:1500],
            "steps": steps,
            # When the picture changed, so nobody shows the same still screen twice in a row.
            "changes": sorted({round(at - film.frames[0][0], 1) for at, _ in film.frames})[:600],
        }
    finally:
        shutil.rmtree(pictures, ignore_errors=True)


async def film_repo(
    clone: Path, folder: Path, run_code: bool = True, log: Log = _quiet
) -> dict | None:
    """running() + record(). None if the project can't be opened in a browser. Raises TourError with a plain message
    if it should have worked but didn't (npm install failed, the server never answered, Chrome missing)."""
    async with running(clone, run_code, log) as url:
        if url is None:
            return None
        return await record(url, folder, log=log)
