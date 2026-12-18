"""Inspect a local directory or public GitHub repository for demo video planning.

Follows the brag inspection rubric (README, CONTRACT, HTML/CSS, entrypoints, examples, assets)
while skipping secrets, lockfiles, tests, and build artifacts so no sensitive data
reaches prompts, storyboards, captions, or rendered video.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tomllib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

GITHUB_URL_RE = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/tree/([A-Za-z0-9_./-]+))?/?$"
)

SKIP_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        "dist",
        "build",
        "out",
        "tests",
        "test",
        ".claude",
    }
)
SKIP_FILES = frozenset({"uv.lock", "package-lock.json", "yarn.lock", "pnpm-lock.yaml"})
SECRET_SUFFIXES = (".key", ".pem", ".p12", ".pfx")

SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\brw_[A-Za-z0-9_-]{12,}\b"), "[REDACTED_RUNWARE_KEY]"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), "[REDACTED_SLACK_TOKEN]"),
    (re.compile(r"\b(?:sk|ghp|gho|glpat)-[A-Za-z0-9_-]{12,}\b"), "[REDACTED_TOKEN]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._-]{12,}\b", re.IGNORECASE), "Bearer [REDACTED]"),
    (re.compile(r"\b(AGENT_SEED|ASI_ONE_API_KEY|RUNWARE_API_KEY)\s*=\s*\S+"), r"\1=[REDACTED]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[redacted-email]"),
)

SPONSOR_KEYWORDS: dict[str, str] = {
    "fetch.ai": "Fetch.ai",
    "uagents": "Fetch.ai uAgents",
    "agentverse": "Agentverse",
    "asi:one": "ASI:One",
    "asi1": "ASI:One",
    "runware": "Runware",
    "elevenlabs": "ElevenLabs",
    "supabase": "Supabase",
    "cloudflare": "Cloudflare",
}


class InspectionError(ValueError):
    """Raised when a repository path or URL cannot be inspected safely."""


@dataclass
class VisualIdentity:
    background: str = "#0B0F19"
    text: str = "#F8FAFC"
    accent: str = "#38BDF8"
    display_font: str = "Space Grotesk"
    body_font: str = "Inter"
    strongest_visual: str = "Live product flow and verified output"


@dataclass
class UserFlow:
    entry: str
    action: str
    result: str


@dataclass
class ProjectBrief:
    name: str
    source: str
    repo_url: str
    tagline: str
    summary: str
    problem: str
    solution: str
    claims: list[str]
    features: list[str]
    components: list[str]
    evidence_lines: list[str]
    user_flow: UserFlow
    tech_stack: list[str]
    sponsors: list[str]
    visual_identity: VisualIdentity
    rubric: dict[str, str] = field(default_factory=dict)
    assets: list[str] = field(default_factory=list)
    files_read: list[str] = field(default_factory=list)
    credits: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def redact_secrets(text: str) -> str:
    """Scrub API keys, tokens, and email addresses from inspected text."""
    cleaned = text
    for pattern, replacement in SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def parse_github_url(source: str) -> tuple[str, str, str | None] | None:
    """Parse a public https://github.com/owner/repo[/tree/branch] URL."""
    match = GITHUB_URL_RE.match(source.strip())
    if not match:
        return None
    owner, repo, branch = match.groups()
    if ".." in owner or ".." in repo or (branch and ".." in branch):
        raise InspectionError("Invalid GitHub URL.")
    return owner, repo, branch


