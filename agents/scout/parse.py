import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Request:
    job: str
    cap: int | None
    require_privacy: bool


_BUDGET = re.compile(
    r"\b(?:budget(?: of| is)?|cap(?: of| is)?|under)\s+(\d+)\b(?:[ -]+credits?\b)?"
    r"|(?<![\w.-])(\d+)[ -]+credits?\b",
    re.IGNORECASE,
)
_PRIVACY = re.compile(
    r"\b(?:internal|private|confidential|privacy|do(?:n't|n’t| not) repeat)\b", re.IGNORECASE
)
_FILLER = re.compile(
    r"\b(?:what if|how about|what about|i|we|my|our|the|a|an|now|only|have|has|is|can|"
    r"spend|afford|instead|please|just|make|it|to|with|for|budget|change|lower|raise|"
    r"which one should i hire|who should i hire)\b|[^\w]+",
    re.IGNORECASE,
)


def parse_request(text: str, previous: Request | None = None) -> Request:
    match = _BUDGET.search(text)
    cap = int(match[1] or match[2]) if match else None
    if match and previous and not _FILLER.sub("", _BUDGET.sub("", text)):
        return Request(previous.job, cap, previous.require_privacy)
    job = re.sub(r"^i (?:only )?have \d+ credits?\.\s*", "", text.strip(), flags=re.IGNORECASE)
    job = re.sub(r"\s*which one should i hire\?$", "", job, flags=re.IGNORECASE)
    return Request(job.strip() or text.strip(), cap, bool(_PRIVACY.search(text)))
