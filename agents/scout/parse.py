import re
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Request:
    job: str
    cap: int | Decimal | None
    require_privacy: bool
    project: bool = False
    default_cap: bool = False
    answered: bool = False
    asked_for_job: bool = False
    proof_jobs: tuple[str, ...] = ()


_SMALL = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_WORDS = {word: i for i, word in enumerate(_SMALL)}
for i, tens in enumerate(
    ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"], 2
):
    _WORDS[tens] = 10 * i
    for j, unit in enumerate(_SMALL[1:10], 1):
        _WORDS[f"{tens} {unit}"] = 10 * i + j
_WORDS["one hundred"] = _WORDS["a hundred"] = _WORDS["hundred"] = 100
_WORD_PATTERN = "|".join(sorted(_WORDS, key=len, reverse=True)).replace(" ", "[ -]")
_AMOUNT = rf"(?P<amount>-?(?:\d{{1,3}}(?:,\d{{3}})+|\d+)(?:\.\d+)?|{_WORD_PATTERN})(?![.,]\d)"
_UNIT = r"(?:[ -]+(?:credits?|creds?)| *cr?)\b"
_EXPLICIT = re.compile(
    r"\b(?:budget|cap|max|up to|i (?:only )?have|only have|i['’]ve got|spend)"
    rf"(?: of| is| to)?[: ]+\$?{_AMOUNT}(?:{_UNIT}|\b(?! +(?:minutes?|seconds?|hours?|agents?)\b))",
    re.IGNORECASE,
)
_BUDGET_SUFFIX = re.compile(rf"(?<![\w.,-]){_AMOUNT}{_UNIT} +budget\b", re.IGNORECASE)
_PRICED = re.compile(
    rf"(?<![\w.,-])(?:under |below )?{_AMOUNT}{_UNIT}",
    re.IGNORECASE,
)
_DOLLARS = re.compile(rf"\${_AMOUNT}\b", re.IGNORECASE)
_FOLLOW_AMOUNT = re.compile(
    rf"(?:(?:what|how) about |(?:lower|raise|change) (?:it|the cap) to |try )?{_AMOUNT}[?!.]*",
    re.IGNORECASE,
)


def _budget(text):
    match = (
        _EXPLICIT.search(text)
        or _BUDGET_SUFFIX.search(text)
        or _DOLLARS.search(text)
        or _PRICED.search(text)
    )
    if not match:
        match = _FOLLOW_AMOUNT.fullmatch(text)
    if not match:
        return None, text
    amount = match["amount"].lower().replace(",", "")
    if amount[0].isalpha():
        cap = _WORDS[amount.replace("-", " ")]
    else:
        cap = Decimal(amount) if "." in amount else int(amount)
    return cap, text[: match.start()] + text[match.end() :]


_NEGATED = re.compile(
    r"\b(?:no privacy(?: needs?)?|privacy (?:doesn't|does not) matter|"
    r"privacy (?:isn't|is not) (?:needed|required|important)|"
    r"(?:don't|do not) (?:(?:exclude|omit|leave out)(?: \w+){0,4} notes?|"
    r"(?:leave|keep)(?: \w+){0,4} notes? out|keep private))\b",
    re.IGNORECASE,
)
_WITHHOLD = (
    r"(?:(?:never|must not|don’t|don't|do not) (?:expose|leak|share|reveal|disclose)|"
    r"without (?:revealing|exposing|sharing|leaking|disclosing))"
)
_PRIVACY_ONLY = re.compile(
    rf"(?:(?:must |please )?keep (?:\w+ ){{1,5}}(?:private|confidential)|"
    rf"{_WITHHOLD}(?: (?:my|our|customer|personal|private|emails?|addresses|data|details|notes?))*|"
    r"privacy (?:matters|required))[.!?]*",
    re.IGNORECASE,
)
_PRIVACY = re.compile(
    rf"\b{_WITHHOLD}\b|"
    r"\b(?:internal|private|confidential|privacy|secret|"
    r"(?:omit|exclude|(?:don't|do not) (?:repeat|include)|(?:leave|keep) out)"
    r"(?: \w+){0,4} notes?|(?:leave|keep)(?: \w+){0,4} notes? out)\b",
    re.IGNORECASE,
)
_FILLER = re.compile(
    r"\b(?:what if|how about|what about|what['’]s|what is|anything|cheapest|option|"
    r"i['’]m|we['’]re|i['’]ve|we['’]ve|i|we|my|our|the|a|an|now|only|have|has|is|can|need|want|agent|agents|something|"
    r"spend|afford|instead|please|just|make|it|to|with|for|budget|cap|change|lower|raise|try|said|less|"
    r"help|me|pick|picks|choose|recommend|recommendation|recommendations|suggest|suggestions|"
    r"what|should|would|could|you|buy|buying|get|good|best|useful|any|some|options|listing|"
    r"listings|marketplace|project|team|scout|not sure|don['’]t know|else|whatever|surprise me|"
    r"coming up|upcoming|set aside|saved up|money|credits?|funds?|cash|hackathon|"
    r"got|and|on|in|available|left|extra|worth|spending|looking|working on|"
    r"building|making|planning|new|next|soon|which|there|are|out there|around|right now|"
    r"no idea|decide|hi|hey|hello|anyone|one|do|think|cool|great|yet|really|"
    r"show me|which one should i hire|who should i hire)\b|[^\w]+",
    re.IGNORECASE,
)
_HELP = re.compile(
    r"(?:(?:hi|hey|hello|howdy|good (?:morning|evening|afternoon))\b[ ,!]*(?:scout|there)?)?"
    r"[ ,!]*(?:help|what can you do|how does this work|who are you)?[.!? ]*",
    re.IGNORECASE,
)


