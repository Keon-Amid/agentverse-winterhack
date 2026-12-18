"""What strangers may do on the public link.

The studio is on the open internet so that ASI:One customers can use the page instead of the chat.
Filming spends Keon's Runware credits, so everyone who comes in through the public link shares one
budget. Using the page on the machine that runs it is not counted.
"""

import json
import re
import secrets
from pathlib import Path

from aiohttp import web

from agents.pitch.media import MediaError

DEFAULT_ROOT = Path("out/pitch")
# All visitors together. About $16 at $0.04 a second, the budget Keon approved for strangers.
FILM_SECONDS = 400
WRITES = 300  # scripts written or changed; each one draws pictures and asks ASI:One
MAX_START = 4000
# The tunnel adds these to every request that comes from outside.
OUTSIDE = ("Cf-Connecting-Ip", "Cf-Ray", "X-Forwarded-For")


def is_visitor(request: web.Request) -> bool:
    return any(name in request.headers for name in OUTSIDE)


def _used(root: Path) -> dict:
    try:
        return json.loads((root / "public.json").read_text())
    except (OSError, ValueError):
        return {}


def _book(root: Path, what: str, amount: int, most: int, full: str) -> None:
    used = _used(root)
    if used.get(what, 0) + amount > most:
        raise MediaError(full)
    used[what] = used.get(what, 0) + amount
    root.mkdir(parents=True, exist_ok=True)
    (root / "public.json").write_text(json.dumps(used))


def book_film(root: Path, seconds: int) -> None:
    """Refuse before any money is spent. Booked seconds stay booked if the filming then fails."""
    left = max(0, FILM_SECONDS - _used(root).get("film_seconds", 0))
    full = (
        f"Filming is nearly sold out today: {left} seconds are left and this needs {seconds}. "
        "Your scenes and captions still work, and you can use your own recordings for free."
    )
    _book(root, "film_seconds", seconds, FILM_SECONDS, full)


def book_write(root: Path) -> None:
    _book(root, "writes", 1, WRITES, "Pitch Crew has written all it can today. Try again tomorrow.")


def save_start(text: str, root: Path = DEFAULT_ROOT) -> str:
    """Keep what a customer said in chat, so the page can open with it filled in. Returns its id."""
    folder = root / "starts"
    folder.mkdir(parents=True, exist_ok=True)
    name = secrets.token_hex(6)
    (folder / f"{name}.txt").write_text(text[:MAX_START])
    return name


def read_start(root: Path, name: str) -> str | None:
    file = root / "starts" / f"{name}.txt"
    if not re.fullmatch(r"[0-9a-f]{12}", name) or not file.is_file():
        return None
    return file.read_text()
