"""Reads a public GitHub repo for the scene writer.

The README says what the project is for. Director's inspection (agents/director) adds what it finds
in the code. Its guesses about the problem, the solution and the user flow are left out, because
the video may only say things the project says about itself.
"""

import asyncio
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from agents.director.inspect_repo import ProjectBrief, inspect_codebase, redact_secrets
from agents.scout.github import readme

LINK = re.compile(r"(?:https?://)?(?:www\.)?github\.com/([\w-]+)/([\w.-]+)", re.IGNORECASE)
INSPECT_SECONDS = 60
UNREAD = "(Pitch Crew could not read github.com/{name}. It is private or has no README.)"
FOUND = {
    "components": "Parts",
    "features": "What the code says it does",
    "claims": "Claims",
    "tech_stack": "Built with",
    "sponsors": "Uses",
}


def found_in_code(brief: ProjectBrief) -> str:
    lines = []
    for field, label in FOUND.items():
        items = [" ".join(str(item).split()) for item in getattr(brief, field) if item]
        if items:
            lines.append(f"{label}: " + "; ".join(items))
    return "\n".join(lines)


async def inspect(url: str) -> str:
    try:
        async with asyncio.timeout(INSPECT_SECONDS):
            return found_in_code(await asyncio.to_thread(inspect_codebase, url))
    except (ValueError, OSError, TimeoutError, subprocess.SubprocessError):
        return ""  # the README alone is enough to write from


async def read(url: str) -> str | None:
    """What the repo says about itself, or None if it has no README we can read."""
    about = await readme(url)
    if not about:
        return None  # nothing public to read, so don't fetch the code either
    code = await inspect(url)
    return f"{about}\n\nFound in the code:\n{code}" if code else about


SITE = re.compile(r"https?://[^\s<>\"')]+", re.IGNORECASE)


def clone(url: str, folder: str) -> None:
    """Fetch a repo with this computer's own GitHub sign-in. Blocking."""
    subprocess.run(
        ["git", "clone", "--depth", "1", "--quiet", url, folder],
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=45,
        check=True,
    )


def site_in(text: str) -> str | None:
    """The first web address in the message that isn't a GitHub repo."""
    for found in SITE.finditer(text):
        url = found[0].rstrip(".,;")
        if not LINK.search(url):
            return url
    return None


async def film_product(
    text: str, folder: Path, log, clicks: int = 4, public_only: bool = False
) -> dict | None:
    """Record the real product named in the message: a GitHub repo to start, or a page to open.

    Starting a repo runs its code on this computer, so only the page on this computer may call
    this for a repo. `public_only` is for strangers: their repos are never started, and only a
    page on the open internet is opened. None if the message names nothing we can open.
    """
    from agents.pitch import tour  # Chrome and npm are only needed when this is used

    if public_only:
        site = site_in(text)
        return await tour.record(site, folder, clicks, log, public_only=True) if site else None
    if link := LINK.search(text):
        name = f"{link[1]}/{link[2].removesuffix('.git').rstrip('.')}"
        with TemporaryDirectory() as checkout:
            log(f"Getting github.com/{name}…")
            try:
                await asyncio.to_thread(clone, f"https://github.com/{name}", checkout)
            except (OSError, subprocess.SubprocessError) as error:
                raise tour.TourError(f"I couldn't get github.com/{name}.") from error
            async with tour.running(Path(checkout), log=log) as url:
                return await tour.record(url, folder, clicks, log) if url else None
    if site := site_in(text):
        return await tour.record(site, folder, clicks, log)
    return None


def _signed_in(url: str) -> str:
    """Read a repo with this computer's own GitHub sign-in. Blocking."""
    with TemporaryDirectory() as folder:
        clone(url, folder)
        about = next(
            (f for f in sorted(Path(folder).glob("*")) if f.stem.lower() == "readme"), None
        )
        if not about or not about.is_file():
            return ""
        text = redact_secrets(about.read_text(errors="replace")[:6000]).strip()
        code = found_in_code(inspect_codebase(folder))
        return f"{text}\n\nFound in the code:\n{code}" if code and text else text


async def with_repo(text: str, signed_in: bool = False) -> str:
    """The message, plus what its GitHub link says. If the link can't be read, it says that.

    `signed_in` also tries this computer's own GitHub sign-in, so the owner can use a private
    repo. Only the page on this computer does that. The chat agent, which anyone can message,
    never does, or a stranger could ask it about a private repo.
    """
    link = LINK.search(text)
    if not link:
        return text
    name = f"{link[1]}/{link[2].removesuffix('.git').rstrip('.')}"
    url = f"https://github.com/{name}"
    about = await read(url)
    if not about and signed_in:
        try:
            about = await asyncio.to_thread(_signed_in, url)
        except (ValueError, OSError, subprocess.SubprocessError):
            about = ""
    if about:
        return f"{text}\n\nWhat github.com/{name} says about itself:\n{about}"
    return f"{text}\n\n{UNREAD.format(name=name)}"
