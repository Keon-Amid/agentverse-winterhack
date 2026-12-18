import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Request:
    job: str
    cap: int | None
    require_privacy: bool
    project: bool = False
    default_cap: bool = False


_BUDGET = re.compile(
    r"\b(?:budget(?: of| is)?|cap(?: of| is)?|under|up to|max|i have)[: ]+(\d+)\b"
    r"(?!\.\d)(?:[ -]+credits?\b)?|(?<![\w.-])(\d+)[ -]+credits?\b",
    re.IGNORECASE,
)
_PRIVACY = re.compile(
    r"\b(?:internal|private|confidential|privacy|do(?:n't|n’t| not) repeat)\b", re.IGNORECASE
)
_FILLER = re.compile(
    r"\b(?:what if|how about|what about|what['’]s|what is|anything|cheapest|option|"
    r"i|we|my|our|the|a|an|now|only|have|has|is|can|need|want|agent|agents|something|"
    r"spend|afford|instead|please|just|make|it|to|with|for|budget|change|lower|raise|"
    r"which one should i hire|who should i hire)\b|[^\w]+",
    re.IGNORECASE,
)
_HELP = re.compile(
    r"(?:(?:hi|hey|hello|howdy|good (?:morning|evening|afternoon))\b[ ,!]*(?:scout|there)?)?"
    r"[ ,!]*(?:help|what can you do|how does this work|who are you)?[.!? ]*",
    re.IGNORECASE,
)


def wants_help(text: str) -> bool:
    return bool(_HELP.fullmatch(text.strip()))


_SHOP = re.compile(
    r"\b(?:what (?:should|can) (?:i|we|my project|our team) buy|"
    r"(?:3|three) (?:agents|creations|listings)|shopping list|what to buy)\b",
    re.IGNORECASE,
)
_PROJECT = re.compile(
    r"\b(?:project|building|built|developing|app|platform|tool|product|prototype|"
    r"we (?:make|help|turn)|my (?:bot|agent)|our (?:bot|agent))\b",
    re.IGNORECASE,
)


def parse_request(text: str, previous: Request | None = None, *, repo=False) -> Request:
    text = text[:4000].strip()
    match = _BUDGET.search(text)
    cap = int(match[1] or match[2]) if match else None
    if text.isdecimal() and previous:
        cap, text = int(text), ""
    shopping = bool(_SHOP.search(text)) or repo
    job = _SHOP.sub("", _BUDGET.sub("", text))
    job = re.sub(r"([.?!])[.?!\s]+$", r"\1", job)
    if not _FILLER.sub("", job):
        return Request(
            previous.job if previous else "",
            cap if cap is not None or not previous else previous.cap,
            previous.require_privacy if previous else False,
            shopping or bool(previous and previous.project),
            bool(previous and previous.default_cap and cap is None),
        )
    follow = re.search(r"^(?:what|how) about\b|\binstead\b", job, re.IGNORECASE)
    pending = previous and not previous.job
    if previous and cap is None and (follow or pending):
        cap = previous.cap
    project = bool(
        shopping
        or _PROJECT.search(job)
        or (pending and previous.project)
        or len(job.split()) >= 25
        or "\n" in job
    )
    job = re.sub(r"^(?:(?:what|how) about|i (?:only )?have)\s*", "", job, flags=re.IGNORECASE)
    job = re.sub(r"\s*(?:which one should i hire|instead)[?.!]*$", "", job, flags=re.IGNORECASE)
    job = re.sub(r"\s+(?:for|with|at)\s*[?.!]*$", "", job, flags=re.IGNORECASE)
    return Request(job.strip(" ,:;-").lstrip(". "), cap, bool(_PRIVACY.search(text)), project)
