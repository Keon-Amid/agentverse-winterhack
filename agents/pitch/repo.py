"""Reads a public GitHub repo for the scene writer.

The README says what the project is for. Director's inspection (agents/director) adds what it finds
in the code. Its guesses about the problem, the solution and the user flow are left out, because
the video may only say things the project says about itself.
"""

import asyncio
import re
import subprocess

from agents.director.inspect_repo import ProjectBrief, inspect_codebase
from agents.scout.github import readme

LINK = re.compile(r"(?:https?://)?(?:www\.)?github\.com/([\w-]+)/([\w.-]+)", re.IGNORECASE)
INSPECT_SECONDS = 60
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
    about, code = await asyncio.gather(readme(url), inspect(url))
    if not about:
        return None
    return f"{about}\n\nFound in the code:\n{code}" if code else about


async def with_repo(text: str) -> str:
    """The message, plus what its GitHub link says, if it has one we can read."""
    link = LINK.search(text)
    if not link:
        return text
    name = f"{link[1]}/{link[2].removesuffix('.git').rstrip('.')}"
    about = await read(f"https://github.com/{name}")
    return f"{text}\n\nWhat github.com/{name} says about itself:\n{about}" if about else text
