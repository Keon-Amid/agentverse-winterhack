"""Persistent outbox for Benchmark reports waiting to reach Scout."""

import json
import logging
import os
import re
import stat as stat_module
from collections.abc import Awaitable, Callable
from pathlib import Path
from uuid import uuid4

logger = logging.getLogger(__name__)

Send = Callable[[dict], Awaitable[str]]
SAFE_AGENT = re.compile(r"agent1[a-z0-9]+")


def _is_report(data: object) -> bool:
    return (
        isinstance(data, dict)
        and isinstance(data.get("agent"), str)
        and bool(SAFE_AGENT.fullmatch(data["agent"]))
        and isinstance(data.get("claim"), str)
        and isinstance(data.get("passed"), bool)
        and isinstance(data.get("checks"), list)
    )


class Outbox:
    """Stores undelivered test reports on disk and retries them when Scout is reachable."""

    def __init__(self, folder: Path, send: Send):
        self._folder = Path(folder)
        self._send = send
        self._delivering = False

    def add(self, report_json: dict) -> Path:
        """Atomically writes one waiting file per agent and result (pass or fail)."""
        if not _is_report(report_json):
            raise ValueError("Not a valid test report")
        self._folder.mkdir(parents=True, exist_ok=True)
        result = "pass" if report_json["passed"] else "fail"
        target = self._folder / f"{report_json['agent']}-{result}.json"
        # Write a hidden temp file in the same folder so replace is atomic and deliver() skips it.
        tmp = self._folder / f".{target.name}.{uuid4().hex}.tmp"
        try:
            tmp.write_text(
                json.dumps(report_json, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            os.replace(tmp, target)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return target

    async def deliver(self) -> int:
        """Sends waiting reports oldest first. Stops the round if Scout doesn't confirm one."""
        if self._delivering:
            return 0
        self._delivering = True
        delivered = 0
        try:
            for path in self._waiting():
                loaded = self._read(path)
                if loaded is None:
                    continue
                report, before = loaded
                try:
                    outcome = await self._send(report)
                except Exception:
                    logger.exception("Could not deliver waiting report %s", path.name)
                    outcome = "lost"
                if outcome == "lost":
                    # Scout is probably down. If it's this report it can't read, the others go first
                    # next time.
                    self._move_to_back(path)
                    break
                self._remove_if_unchanged(path, before)
                delivered += 1
        finally:
            self._delivering = False
        return delivered

    def _waiting(self) -> list[Path]:
        if not self._folder.exists():
            return []
        dated: list[tuple[int, str, Path]] = []
        for path in self._folder.glob("*.json"):
            try:
                info = path.stat()
            except FileNotFoundError:
                continue
            if not stat_module.S_ISREG(info.st_mode):
                continue
            dated.append((info.st_mtime_ns, path.name, path))
        dated.sort()
        return [path for _, _, path in dated]

    def _read(self, path: Path) -> tuple[dict, os.stat_result] | None:
        try:
            with path.open(encoding="utf-8") as file:
                before = os.fstat(file.fileno())
                data = json.load(file)
        except FileNotFoundError:
            return None
        except (ValueError, RecursionError) as error:
            logger.warning("Quarantining corrupt outbox file %s: %s", path.name, error)
            self._quarantine(path)
            return None
        except OSError as error:
            logger.warning("Could not read outbox file %s: %s", path.name, error)
            return None
        if not _is_report(data):
            logger.warning("Quarantining non-report outbox file %s", path.name)
            self._quarantine(path)
            return None
        return data, before

    def _quarantine(self, path: Path):
        try:
            os.replace(path, path.with_suffix(".bad"))
        except FileNotFoundError:
            pass

    def _move_to_back(self, path: Path):
        try:
            os.utime(path)
        except FileNotFoundError:
            pass

    def _remove_if_unchanged(self, path: Path, before: os.stat_result):
        try:
            after = path.stat()
        except FileNotFoundError:
            return
        # Only delete the exact file we sent; a newer report replaces its inode and mtime.
        if (after.st_ino, after.st_mtime_ns, after.st_size) == (
            before.st_ino,
            before.st_mtime_ns,
            before.st_size,
        ):
            path.unlink(missing_ok=True)
