"""Deterministic HTML/Chrome overlay renderer for zero-distortion demo video cards.

Renders crisp RGBA PNG overlays (HookCard, AppShowcase, FeatureCallout, OutroCTA)
matching the project's visual identity and real codebase evidence, so Runware only
supplies text-free motion backgrounds and TTS voiceover.
"""

from __future__ import annotations

import html
import os
import shutil
import subprocess
from pathlib import Path

from agents.director.inspect_repo import ProjectBrief
from agents.director.storyboard import Scene, Storyboard

CHROME_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)


def find_browser() -> str | None:
    """Locate a Chromium/Chrome binary for headless RGBA PNG rendering."""
    for candidate in CHROME_PATHS:
        if Path(candidate).is_file():
            return candidate
    for name in ("google-chrome", "chromium", "chromium-browser"):
        if found := shutil.which(name):
            return found
    return None


def _esc(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def _badge_class(row: str) -> str:
    low = row.lower()
    if "leak" in low or "fail" in low:
        return "bad"
    if "verified" in low or "selected" in low or "passed" in low:
        return "good"
    return "neutral"


def render_scene_html(scene: Scene, brief: ProjectBrief, storyboard: Storyboard) -> str:
    """Build a standalone transparent-background HTML document for one storyboard scene."""
    vi = brief.visual_identity
    w, h = storyboard.width, storyboard.height
    props = scene.props
    scene_type = scene.type

    if scene_type == "HookCard":
        badge = _esc(props.get("badge") or brief.name)
        headline = _esc(props.get("headline") or scene.on_screen_text)
        subhead = _esc(props.get("subhead") or "")
        body = f"""
        <div class="center-wrap">
          <div class="pill">{badge}</div>
          <h1 class="hero-title">{headline}</h1>
          <p class="hero-sub">{subhead}</p>
        </div>"""
    elif scene_type == "AppShowcase":
        kicker = _esc(props.get("kicker") or "Working Flow")
        title = _esc(props.get("title") or scene.on_screen_text)
        prompt_text = _esc(props.get("prompt") or brief.user_flow.entry)
        raw_rows = props.get("rows") or []
        rows = [str(r) for r in raw_rows][:3] if isinstance(raw_rows, list) else []
        rows_html = "\n".join(
            f'<div class="row {_badge_class(r)}"><span class="dot"></span><span>{_esc(r)}</span></div>'
            for r in rows
        )
        body = f"""
        <div class="card-stage">
          <div class="top-bar">
            <span class="kicker">{kicker}</span>
            <span class="brand-tag">{_esc(brief.name)}</span>
          </div>
          <h2 class="stage-title">{title}</h2>
          <div class="prompt-box">
            <div class="prompt-label">ASI:One Request</div>
            <div class="prompt-text">{prompt_text}</div>
          </div>
          <div class="rows">{rows_html}</div>
        </div>"""
    elif scene_type == "OutroCTA":
        project_name = _esc(props.get("projectName") or brief.name)
        tagline = _esc(props.get("tagline") or brief.tagline)
        repo_url = _esc(props.get("repoUrl") or brief.repo_url)
        raw_pills = props.get("pills") or []
        pills = [str(p) for p in raw_pills][:4] if isinstance(raw_pills, list) else []
        pills_html = "".join(f'<span class="tech-pill">{_esc(p)}</span>' for p in pills)
        body = f"""
        <div class="center-wrap">
          <div class="pill">Open Source Repo</div>
          <h1 class="hero-title">{project_name}</h1>
          <p class="hero-sub">{tagline}</p>
          <div class="repo-box">{repo_url}</div>
          <div class="pill-row">{pills_html}</div>
        </div>"""
    else:  # FeatureCallout / StatBanner
        kicker = _esc(props.get("kicker") or "Verified Architecture")
        title = _esc(props.get("title") or scene.on_screen_text)
        desc = _esc(props.get("description") or "")
        raw_rows = props.get("rows") or []
        rows = [str(r) for r in raw_rows][:3] if isinstance(raw_rows, list) else []
        raw_pills = props.get("pills") or []
        pills = [str(p) for p in raw_pills][:4] if isinstance(raw_pills, list) else []
        rows_html = "\n".join(
            f'<div class="row neutral"><span class="dot"></span><span>{_esc(r)}</span></div>'
            for r in rows
        )
        pills_html = "".join(f'<span class="tech-pill">{_esc(p)}</span>' for p in pills)
        body = f"""
        <div class="card-stage">
          <div class="top-bar">
            <span class="kicker">{kicker}</span>
            <span class="brand-tag">{_esc(brief.name)}</span>
          </div>
          <h2 class="stage-title">{title}</h2>
          <p class="desc">{desc}</p>
          <div class="rows">{rows_html}</div>
          <div class="pill-row">{pills_html}</div>
        </div>"""

    caption_html = f'<div class="caption-bar">{_esc(scene.narration)}</div>'

    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {w}px;
    height: {h}px;
    overflow: hidden;
    background: transparent;
    color: {vi.text};
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .canvas {{
    width: {w}px;
    height: {h}px;
    padding: 56px 72px 96px 72px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    background: radial-gradient(circle at 50% 45%, rgba(11, 15, 25, 0.38), rgba(11, 15, 25, 0.72));
  }}
  .center-wrap {{
    max-width: 1040px;
    margin: 0 auto;
    text-align: center;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 22px;
  }}
  .pill {{
    display: inline-block;
    padding: 8px 20px;
    border-radius: 999px;
    background: rgba(56, 189, 248, 0.16);
    border: 1.5px solid {vi.accent};
    color: {vi.accent};
    font-size: 20px;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }}
  .hero-title {{
    font-size: 68px;
    line-height: 1.08;
    font-weight: 800;
    letter-spacing: -0.02em;
    text-shadow: 0 6px 28px rgba(0, 0, 0, 0.65);
  }}
  .hero-sub {{
    font-size: 28px;
    line-height: 1.38;
    color: #CBD5E1;
    max-width: 880px;
  }}
  .repo-box {{
    margin-top: 6px;
    padding: 14px 26px;
    border-radius: 14px;
    background: rgba(15, 23, 42, 0.88);
    border: 1.5px solid rgba(56, 189, 248, 0.45);
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 22px;
    color: #E2E8F0;
  }}
  .card-stage {{
    width: 100%;
    max-width: 1080px;
    margin: 0 auto;
    padding: 36px 42px;
    border-radius: 24px;
    background: rgba(11, 15, 25, 0.84);
    border: 1.5px solid rgba(148, 163, 184, 0.28);
    box-shadow: 0 28px 80px rgba(0, 0, 0, 0.55);
    display: flex;
    flex-direction: column;
    gap: 18px;
  }}
  .top-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .kicker {{
    font-size: 18px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: {vi.accent};
  }}
  .brand-tag {{
    font-size: 18px;
    font-weight: 600;
    color: #94A3B8;
  }}
  .stage-title {{
    font-size: 42px;
    line-height: 1.15;
    font-weight: 800;
    letter-spacing: -0.015em;
  }}
  .desc {{
    font-size: 23px;
    line-height: 1.35;
    color: #CBD5E1;
  }}
  .prompt-box {{
    padding: 16px 20px;
    border-radius: 14px;
    background: rgba(30, 41, 59, 0.85);
    border-left: 4px solid {vi.accent};
  }}
  .prompt-label {{
    font-size: 14px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: {vi.accent};
    margin-bottom: 6px;
  }}
  .prompt-text {{
    font-size: 21px;
    line-height: 1.35;
    color: #F1F5F9;
  }}
  .rows {{
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .row {{
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 13px 18px;
    border-radius: 12px;
    font-size: 21px;
    line-height: 1.3;
    background: rgba(30, 41, 59, 0.72);
    border: 1px solid rgba(148, 163, 184, 0.22);
  }}
  .row.good {{
    border-color: rgba(34, 197, 94, 0.55);
    background: rgba(20, 83, 45, 0.35);
  }}
  .row.bad {{
    border-color: rgba(239, 68, 68, 0.55);
    background: rgba(127, 29, 29, 0.32);
  }}
  .dot {{
    width: 11px;
    height: 11px;
    border-radius: 999px;
    flex-shrink: 0;
    background: {vi.accent};
  }}
  .row.good .dot {{ background: #22C55E; }}
  .row.bad .dot {{ background: #EF4444; }}
  .pill-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    margin-top: 4px;
  }}
  .tech-pill {{
    padding: 8px 18px;
    border-radius: 999px;
    background: {vi.accent};
    color: #0B0F19;
    font-size: 18px;
    font-weight: 700;
  }}
  .caption-bar {{
    position: fixed;
    left: 50%;
    bottom: 24px;
    transform: translateX(-50%);
    max-width: 1080px;
    padding: 10px 22px;
    border-radius: 12px;
    background: rgba(2, 6, 23, 0.86);
    border: 1px solid rgba(148, 163, 184, 0.25);
    color: #F8FAFC;
    font-size: 21px;
    line-height: 1.3;
    font-weight: 600;
    text-align: center;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.45);
  }}
</style>
</head>
<body>
  <div class="canvas">{body}</div>
  {caption_html}
</body>
</html>
"""


def render_overlay_png(
    scene: Scene,
    brief: ProjectBrief,
    storyboard: Storyboard,
    out_png: Path,
    browser: str | None = None,
) -> Path | None:
    """Render a transparent RGBA PNG overlay for one scene using headless Chrome."""
    exe = browser or find_browser()
    if not exe:
        return None
    out_png.parent.mkdir(parents=True, exist_ok=True)
    html_path = out_png.with_suffix(".html")
    html_path.write_text(render_scene_html(scene, brief, storyboard), encoding="utf-8")

    cmd = [
        exe,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--default-background-color=00000000",
        f"--window-size={storyboard.width},{storyboard.height}",
        f"--screenshot={out_png.resolve()}",
        html_path.resolve().as_uri(),
    ]
    env = {**os.environ, "CHROME_HEADLESS": "1"}
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=25, env=env)
    if proc.returncode != 0 or not out_png.is_file():
        return None
    return out_png