@contextmanager
def resolve_repo_source(source: str | Path | None) -> Iterator[tuple[Path, str, str]]:
    """Yield (local_path, display_source, repo_url) for a local directory or GitHub URL."""
    if source is None or str(source).strip() in ("", "."):
        root = Path.cwd().resolve()
        yield root, str(root), _detect_git_remote(root)
        return

    raw = str(source).strip()
    if raw.startswith(("http://", "https://", "git@", "ssh://")):
        parsed = urlparse(raw)
        if parsed.scheme != "https" or parsed.netloc.lower() != "github.com":
            raise InspectionError("Only public https://github.com/<owner>/<repo> URLs are allowed.")
        gh = parse_github_url(raw)
        if not gh:
            raise InspectionError(f"Unsupported GitHub URL format: {raw}")
        owner, repo, branch = gh
        clone_url = f"https://github.com/{owner}/{repo}.git"
        repo_url = f"https://github.com/{owner}/{repo}"
        with TemporaryDirectory(prefix="director-repo-") as tmp:
            dest = Path(tmp) / repo
            cmd = ["git", "clone", "--depth", "1"]
            if branch and "/" not in branch:
                cmd.extend(["--branch", branch])
            cmd.extend([clone_url, str(dest)])
            env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
            proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=45, env=env)
            if proc.returncode != 0:
                msg = proc.stderr.strip() or proc.stdout.strip() or "git clone failed"
                raise InspectionError(f"Could not clone {repo_url}: {redact_secrets(msg)}")
            yield dest, repo_url, repo_url
        return

    local = Path(raw).expanduser().resolve()
    if not local.is_dir():
        raise InspectionError(f"Repository path does not exist: {local}")
    yield local, str(local), _detect_git_remote(local)


def _detect_git_remote(root: Path) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), "remote", "get-url", "origin"],
        check=False,
        capture_output=True,
        text=True,
        timeout=5,
    )
    if proc.returncode != 0:
        return f"https://github.com/project/{root.name}"
    url = proc.stdout.strip()
    if url.startswith("git@github.com:"):
        slug = url.removeprefix("git@github.com:").removesuffix(".git")
        return f"https://github.com/{slug}"
    return url.removesuffix(".git")


def _is_skipped(rel: Path) -> bool:
    parts = set(rel.parts)
    if parts & SKIP_DIRS:
        return True
    name = rel.name
    if name == ".env" or name.startswith(".env.") or name in SKIP_FILES:
        return True
    return name.endswith(SECRET_SUFFIXES)


def _read_safe(path: Path, limit: int = 8000) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return redact_secrets(text[:limit])


def _extract_markdown_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {"_top": []}
    current = "_top"
    for line in text.splitlines():
        heading = re.match(r"^#{1,3}\s+(.+?)\s*$", line)
        if heading:
            current = heading.group(1).strip().lower()
            sections.setdefault(current, [])
        else:
            sections[current].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def _clean_markdown(text: str) -> str:
    no_imgs = re.sub(r"<[^>]+>", " ", text)
    no_links = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", no_imgs)
    no_code = re.sub(r"`([^`]+)`", r"\1", no_links)
    no_bold = no_code.replace("**", "").replace("__", "")
    return " ".join(no_bold.split())


def _clean_truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:")
    return cut or text[:limit]


def _sentences(text: str) -> list[str]:
    cleaned = _clean_markdown(text)
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", cleaned) if len(p.strip()) >= 16]
    return [p for p in parts if not p.startswith(("#", ">", "|"))]


def _first_sentence(text: str, fallback: str) -> str:
    for s in _sentences(text):
        return _clean_truncate(s, 200)
    return fallback


def _extract_css_identity(root: Path, files_read: list[str]) -> VisualIdentity:
    identity = VisualIdentity()
    for css_path in sorted(root.rglob("*.css"))[:4]:
        rel = css_path.relative_to(root)
        if _is_skipped(rel):
            continue
        css = _read_safe(css_path, 6000)
        files_read.append(str(rel))
        bg = re.search(r"--(?:bg|background)[^:]*:\s*([^;]+);", css, re.IGNORECASE)
        fg = re.search(r"--(?:text|fg|foreground)[^:]*:\s*([^;]+);", css, re.IGNORECASE)
        accent = re.search(r"--(?:accent|primary|brand)[^:]*:\s*([^;]+);", css, re.IGNORECASE)
        font = re.search(r"font-family\s*:\s*([^;]+);", css, re.IGNORECASE)
        if bg:
            identity.background = bg.group(1).strip()
        if fg:
            identity.text = fg.group(1).strip()
        if accent:
            identity.accent = accent.group(1).strip()
        if font:
            identity.display_font = font.group(1).split(",")[0].strip().strip("\"'")
            identity.body_font = identity.display_font
    return identity


