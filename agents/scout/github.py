"""Read public project descriptions without following user-supplied URLs."""

import asyncio
import re
import ssl
from http.client import HTTPException, HTTPSConnection
from pathlib import Path

LINK = re.compile(r"\b(?:[a-z][\w+.-]*://|www\.|github\.com/)[^\s<>]+", re.IGNORECASE)
_REPO = re.compile(r"https://github\.com/([a-zA-Z0-9-]+)/([a-zA-Z0-9_.-]+)(?:/[^\s]*)?")
PASTE = "Please paste a project description instead, or share a public https://github.com/owner/repo link."


def repository(url: str) -> str | None:
    match = _REPO.fullmatch(url)
    if not match or match[2] in (".", ".."):
        return None
    return f"{match[1]}/{match[2]}"


def _fetch(path: str) -> bytes:
    context = ssl.create_default_context()
    if not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations("/etc/ssl/cert.pem")
    connection = HTTPSConnection("raw.githubusercontent.com", timeout=5, context=context)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        # HTTPSConnection never follows redirects.
        return response.read(100_000) if response.status == 200 else b""
    finally:
        connection.close()


async def readme(url: str) -> str | None:
    repo = repository(url)
    if not repo:
        return None
    try:
        async with asyncio.timeout(5):
            for branch in ("HEAD", "main", "master"):
                try:
                    data = await asyncio.to_thread(_fetch, f"/{repo}/{branch}/README.md")
                    description = data[:100_000].decode("utf-8", errors="replace")[:4000].strip()
                    if description:
                        return description
                except (OSError, ValueError, HTTPException):
                    continue
    except TimeoutError:
        return None
    return None