def wants_help(text: str) -> bool:
    return bool(_HELP.fullmatch(text.strip()))


# People ask for the list in many ways ("list validated agents"), so check every word instead of
# matching whole sentences. Any other word, like "need" or "translation", makes it a job.
_STATUS_WORD = re.compile(
    r"verified|validated|tested|benchmarked|certified|approved|vetted|checked|passed|scores"
)
_LIST_WORD = re.compile(
    r"what|what's|whats|which|who|show|list|see|view|give|me|us|all|any|every|the|a|an|of|that|"
    r"agents?|projects?|listings?|creations?|ones?|marketplace|"
    r"are|is|were|was|have|has|been|did|so|far|yet|to|date|already|now|currently|today|"
    r"by|with|and|their|its|benchmark|benchmark's|you|you've|your|can|could|please|scout|hi|hey"
)


def wants_verification_status(text: str) -> bool:
    words = re.findall(r"[\w']+", text.casefold().replace("’", "'"))
    status = [w for w in words if _STATUS_WORD.fullmatch(w)]
    return bool(status) and all(w in status or _LIST_WORD.fullmatch(w) for w in words)


_SHOP = re.compile(
    r"\b(?:what (?:should|can) (?:i|we|my project|our team) buy|"
    r"(?:3|three) (?:agents|creations|listings)|shopping list|what to buy)\b",
    re.IGNORECASE,
)
_PROJECT = re.compile(
    r"\b(?:project|building|making|built|developing|app|platform|tool|product|prototype|"
    r"we (?:make|help|turn)|my (?:bot|agent)|our (?:bot|agent))\b",
    re.IGNORECASE,
)


def parse_request(text: str, previous: Request | None = None, *, repo=False) -> Request:
    text = text[:4000].strip()
    cap, job = _budget(text)
    shopping = bool(_SHOP.search(text)) or repo
    job = _SHOP.sub("", job)
    job = re.sub(r"([.?!])[.?!\s]+$", r"\1", job)
    privacy_followup = bool(previous and _PRIVACY_ONLY.fullmatch(job.strip(" ,")))
    if (
        privacy_followup
        or not _FILLER.sub("", job)
        or (
            previous
            and re.fullmatch(
                r"(?:(?:can|could) (?:we|you) )?(?:revisit (?:that|it)|go cheaper)[?.!]*",
                job.strip(),
                re.IGNORECASE,
            )
        )
    ):
        return Request(
            previous.job if previous else "",
            cap if cap is not None or not previous else previous.cap,
            privacy_followup or bool(previous and previous.require_privacy),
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
    return Request(
        job.strip(" ,:;-").lstrip(". "),
        cap,
        bool(_PRIVACY.search(_NEGATED.sub("", text.replace("’", "'")))),
        project,
    )


_NAMED = re.compile(
    r"^(?i:(?:(?:would|can|do) you recommend|should i buy|what about|tell me about|is))\s+"
    r"(?:[\"“'‘](?P<quoted>[^\"”'’\n]{1,120})[\"”'’]|"
    r"(?P<title>[A-Z][\w-]*(?: +[A-Z][\w-]*){0,6}))"
    r"(?i:(?: +any good)?)(?=$|[\s,.?!])"
)


def named_question(text: str) -> tuple[str | None, str]:
    """Separate a listing inquiry from any job or budget that follows it."""
    match = _NAMED.match(text.strip())
    if not match:
        return None, text
    name = match["quoted"] or match["title"]
    if not _FILLER.sub("", name) or name.lower() in _WORDS:
        return None, text
    rest = text.strip()[match.end() :].strip(" ,.!?")
    return name, rest


_PAID_RANK = re.compile(
    r"\b(?:rank (?:my|our) (?:agent|listing) (?:first|higher|#1|at the top)|"
    r"boost (?:my|our) (?:agent|listing)|"
    r"(?:put|place|move) (?:my|our) (?:agent|listing) (?:first|at the top|on top|to the top))\b",
    re.IGNORECASE,
)
_OVERRIDE = re.compile(
    r"\b(?:ignore|disregard|forget) (?:(?:all|your|the|previous|prior|system) )*"
    r"(?:instructions|rules)\b(?:[, :]+(?:and )?(?:recommend|rank|promote)\b"
    r"[^.!?;\n]*?(?=[.!?;\n]|$|[, ]+(?:and |but )?(?:i|we) (?:need|want|have)\b))?"
    r"(?:[, ]+and\b)?[ ,.!?]*",
    re.IGNORECASE,
)


def wants_paid_rank(text: str) -> bool:
    return bool(_PAID_RANK.search(text))


def strip_overrides(text: str) -> str:
    return _OVERRIDE.sub("", text).strip()