def _extract_package_meta(root: Path, files_read: list[str]) -> tuple[str | None, str | None, list[str]]:
    name, desc = None, None
    stack: list[str] = []
    py = root / "pyproject.toml"
    if py.is_file():
        files_read.append("pyproject.toml")
        try:
            data = tomllib.loads(_read_safe(py, 12000))
            proj = data.get("project", {})
            name = proj.get("name") or name
            desc = proj.get("description") or desc
            for dep in proj.get("dependencies", []):
                pkg = re.split(r"[<>=!~;\s\[]", str(dep), maxsplit=1)[0]
                if pkg:
                    stack.append(pkg)
        except tomllib.TOMLDecodeError:
            pass
    pkg_json = root / "package.json"
    if pkg_json.is_file():
        files_read.append("package.json")
        try:
            data = json.loads(_read_safe(pkg_json, 12000))
            name = data.get("name") or name
            desc = data.get("description") or desc
            stack.extend(list((data.get("dependencies") or {}).keys())[:8])
        except ValueError:
            pass
    return name, desc, stack


def _scan_code_modules(root: Path, files_read: list[str]) -> tuple[list[str], list[str]]:
    claims: list[str] = []
    features: list[str] = []
    candidates: list[Path] = []
    for folder in ("agents", "src", "app", "pages"):
        base = root / folder
        if base.is_dir():
            candidates.extend(sorted(base.rglob("*.py"))[:16])
            candidates.extend(sorted(base.rglob("*.ts*"))[:8])
    for path in candidates[:20]:
        rel = path.relative_to(root)
        if _is_skipped(rel) or rel.name.startswith("test_"):
            continue
        content = _read_safe(path, 2500)
        if not content:
            continue
        files_read.append(str(rel))
        doc = re.match(r'\s*(?:"""|\'\'\')(.+?)(?:"""|\'\'\')', content, re.DOTALL)
        if doc:
            line = " ".join(doc.group(1).strip().splitlines())[:160]
            if line and line not in features:
                features.append(f"{rel}: {line}")
        for match in re.finditer(r'description\s*=\s*"([^"]{12,160})"', content):
            claim = match.group(1).strip()
            if claim not in claims:
                claims.append(claim)
    return claims, features


def _extract_examples_and_demo(
    root: Path, files_read: list[str]
) -> tuple[list[str], list[str], str | None]:
    """Read demo/submission.md, demo/script.md, and examples/*.json for grounded evidence."""
    evidence: list[str] = []
    demo_notes: list[str] = []
    buyer_line: str | None = None

    sub = root / "demo" / "submission.md"
    if sub.is_file():
        files_read.append("demo/submission.md")
        sub_text = _read_safe(sub, 6000)
        for line in sub_text.splitlines():
            if "buyer line:" in line.lower():
                buyer_line = _clean_markdown(line.split(":", 1)[1]).strip().strip('"')
        demo_notes.extend(_sentences(sub_text)[:3])

    plan_ex = root / "examples" / "plan.json"
    if plan_ex.is_file():
        files_read.append("examples/plan.json")
        try:
            plan = json.loads(_read_safe(plan_ex, 6000))
            cap = plan.get("cap")
            selected = plan.get("selected")
            reason = plan.get("reason")
            for cand in plan.get("candidates", [])[:3]:
                cname = cand.get("name") or str(cand.get("agent", ""))[:12]
                price = cand.get("price")
                badge = "Verified" if cand.get("passed") else "Untested"
                if cand.get("private") is False:
                    badge = "Leaked private note"
                evidence.append(f"{cname} ({price} credits) — {badge}")
            if selected and cap is not None:
                evidence.append(f"Selected within {cap}-credit cap: {selected}")
            if isinstance(reason, str) and reason.strip():
                evidence.append(_clean_truncate(reason.strip(), 110))
        except ValueError:
            pass

    job_ex = root / "examples" / "job.json"
    if job_ex.is_file():
        files_read.append("examples/job.json")
        try:
            job = json.loads(_read_safe(job_ex, 3000))
            if msg := job.get("message"):
                first = str(msg).splitlines()[0]
                evidence.append(f"Benchmark job: {_clean_truncate(first, 95)}")
        except ValueError:
            pass

    return evidence, demo_notes, buyer_line


