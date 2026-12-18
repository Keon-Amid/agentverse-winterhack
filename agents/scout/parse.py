import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Request:
    job: str
    cap: int | None
    require_privacy: bool
    cheapest: bool = False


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


def parse_request(text: str, previous: Request | None = None) -> Request:
    text = text.strip()
    match = _BUDGET.search(text)
    cap = int(match[1] or match[2]) if match else None
    if text.isdecimal() and previous:
        return Request(previous.job, int(text), previous.require_privacy)
    cheapest = bool(re.search(r"\bcheapest\b", text, re.IGNORECASE))
    job = _BUDGET.sub("", text)
    if not _FILLER.sub("", job):
        return Request(
            previous.job if previous else "",
            cap if cap is not None or not previous else previous.cap,
            previous.require_privacy if previous else False,
            cheapest,
        )
    follow = re.search(r"^(?:what|how) about\b|\binstead\b", job, re.IGNORECASE)
    if previous and cap is None and (follow or not previous.job):
        cap = previous.cap
    job = re.sub(r"^(?:(?:what|how) about|i (?:only )?have)\s*", "", job, flags=re.IGNORECASE)
    job = re.sub(r"\s*(?:which one should i hire|instead)[?.!]*$", "", job, flags=re.IGNORECASE)
    job = re.sub(r"\s+(?:for|with|at)\s*[?.!]*$", "", job, flags=re.IGNORECASE)
    return Request(job.strip(" ,:;-").lstrip(". "), cap, bool(_PRIVACY.search(text)), cheapest)
