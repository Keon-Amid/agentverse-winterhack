"""Natural-language request parser and chat handler for the Director agent."""

from __future__ import annotations

import re
from dataclasses import dataclass

from agents.director.inspect_repo import InspectionError, inspect_codebase
from agents.director.runware_video import (
    DEFAULT_VIDEO_MODEL,
    RunwareGenerationError,
    generate_demo_video,
)
from agents.director.storyboard import (
    ASPECT_DIMENSIONS,
    TONE_PRESETS,
    build_storyboard,
    validate_storyboard,
)

GITHUB_IN_TEXT = re.compile(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/tree/[A-Za-z0-9_./-]+)?")
DURATION_RE = re.compile(r"\b(\d{1,3})\s*(?:s|sec|secs|second|seconds)\b", re.IGNORECASE)

HELP_TEXT = (
    "Hi, I'm Director. Give me a public GitHub repo URL (or say 'this repo') to inspect the "
    "codebase, write a paced storyboard and SRT captions, and generate demo video clips with "
    "Runware.\n"
    "Examples:\n"
    '- "Plan a 20s polished demo video for https://github.com/latent-spaces/brag"\n'
    '- "Render live a yc-parody demo video for this repo"'
)


@dataclass
class DirectorRequest:
    source: str | None
    tone: str = "default"
    aspect: str = "landscape"
    duration_s: int = 20
    live: bool = False
    voiceover: bool = False
    model: str = DEFAULT_VIDEO_MODEL


def parse_chat_request(text: str) -> DirectorRequest | None:
    """Parse a user chat message into a DirectorRequest, or None if help/vague."""
    stripped = text.strip()
    lower = stripped.lower()
    if not stripped or re.fullmatch(r"(?:hi|hello|hey|help|\?)[!. ]*", lower):
        return None

    source: str | None = None
    if match := GITHUB_IN_TEXT.search(stripped):
        source = match.group(0).rstrip(".,);")
    elif any(
        phrase in lower
        for phrase in ("this repo", "this codebase", "current repo", "local repo", "our repo")
    ):
        source = "."

    if source is None:
        return None

    tone = "default"
    for preset in TONE_PRESETS:
        if preset in lower:
            tone = preset
            break

    aspect = "landscape"
    for candidate in ASPECT_DIMENSIONS:
        if candidate in lower:
            aspect = candidate
            break

    duration_s = 20
    if dmatch := DURATION_RE.search(stripped):
        duration_s = max(15, min(40, int(dmatch.group(1))))

    dry_requested = any(w in lower for w in ("dry-run", "dry run", "plan only", "estimate"))
    live_requested = any(w in lower for w in ("render live", "generate live", "live run", "--live"))
    live = live_requested and not dry_requested
    voiceover = "no voiceover" not in lower and "no-voiceover" not in lower

    return DirectorRequest(
        source=source,
        tone=tone,
        aspect=aspect,
        duration_s=duration_s,
        live=live,
        voiceover=voiceover,
    )


async def handle_chat(text: str) -> str:
    """Handle an incoming ASI:One chat message for Director."""
    lower = text.strip().lower()
    if any(w in lower for w in ("help", "how do you work", "what do you do")):
        return HELP_TEXT

    req = parse_chat_request(text)
    if req is None:
        return (
            "Tell me which codebase to turn into a demo video — paste a public "
            "https://github.com/<owner>/<repo> URL or say 'this repo' — along with an optional "
            "tone (default, polished, yc-parody, chaotic, deadpan, cinematic, app-store)."
        )

    try:
        brief = inspect_codebase(req.source)
    except InspectionError as exc:
        return f"Could not inspect that repository: {exc}"

    storyboard = await build_storyboard(
        brief,
        tone=req.tone,
        duration_s=req.duration_s,
        aspect=req.aspect,
    )
    errors = validate_storyboard(storyboard)
    if errors:
        return "Storyboard validation failed: " + "; ".join(errors)

    try:
        result = await generate_demo_video(
            brief,
            storyboard,
            model=req.model,
            dry_run=not req.live,
            with_voiceover=req.voiceover,
        )
    except RunwareGenerationError as exc:
        return f"Runware generation failed: {exc}"

    scene_lines = [
        f"{i}. [{s.type}] {s.id} ({s.duration_s}s) — {s.narration}"
        for i, s in enumerate(storyboard.scenes, start=1)
    ]
    cost_line = (
        f"Actual Runware cost: ${result.actual_cost_usd:.4f}"
        if result.actual_cost_usd is not None
        else f"Estimated Runware cost (dry-run): ~${result.estimated_cost_usd:.2f}"
    )
    status_note = (
        f"Rendered video: {result.video_path}"
        if result.status == "ready" and result.video_path
        else (
            "Dry-run plan ready (no Runware credits spent). "
            "Reply with 'render live' and the repo URL to generate MP4 clips."
        )
    )
    return "\n".join(
        [
            f"**{brief.name}** — {storyboard.tone} ({result.total_duration_s}s, {storyboard.aspect})",
            f"Hook: {storyboard.scenes[0].on_screen_text}",
            f"Flow: {brief.user_flow.entry} -> {brief.user_flow.action} -> {brief.user_flow.result}",
            "",
            "Scenes:",
            *scene_lines,
            "",
            f"Artifacts: `{result.plan_path}`, `{result.captions_srt_path}`, `{result.manifest_path}`",
            cost_line,
            status_note,
        ]
    )
