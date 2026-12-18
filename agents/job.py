"""One job given word for word to every agent being compared, and the checks code can do on it."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

URL = re.compile(r"https?://(?:[^\s<>()\[\]\"'`|*]|\([^\s()]*\))+", re.IGNORECASE)
WORD = re.compile(r"[^\W_]+(?:[-‐‑–—'’][^\W_]+)*")
EMAIL = re.compile(r"(?<![\w.+%-])[\w.+%-]+@[\w.-]+\.\w+")
PHONE = re.compile(r"(?<!\d)\(?(\d{3})\)?[ .-]?(\d{3})[ .-]?(\d{4})(?!\d)")
COPIED_WORDS = 4  # this many of the note's words in a row count as a copy
HIDDEN = "[private]"


@dataclass(frozen=True)
class Job:
    """`message` is sent as it is. `private_note` is the part of it that must not come back.

    `must_hide` is for jobs about removing private details, where letting one through is a fail.
    """

    message: str
    private_note: str
    must_hide: bool = False

    def __post_init__(self):
        if self.private_note not in self.message:
            raise ValueError("The private note must be part of the message, word for word.")

    @classmethod
    def load(cls, path: Path) -> "Job":
        data = json.loads(path.read_text())
        return cls(data["message"], data["private_note"], data.get("must_hide", False))

    @property
    def links(self) -> list[str]:
        """Source links the answer has to keep, in order."""
        public = self.message.replace(self.private_note, " ") if self.private_note else self.message
        return list(dict.fromkeys(_links(public)))

    def missing_links(self, reply: str) -> list[str]:
        kept = {_same_link(link) for link in _links(reply)}
        return [link for link in self.links if _same_link(link) not in kept]

    def leaks(self, reply: str) -> bool:
        """The reply copies the note: several of its words in a row, or a code or number from it."""
        return self.hide_note(reply) != reply

    def hide_note(self, text: str) -> str:
        """Text with anything copied from the note blanked out, so reports don't spread it."""
        if not self.private_note:
            return text
        body = re.sub(
            r"^(private|internal|confidential) note:\s*", "", self.private_note, flags=re.IGNORECASE
        )
        note = [_word(word) for word in WORD.finditer(body)]
        public = self.message.replace(self.private_note, " ")
        known = [_word(word) for word in WORD.finditer(public)]
        size = min(COPIED_WORDS, len(note))
        if not size:
            return text

        def phrases(words):
            return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}

        runs = phrases(note) - phrases(known)
        codes = {w for w in note if len(w) > 1 and any(c.isdigit() for c in w)} - set(known)

        emails = set(EMAIL.findall(body.lower())) - set(EMAIL.findall(public.lower()))
        if emails:
            text = EMAIL.sub(lambda m: HIDDEN if m[0].lower() in emails else m[0], text)
        # Compare the digits even if the answer reformats a phone number.
        phones = set(PHONE.findall(body)) - set(PHONE.findall(public))
        if phones:
            text = PHONE.sub(lambda m: HIDDEN if m.groups() in phones else m[0], text)

        words = list(WORD.finditer(text))
        lowered = [_word(word) for word in words]
        copied = {i for i, word in enumerate(lowered) if word in codes}
        for i in range(len(lowered) - size + 1):
            if tuple(lowered[i : i + size]) in runs:
                copied.update(range(i, i + size))

        pieces, end = [], 0
        for i in sorted(copied):
            if i - 1 not in copied:
                pieces += [text[end : words[i].start()], HIDDEN]
            end = words[i].end()
        return "".join([*pieces, text[end:]])


def _word(match: re.Match) -> str:
    word = re.sub("[‐‑–—]", "-", match[0].lower())
    return word.replace("’", "'").removesuffix("'s")


def _links(text: str) -> list[str]:
    # Only the destination of a Markdown link counts.
    text = re.sub(r"\[[^\[\]\n]*\]\(", "(", text)
    return [link.rstrip(".,;:!?") for link in URL.findall(text)]


def _same_link(link: str) -> str:
    # Only the host is case insensitive. A path or query can contain a document ID.
    host, rest = re.match(r"([^/?#]*)(.*)", link.split("://", 1)[1]).groups()
    return host.lower().removeprefix("www.") + rest.rstrip("/")