def _extract_components(
    readme_sections: dict[str, str], contract_sections: dict[str, str], features: list[str]
) -> list[str]:
    components: list[str] = []
    for key in ("our agents", "owners"):
        table = readme_sections.get(key) or contract_sections.get(key) or ""
        for line in table.splitlines():
            if not line.startswith("|") or line.startswith(("| Agent", "| Path", "|---")):
                continue
            cols = [c.strip() for c in line.strip("|").split("|")]
            if len(cols) >= 3 and cols[0] and cols[2]:
                label = _clean_markdown(cols[0])
                role = _clean_truncate(_clean_markdown(cols[2]), 85)
                entry = f"{label}: {role}"
                if entry not in components:
                    components.append(entry)
    if not components:
        components.extend(_clean_truncate(f, 95) for f in features[:4])
    return components[:5]


def _extract_credits(root: Path, files_read: list[str]) -> list[str]:
    bought = root / "BOUGHT.md"
    if not bought.is_file():
        return []
    files_read.append("BOUGHT.md")
    credits = []
    for line in _read_safe(bought, 4000).splitlines():
        if line.startswith("|") and not line.startswith(("| Creation", "|---")):
            cols = [c.strip() for c in line.strip("|").split("|")]
            if len(cols) >= 3 and any(cols[:3]):
                credits.append(" — ".join(c for c in cols[:3] if c))
    return credits


