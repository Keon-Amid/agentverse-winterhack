"""Storyboard planner, validator, and SRT caption generator.

Combines creative laws and tone presets from latent-spaces/brag with the
scene vocabulary, 150 WPM pacing math, and anti-waffle validation from
alistaircllark/hackathon-workflow/tools/demo-video.

Runware visual prompts are strictly text-free atmospheric backgrounds so all
letters, numbers, UI cards, and evidence tables are rendered deterministically
without diffusion distortion.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field

import aiohttp

from agents.director.inspect_repo import ProjectBrief, redact_secrets

ASI_ONE_URL = "https://api.asi1.ai/v1/chat/completions"
ASI_ONE_MODEL = "asi1"

SCENE_TYPES = ("HookCard", "AppShowcase", "FeatureCallout", "StatBanner", "OutroCTA")
ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "landscape": (1280, 720),
    "vertical": (720, 1280),
    "square": (1080, 1080),
}
TONE_PRESETS: dict[str, dict[str, str]] = {
    "default": {
        "energy": "Playful, clean, direct.",
        "bg": "Smooth dark slate ambient motion with soft cyan and indigo light ribbons, gentle parallax drift, minimal studio mood",
    },
    "polished": {
        "energy": "Serious, restrained, high-trust.",
        "bg": "Minimalist deep obsidian studio backdrop with subtle volumetric teal and cobalt light sweep, slow camera glide, soft bokeh",
    },
    "yc-parody": {
        "energy": "Deadpan startup pitch played straight.",
        "bg": "Crisp dark graphite architectural light rays, steady geometric gradient shift, clean editorial minimalism",
    },
    "chaotic": {
        "energy": "Fast, loud, urgent.",
        "bg": "Dynamic electric cyan and magenta light trails sweeping across dark space, energetic kinetic motion blur",
    },
    "deadpan": {
        "energy": "Calm, dry, understated.",
        "bg": "Near-still charcoal atmospheric gradient with faint slow-moving mist and single soft rim light",
    },
    "cinematic": {
        "energy": "Trailer-scale, declarative.",
        "bg": "Dramatic wide dark horizon with glowing cyan aurora light beams, slow sweeping camera push, rich contrast",
    },
    "app-store": {
        "energy": "Smooth, feature-card clean.",
        "bg": "Silky midnight blue glassmorphism light waves, soft specular highlights, smooth floating depth",
    },
}

NEGATIVE_PROMPT = (
    "text, letters, words, numbers, digits, typography, font, UI, interface, screen, "
    "laptop, monitor, phone, keyboard, logo, watermark, signature, gibberish, distorted"
)

BANNED_WAFFLE = (
    "hey everyone",
    "hi everyone",
    "hello everyone",
    "welcome to our demo",
    "in today's fast-paced world",
    "streamline your workflow",
    "revolutionize your",
    "game-changer",
    "next-generation platform",
)

WORD_RE = re.compile(r"\w+(?:['’-]\w+)*")
MS_PER_WORD = 400  # 150 WPM (demo-video validate_script.py)
MAX_SCENE_MS = 18_000
MAX_HOOK_MS = 10_000
MAX_HOOK_WORDS = 25
MAX_BEFORE_APP_MS = 20_000
SPEECH_BUDGET_RATIO = 0.85


@dataclass
class Scene:
    id: str
    type: str
    duration_ms: int
    narration: str
    visual_prompt: str
    on_screen_text: str
    negative_prompt: str = NEGATIVE_PROMPT
    shot_id: str | None = None
    sequential_note: str = "none"
    props: dict[str, object] = field(default_factory=dict)

    @property
    def duration_s(self) -> int:
        return max(1, round(self.duration_ms / 1000))


@dataclass
class Storyboard:
    project_name: str
    tone: str
    creative_direction: str
    aspect: str
    width: int
    height: int
    share_copy: str
    scenes: list[Scene]

    @property
    def total_duration_ms(self) -> int:
        return sum(s.duration_ms for s in self.scenes)

    @property
    def total_words(self) -> int:
        return sum(len(WORD_RE.findall(s.narration)) for s in self.scenes)

    def to_timeline_dict(self) -> dict:
        """Return a demo-video compatible timeline.json dictionary."""
        items = []
        for scene in self.scenes:
            entry: dict[str, object] = {
                "id": scene.id,
                "type": scene.type,
                "durationMs": scene.duration_ms,
                "narration": scene.narration,
                "props": scene.props,
            }
            if scene.shot_id:
                entry["shotId"] = scene.shot_id
            items.append(entry)
        return {"scenes": items}

    def to_dict(self) -> dict:
        return {
            "project_name": self.project_name,
            "tone": self.tone,
            "creative_direction": self.creative_direction,
            "aspect": self.aspect,
            "width": self.width,
            "height": self.height,
            "total_duration_ms": self.total_duration_ms,
            "total_words": self.total_words,
            "share_copy": self.share_copy,
            "scenes": [asdict(s) for s in self.scenes],
        }


def _normalize_phrase(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower().replace("’", "").replace("'", "")))


def _word_count(text: str) -> int:
    return len(WORD_RE.findall(text))


def _trim_complete(text: str, max_words: int) -> str:
    """Trim to complete sentences or clauses within max_words without mid-thought cutoffs."""
    cleaned = " ".join(text.split())
    if _word_count(cleaned) <= max_words:
        return cleaned if cleaned.endswith((".", "!", "?")) else f"{cleaned}."

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    kept: list[str] = []
    for sent in sentences:
        candidate = " ".join([*kept, sent])
        if _word_count(candidate) <= max_words:
            kept.append(sent)
        else:
            break
    if kept:
        return " ".join(kept)

    # Single long sentence: split at natural clause punctuation before hard-cutting.
    clauses = [c.strip() for c in re.split(r"[;:]\s+|\s+—\s+|,\s+", cleaned) if c.strip()]
    kept_clauses: list[str] = []
    for clause in clauses:
        candidate = ", ".join([*kept_clauses, clause])
        if _word_count(candidate) <= max_words:
            kept_clauses.append(clause)
        else:
            break
    if kept_clauses:
        out = ", ".join(kept_clauses).rstrip(",;:")
        return out if out.endswith((".", "!", "?")) else f"{out}."

    words: list[str] = []
    for tok in cleaned.split():
        if _word_count(" ".join([*words, tok])) > max_words:
            break
        words.append(tok)
    out = " ".join(words).rstrip(",;:")
    return out if out.endswith((".", "!", "?")) else f"{out}."


def _strip_waffle(text: str) -> str:
    cleaned = redact_secrets(text)
    for phrase in BANNED_WAFFLE:
        cleaned = re.sub(re.escape(phrase), "", cleaned, flags=re.IGNORECASE)
    return " ".join(cleaned.split())


def _scene_durations(target_duration_s: int, has_extra_highlight: bool) -> list[int]:
    """Choose 5s/8s Runware-compatible scene durations summing near target_duration_s."""
    if target_duration_s <= 16:
        return [5000, 5000, 5000]
    if target_duration_s <= 22:
        return [5000, 5000, 5000, 5000]
    if target_duration_s <= 26:
        return [5000, 8000, 8000, 5000] if not has_extra_highlight else [5000, 5000, 5000, 5000, 5000]
    return [5000, 8000, 8000, 5000, 5000]


def _broll_prompt(tone: str, motion_cue: str) -> str:
    """Build a strictly text-free Runware background prompt (zero words, UI, or hex codes)."""
    bg_desc = TONE_PRESETS.get(tone, TONE_PRESETS["default"])["bg"]
    return (
        f"{bg_desc}. {motion_cue}. "
        "Abstract atmospheric background only, no text, no letters, no numbers, "
        "no screens, no monitors, no logos, no watermarks."
    )


def _short_label(text: str, max_words: int = 8) -> str:
    cleaned = _strip_waffle(text).rstrip(".!?")
    tokens = cleaned.split()
    if len(tokens) <= max_words:
        return cleaned
    return " ".join(tokens[:max_words]).rstrip(",;:")


def build_deterministic_storyboard(
    brief: ProjectBrief,
    *,
    tone: str = "default",
    duration_s: int = 20,
    aspect: str = "landscape",
    creative_direction: str | None = None,
) -> Storyboard:
    """Build a validated storyboard with crisp overlay cards and text-free B-roll prompts."""
    tone_key = tone if tone in TONE_PRESETS else "default"
    direction = creative_direction or f"{tone_key} — {TONE_PRESETS[tone_key]['energy']}"
    width, height = ASPECT_DIMENSIONS.get(aspect, ASPECT_DIMENSIONS["landscape"])

    extra_highlight = duration_s >= 24
    durations = _scene_durations(duration_s, extra_highlight)

    def word_cap(ms: int) -> int:
        return max(5, int((ms * SPEECH_BUDGET_RATIO) // MS_PER_WORD))

    problem_clean = _strip_waffle(brief.problem)
    solution_clean = _strip_waffle(brief.solution)
    is_agentverse_project = any("uagents" in t.lower() for t in brief.tech_stack) and bool(
        brief.components
    )

    if is_agentverse_project and len(brief.components) >= 2:
        hook_headline = "Hire verified agents, not guesswork"
        hook_subhead = _trim_complete(problem_clean, 16)
        hook_narration = _trim_complete(
            "Listings only show claims and prices. Here is how you verify before hiring.",
            min(14, word_cap(durations[0])),
        )
        flow_title = "Live ASI:One Verification Flow"
        flow_narration = _trim_complete(
            "Benchmark tests agents on the same job and catches privacy leaks.",
            word_cap(durations[1]),
        )
        proof_title = "Budget & Privacy Filter"
        proof_narration = _trim_complete(
            "Scout picks the cheapest verified fit, and flips when your budget drops.",
            word_cap(durations[2]),
        )
    else:
        hook_headline = _short_label(brief.tagline, 7) or brief.name
        hook_subhead = _trim_complete(solution_clean, 16)
        hook_narration = _trim_complete(
            f"{brief.name}. {solution_clean}",
            min(12, word_cap(durations[0])),
        )
        flow_title = f"{brief.name} In Action"
        flow_narration = _trim_complete(
            f"{brief.user_flow.entry} {brief.user_flow.action}",
            word_cap(durations[1]),
        )
        proof_title = "Verified Outcome"
        proof_narration = _trim_complete(
            brief.user_flow.result,
            word_cap(durations[2]),
        )

    sponsors_list = (brief.sponsors or brief.tech_stack)[:4] or ["Verified"]
    outro_narration = _trim_complete(
        f"{brief.name}. Built with {', '.join(sponsors_list[:3])}. Open the repo to run it.",
        word_cap(durations[-1]),
    )

    showcase_rows = brief.evidence_lines[:3] or [
        f"1. {brief.user_flow.entry}",
        f"2. {brief.user_flow.action}",
        f"3. {brief.user_flow.result}",
    ]
    component_rows = brief.components[:3] or brief.features[:3] or [brief.summary]

    scenes = [
        Scene(
            id="hook",
            type="HookCard",
            duration_ms=durations[0],
            narration=hook_narration,
            on_screen_text=hook_headline,
            sequential_note="Headline enters cleanly and holds settled for full reading time.",
            visual_prompt=_broll_prompt(
                tone_key, "Slow upward light reveal in dark obsidian space"
            ),
            props={
                "badge": brief.name,
                "headline": hook_headline,
                "subhead": hook_subhead,
            },
        ),
        Scene(
            id="show_flow",
            type="AppShowcase",
            duration_ms=durations[1],
            shot_id="live-flow",
            narration=flow_narration,
            on_screen_text=flow_title,
            sequential_note="Live request card and step-by-step verification rows highlight sequentially.",
            visual_prompt=_broll_prompt(
                tone_key, "Smooth horizontal glass light wave drifting across dark background"
            ),
            props={
                "kicker": "Working Flow",
                "title": flow_title,
                "prompt": brief.user_flow.entry,
                "rows": showcase_rows,
                "maxZoom": 1.15,
                "holdMs": 1200,
            },
        ),
        Scene(
            id="proof",
            type="FeatureCallout" if len(durations) == 4 else "AppShowcase",
            duration_ms=durations[2],
            shot_id=None if len(durations) == 4 else "measured-result",
            narration=proof_narration,
            on_screen_text=proof_title,
            sequential_note="Architecture components and verified outcomes appear cleanly.",
            visual_prompt=_broll_prompt(
                tone_key, "Subtle radial teal glow pulsing gently in dark minimalist depth"
            ),
            props={
                "kicker": "Verified Architecture",
                "title": proof_title,
                "description": brief.user_flow.result,
                "rows": component_rows,
                "pills": sponsors_list,
            },
        ),
    ]

    if len(durations) == 5:
        stack_narration = _trim_complete(
            f"Powered by {', '.join(sponsors_list[:3])}. Every run is reproducible.",
            word_cap(durations[3]),
        )
        scenes.append(
            Scene(
                id="stack",
                type="FeatureCallout",
                duration_ms=durations[3],
                narration=stack_narration,
                on_screen_text=" / ".join(sponsors_list[:3]),
                sequential_note="Sponsor and stack pills land with crisp contrast.",
                visual_prompt=_broll_prompt(
                    tone_key, "Soft diagonal prism beam moving across dark slate"
                ),
                props={
                    "kicker": "Stack",
                    "title": "Reproducible Pipeline",
                    "description": brief.tagline,
                    "rows": brief.credits[:3] or component_rows[:2],
                    "pills": sponsors_list,
                },
            )
        )

    scenes.append(
        Scene(
            id="outro",
            type="OutroCTA",
            duration_ms=durations[-1],
            narration=outro_narration,
            on_screen_text=brief.name,
            sequential_note="Closing card holds settled with repo URL and credits.",
            visual_prompt=_broll_prompt(
                tone_key, "Calm wide vignette fading softly into deep midnight background"
            ),
            props={
                "projectName": brief.name,
                "repoUrl": brief.repo_url,
                "tagline": _trim_complete(brief.tagline, 12),
                "pills": sponsors_list,
            },
        )
    )

    share_copy = redact_secrets(
        brief.rubric.get("8_share_caption") or f"{brief.name}: {brief.tagline}"
    )
    return Storyboard(
        project_name=brief.name,
        tone=tone_key,
        creative_direction=direction,
        aspect=aspect,
        width=width,
        height=height,
        share_copy=share_copy,
        scenes=scenes,
    )


async def _enhance_with_asi_one(
    brief: ProjectBrief,
    base: Storyboard,
    api_key: str,
) -> Storyboard | None:
    """Optionally refine narration and overlay titles via ASI:One while keeping B-roll text-free."""
    system_prompt = (
        "You are a technical video director. Rewrite the provided demo storyboard JSON to be sharp, "
        "specific to what the codebase actually builds, and free of marketing waffle. Rules: "
        "(1) Keep the exact scene count, ids, types, and duration_ms. "
        "(2) HookCard narration <= 18 words. "
        "(3) Total narration words across all scenes <= "
        f"{int((base.total_duration_ms * SPEECH_BUDGET_RATIO) // MS_PER_WORD)}. "
        "(4) Never use banned phrases ('hey everyone', 'welcome to our demo', "
        "'streamline your workflow'). "
        "(5) Write COMPLETE spoken sentences for narration, and short 3-7 word labels for "
        "on_screen_text. Keep visual_prompt purely abstract lighting/motion with NO text, NO hex "
        "codes, NO screens, NO monitors. "
        "Return ONLY valid JSON with key 'scenes' (id, narration, on_screen_text, visual_prompt) "
        "and 'share_copy'."
    )
    user_payload = {
        "project": {
            "name": brief.name,
            "problem": brief.problem,
            "solution": brief.solution,
            "components": brief.components,
            "evidence": brief.evidence_lines,
            "user_flow": asdict(brief.user_flow),
            "sponsors": brief.sponsors,
        },
        "tone": base.tone,
        "scenes": [
            {
                "id": s.id,
                "type": s.type,
                "duration_ms": s.duration_ms,
                "narration": s.narration,
                "on_screen_text": s.on_screen_text,
                "visual_prompt": s.visual_prompt,
            }
            for s in base.scenes
        ],
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body = {
        "model": ASI_ONE_MODEL,
        "temperature": 0.3,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload)},
        ],
    }
    try:
        async with (
            aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session,
            session.post(ASI_ONE_URL, headers=headers, json=body) as resp,
        ):
            if resp.status != 200:
                return None
            data = await resp.json()
        raw = data["choices"][0]["message"]["content"]
        parsed = json.loads(raw)
    except (aiohttp.ClientError, TimeoutError, KeyError, IndexError, TypeError, ValueError):
        return None

    updates = {
        item["id"]: item
        for item in parsed.get("scenes", [])
        if isinstance(item, dict) and "id" in item
    }
    new_scenes = []
    for scene in base.scenes:
        upd = updates.get(scene.id)
        if not upd:
            return None
        new_scenes.append(
            Scene(
                id=scene.id,
                type=scene.type,
                duration_ms=scene.duration_ms,
                narration=_strip_waffle(str(upd.get("narration") or scene.narration)),
                visual_prompt=_scrub_prompt(
                    str(upd.get("visual_prompt") or scene.visual_prompt), scene.visual_prompt
                ),
                on_screen_text=_strip_waffle(str(upd.get("on_screen_text") or scene.on_screen_text)),
                negative_prompt=scene.negative_prompt,
                shot_id=scene.shot_id,
                sequential_note=scene.sequential_note,
                props=scene.props,
            )
        )
    candidate = Storyboard(
        project_name=base.project_name,
        tone=base.tone,
        creative_direction=base.creative_direction,
        aspect=base.aspect,
        width=base.width,
        height=base.height,
        share_copy=_strip_waffle(str(parsed.get("share_copy") or base.share_copy)),
        scenes=new_scenes,
    )
    if validate_storyboard(candidate):
        return None
    return candidate


def _scrub_prompt(prompt: str, fallback: str) -> str:
    """Keep Runware B-roll prompts free of hex codes or UI text requests."""
    if re.search(r"#[0-9a-fA-F]{3,8}", prompt):
        return fallback
    return redact_secrets(prompt)


async def build_storyboard(
    brief: ProjectBrief,
    *,
    tone: str = "default",
    duration_s: int = 20,
    aspect: str = "landscape",
    creative_direction: str | None = None,
    use_llm: bool = True,
) -> Storyboard:
    """Create a validated storyboard, optionally refined by ASI:One."""
    base = build_deterministic_storyboard(
        brief,
        tone=tone,
        duration_s=duration_s,
        aspect=aspect,
        creative_direction=creative_direction,
    )
    api_key = os.environ.get("ASI_ONE_API_KEY", "").strip()
    if use_llm and api_key:
        enhanced = await _enhance_with_asi_one(brief, base, api_key)
        if enhanced is not None:
            return enhanced
    return base


def validate_storyboard(sb: Storyboard) -> list[str]:
    """Validate storyboard pacing, framing, hook gate, B-roll hygiene, and banned waffle."""
    errors: list[str] = []
    if not sb.scenes:
        return ["storyboard must contain at least one scene"]

    seen_ids: set[str] = set()
    for idx, scene in enumerate(sb.scenes):
        if scene.id in seen_ids:
            errors.append(f"duplicate scene id: {scene.id}")
        seen_ids.add(scene.id)
        if scene.type not in SCENE_TYPES:
            errors.append(f"scene {scene.id}: invalid type {scene.type}")
        if scene.duration_ms <= 0 or scene.duration_ms > MAX_SCENE_MS:
            errors.append(f"scene {scene.id}: duration_ms must be 1..{MAX_SCENE_MS}")
        if not scene.narration.strip():
            errors.append(f"scene {scene.id}: narration must be non-empty")
        if not scene.visual_prompt.strip():
            errors.append(f"scene {scene.id}: visual_prompt must be non-empty")
        if re.search(r"#[0-9a-fA-F]{3,8}", scene.visual_prompt):
            errors.append(f"scene {scene.id}: visual_prompt must not contain hex color codes")
        if idx == 0:
            if scene.type != "HookCard" or scene.duration_ms > MAX_HOOK_MS:
                errors.append("first scene must be a HookCard finishing within 10s")
            if len(WORD_RE.findall(scene.narration)) > MAX_HOOK_WORDS:
                errors.append("opening HookCard narration must be 25 words or fewer")

    before_app_ms = 0
    found_app = False
    for scene in sb.scenes:
        if scene.type == "AppShowcase":
            found_app = True
            break
        before_app_ms += scene.duration_ms
    if not found_app or before_app_ms > MAX_BEFORE_APP_MS:
        errors.append("must show working product in AppShowcase by 20s")

    budget_ms = sb.total_duration_ms * SPEECH_BUDGET_RATIO
    if sb.total_words * MS_PER_WORD > budget_ms:
        max_words = int(budget_ms // MS_PER_WORD)
        errors.append(
            f"{sb.total_words} words at 150 WPM exceeds 85% pacing target ({max_words} words)"
        )

    combined = _normalize_phrase(
        " ".join(f"{s.narration} {s.on_screen_text}" for s in sb.scenes)
    )
    padded = f" {combined} "
    for phrase in BANNED_WAFFLE:
        if f" {_normalize_phrase(phrase)} " in padded:
            errors.append(f"remove banned waffle phrase: {phrase!r}")

    return errors


def _format_srt_timestamp(ms: int) -> str:
    hours, rem = divmod(max(0, ms), 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _split_caption_chunks(text: str, max_words: int = 8) -> list[str]:
    words = text.split()
    if not words:
        return []
    return [" ".join(words[i : i + max_words]) for i in range(0, len(words), max_words)]


def render_srt(sb: Storyboard) -> str:
    """Render an SRT subtitle file aligned to scene durations and word counts."""
    blocks: list[str] = []
    cursor_ms = 0
    cue_index = 1
    for scene in sb.scenes:
        chunks = _split_caption_chunks(scene.narration)
        if not chunks:
            cursor_ms += scene.duration_ms
            continue
        total_words = sum(len(c.split()) for c in chunks)
        scene_end = cursor_ms + scene.duration_ms
        chunk_start = cursor_ms
        for i, chunk in enumerate(chunks):
            if i == len(chunks) - 1:
                chunk_end = scene_end
            else:
                share = len(chunk.split()) / max(1, total_words)
                chunk_end = min(scene_end, chunk_start + max(400, round(scene.duration_ms * share)))
            blocks.append(
                f"{cue_index}\n"
                f"{_format_srt_timestamp(chunk_start)} --> {_format_srt_timestamp(chunk_end)}\n"
                f"{chunk}\n"
            )
            cue_index += 1
            chunk_start = chunk_end
        cursor_ms = scene_end
    return "\n".join(blocks).rstrip() + "\n"


def render_plan_markdown(brief: ProjectBrief, sb: Storyboard) -> str:
    """Render a brag-style plan.md document with the 9-question rubric and storyboard."""
    vi = brief.visual_identity
    lines = [
        f"# Demo Video Plan: {brief.name}",
        "",
        "## 9-Question Inspection Rubric",
        f"1. **What is the app?** {brief.rubric.get('1_what_is_the_app', brief.summary)}",
        f"2. **Strongest claim:** {brief.rubric.get('2_strongest_claim', brief.tagline)}",
        f"3. **Visual hook:** {brief.rubric.get('3_visual_hook', vi.strongest_visual)}",
        f"4. **Actual UI / flow:** {brief.rubric.get('4_actual_ui_or_flow', '')}",
        f"5. **Shortest satisfying video:** {sb.total_duration_ms // 1000}s ({len(sb.scenes)} scenes)",
        f"6. **Tone:** `{sb.tone}` — {sb.creative_direction}",
        f"7. **Audio direction:** {brief.rubric.get('7_audio_direction', '')}",
        f"8. **Share copy:** {sb.share_copy}",
        f"9. **User flow:** {brief.rubric.get('9_user_flow', '')}",
        "",
        "## Format & Visual Identity",
        f"- **Format:** {sb.aspect} ({sb.width}x{sb.height})",
        f"- **Duration:** {sb.total_duration_ms / 1000:.0f}s · **Pacing:** {sb.total_words} words (<=150 WPM)",
        f"- **Palette:** background `{vi.background}`, text `{vi.text}`, accent `{vi.accent}`",
        f"- **Fonts:** display `{vi.display_font}`, body `{vi.body_font}`",
        "",
        "## Storyboard",
    ]
    for idx, scene in enumerate(sb.scenes, start=1):
        lines.extend(
            [
                "",
                f"### Scene {idx} — {scene.id} ({scene.type}) — {scene.duration_s}s",
                f"- **On-screen headline:** {scene.on_screen_text}",
                f"- **Narration:** {scene.narration}",
                f"- **Motion / layout:** {scene.sequential_note}",
                f"- **Runware B-roll prompt (text-free):** {scene.visual_prompt}",
            ]
        )
    if brief.credits:
        lines.extend(["", "## Credits (BOUGHT.md)", *[f"- {c}" for c in brief.credits]])
    return "\n".join(lines) + "\n"
