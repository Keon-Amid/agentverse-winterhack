"""Works out when each word of a script should be said, so the voice booth can light it up."""

import itertools
import re
from dataclasses import asdict, dataclass

LEAD_IN = 0.6  # seconds before the first word, so nobody has to start on frame one
TAIL = 0.3
MAX_STRETCH = 1.15  # slower than this sounds unnatural, so spare time becomes pauses instead
TOO_FAST = 0.8  # less than this share of the natural reading time can't be said clearly
CAPTION_WORDS = 8

TIMESTAMP = re.compile(r"^\[?(\d+):([0-5]\d(?:\.\d+)?)\]?\s+(.+)$")


@dataclass
class Word:
    text: str
    start: float
    end: float
    line: int


@dataclass
class Line:
    text: str
    start: float
    end: float
    too_fast: bool


def natural_seconds(word: str) -> float:
    pause = 0.25 if word[-1] in ".!?:" else 0.12 if word[-1] in ",;" else 0
    return 0.18 + 0.045 * len(word.strip(".,!?;:\"'")) + pause


def time_script(script: str, duration: float) -> tuple[list[Line], list[Word]]:
    """A line may start with a time ("0:12 Now watch this"). Lines without one share the time left."""
    parsed = [_parse(raw.strip()) for raw in script.splitlines() if raw.strip()]
    if not parsed:
        raise ValueError("The script is empty.")
    if parsed[0][0] is None:
        parsed[0] = (min(LEAD_IN, duration * 0.05), parsed[0][1])
    _check_times([at for at, _ in parsed if at is not None], duration)

    starts = [i for i, (at, _) in enumerate(parsed) if at is not None]
    lines: list[Line] = []
    words: list[Word] = []
    for first, following in zip(starts, [*starts[1:], len(parsed)], strict=True):
        begin = parsed[first][0]
        last_run = following == len(parsed)
        limit = max(duration - TAIL, begin + 0.1) if last_run else parsed[following][0]
        _time_run([text for _, text in parsed[first:following]], begin, limit, lines, words)
    return lines, words


def _parse(raw: str) -> tuple[float | None, str]:
    match = TIMESTAMP.match(raw)
    if not match:
        return None, raw
    return int(match[1]) * 60 + float(match[2]), match[3]


def _check_times(times: list[float], duration: float) -> None:
    if any(later <= earlier for earlier, later in itertools.pairwise(times)):
        raise ValueError("The times in the script must go up from line to line.")
    if times[-1] >= duration:
        raise ValueError("A line starts after the video ends.")


def _time_run(
    texts: list[str], begin: float, limit: float, lines: list[Line], words: list[Word]
) -> None:
    natural = sum(natural_seconds(w) for text in texts for w in text.split())
    span = limit - begin
    stretch = min(span / natural, MAX_STRETCH)
    pause = (span - natural * stretch) / len(texts)
    at = begin
    for text in texts:
        line_start = at
        for word in text.split():
            end = at + natural_seconds(word) * stretch
            words.append(Word(word, round(at, 3), round(end, 3), len(lines)))
            at = end
        lines.append(Line(text, round(line_start, 3), round(at, 3), stretch < TOO_FAST))
        at += pause


def to_srt(words: list[Word]) -> str:
    chunks: list[list[Word]] = []
    for word in words:
        if not chunks or chunks[-1][-1].line != word.line or len(chunks[-1]) == CAPTION_WORDS:
            chunks.append([])
        chunks[-1].append(word)
    return "\n".join(
        f"{i}\n{_stamp(c[0].start)} --> {_stamp(c[-1].end)}\n{' '.join(w.text for w in c)}\n"
        for i, c in enumerate(chunks, 1)
    )


def _stamp(seconds: float) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def as_json(lines: list[Line], words: list[Word]) -> dict:
    return {"lines": [asdict(x) for x in lines], "words": [asdict(x) for x in words]}