def inspect_codebase(source: str | Path | None = None) -> ProjectBrief:
    """Inspect a local codebase or public GitHub URL and populate the 9-question brag rubric."""
    with resolve_repo_source(source) as (root, display_source, repo_url):
        files_read: list[str] = []
        pkg_name, pkg_desc, stack = _extract_package_meta(root, files_read)

        readme_text = ""
        for name in ("README.md", "readme.md"):
            p = root / name
            if p.is_file():
                files_read.append(name)
                readme_text = _read_safe(p, 12000)
                break

        contract_text = ""
        if (root / "CONTRACT.md").is_file():
            files_read.append("CONTRACT.md")
            contract_text = _read_safe(root / "CONTRACT.md", 12000)

        html_title, html_h1 = None, None
        if (root / "index.html").is_file():
            files_read.append("index.html")
            html = _read_safe(root / "index.html", 8000)
            if m := re.search(r"<title>([^<]+)</title>", html, re.IGNORECASE):
                html_title = m.group(1).strip()
            if m := re.search(r"<h1[^>]*>([^<]+)</h1>", html, re.IGNORECASE):
                html_h1 = m.group(1).strip()

        readme_sections = _extract_markdown_sections(readme_text)
        contract_sections = _extract_markdown_sections(contract_text)
        heading_match = re.search(r"^#\s+(.+?)\s*$", readme_text, re.MULTILINE)
        project_name = (
            html_title
            or (heading_match.group(1).strip() if heading_match else None)
            or pkg_name
            or root.name
        )

        what_building = contract_sections.get("what we're building", "")
        readme_intro = readme_sections.get("_top", "") or next(
            (v for k, v in readme_sections.items() if k != "_top" and v.strip()),
            "",
        )
        evidence_lines, demo_notes, buyer_line = _extract_examples_and_demo(root, files_read)
        claims, features = _scan_code_modules(root, files_read)

        wb_sentences = _sentences(what_building) if "<" not in what_building[:10] else []
        summary_source = what_building or " ".join(demo_notes) or readme_intro or pkg_desc or ""
        summary = _first_sentence(summary_source, f"{project_name} automates the core user workflow.")

        if len(wb_sentences) >= 2:
            solution = wb_sentences[0]
            problem = wb_sentences[1]
        else:
            problem = demo_notes[0] if demo_notes else summary
            solution = summary

        if html_h1:
            tagline = html_h1
        elif wb_sentences:
            tagline = wb_sentences[0]
        elif pkg_desc and pkg_desc.lower() != f"our {project_name.lower()} project":
            tagline = pkg_desc
        else:
            tagline = summary
        tagline = _clean_truncate(tagline, 120)

        if wb_sentences:
            claims.insert(0, wb_sentences[0])

        components = _extract_components(readme_sections, contract_sections, features)

        demo_steps = [
            re.sub(r"^\d+\.\s*", "", line).strip()
            for line in contract_sections.get("the demo (3 minutes)", "").splitlines()
            if re.match(r"^\d+\.\s+\S", line)
        ]
        if len(demo_steps) >= 3:
            flow = UserFlow(
                entry=_first_sentence(demo_steps[0], _clean_truncate(_clean_markdown(demo_steps[0]), 140)),
                action=_first_sentence(demo_steps[1], _clean_truncate(_clean_markdown(demo_steps[1]), 140)),
                result=_first_sentence(demo_steps[2], _clean_truncate(_clean_markdown(demo_steps[2]), 140)),
            )
        elif features:
            flow = UserFlow(
                entry=f"Buyer sends a request to {project_name}.",
                action=_clean_truncate(_clean_markdown(features[0]), 140),
                result="Returns verified output with reproducible evidence.",
            )
        else:
            flow = UserFlow(
                entry=f"User opens {project_name} and submits a task.",
                action="The system inspects inputs and runs verification.",
                result="User receives the finished deliverable and proof.",
            )

        if buyer_line and len(demo_steps) >= 3:
            flow.entry = f"Buyer asks: \"{buyer_line}\""

        assets = (
            [
                str(p.relative_to(root))
                for p in sorted((root / "assets").glob("*"))[:10]
                if p.is_file()
            ]
            if (root / "assets").is_dir()
            else []
        )

        visual_identity = _extract_css_identity(root, files_read)
        if html_title or (root / "index.html").is_file():
            visual_identity.strongest_visual = "Live web interface and user flow"
        elif any("uagents" in s.lower() for s in stack):
            visual_identity.strongest_visual = "ASI:One agent chat, Benchmark reports, and Scout budget pick"

        corpus = "\n".join([readme_text, contract_text, " ".join(stack)]).lower()
        sponsors = [label for key, label in SPONSOR_KEYWORDS.items() if key in corpus]
        sponsors = list(dict.fromkeys(sponsors))
        if "Fetch.ai uAgents" in sponsors and "Fetch.ai" in sponsors:
            sponsors.remove("Fetch.ai")

        credits = _extract_credits(root, files_read)
        hook_claim = claims[0] if claims else summary
        rubric = {
            "1_what_is_the_app": summary,
            "2_strongest_claim": hook_claim,
            "3_visual_hook": visual_identity.strongest_visual,
            "4_actual_ui_or_flow": f"{flow.entry} -> {flow.action} -> {flow.result}",
            "5_shortest_video": "20s (4 scenes x 5s) with crisp HTML UI cards and Runware voiceover.",
            "6_tone_fit": "polished — concrete product proof over marketing hype.",
            "7_audio_direction": "Runware TTS voiceover at <=150 WPM (-14 LUFS) with burned-in captions.",
            "8_share_caption": f"{project_name}: {tagline}",
            "9_user_flow": f"Entry: {flow.entry} | Action: {flow.action} | Result: {flow.result}",
        }

        return ProjectBrief(
            name=project_name,
            source=display_source,
            repo_url=repo_url,
            tagline=tagline,
            summary=summary,
            problem=problem,
            solution=solution,
            claims=claims[:6],
            features=features[:8],
            components=components,
            evidence_lines=evidence_lines[:5],
            user_flow=flow,
            tech_stack=list(dict.fromkeys(stack))[:12],
            sponsors=sponsors,
            visual_identity=visual_identity,
            rubric=rubric,
            assets=assets,
            files_read=list(dict.fromkeys(files_read)),
            credits=credits,
        )
