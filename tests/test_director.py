"""Tests for agents.director codebase inspection, storyboard, HTML compositor, Runware, and chat."""

import asyncio
import json
import re
from pathlib import Path

import pytest

from agents.director.chat import handle_chat, parse_chat_request
from agents.director.compositor import render_scene_html
from agents.director.inspect_repo import InspectionError, inspect_codebase, parse_github_url
from agents.director.runware_video import (
    RunwareGenerationError,
    build_video_payload,
    generate_demo_video,
)
from agents.director.storyboard import (
    Scene,
    Storyboard,
    build_deterministic_storyboard,
    render_plan_markdown,
    render_srt,
    validate_storyboard,
)


def _sample_repo(tmp_path: Path) -> Path:
    (tmp_path / ".env").write_text("RUNWARE_API_KEY=rw_supersecretvalue12345\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "# Row Check\n\nCompare test inputs and outputs beside each other. "
        "Built with Fetch.ai uAgents and Runware.\n"
        "Never leak rw_inlineleaktoken12345 or xoxb-1234567890-abcdef.\n",
        encoding="utf-8",
    )
    (tmp_path / "index.html").write_text(
        "<html><head><title>Row Check</title></head>"
        "<body><h1>Instant input diffing</h1></body></html>",
        encoding="utf-8",
    )
    (tmp_path / "styles.css").write_text(
        ":root { --bg: #111827; --text: #F9FAFB; --accent: #22D3EE; font-family: 'Sora', sans-serif; }",
        encoding="utf-8",
    )
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "app.py").write_text(
        '"""Compares expected rows against live agent replies."""\n'
        'description = "Checks agent replies against expected rows."\n',
        encoding="utf-8",
    )
    (tmp_path / "examples").mkdir()
    (tmp_path / "examples" / "plan.json").write_text(
        json.dumps(
            {
                "cap": 50,
                "selected": "Studio Voice",
                "reason": "Studio Voice passed verification within cap.",
                "candidates": [{"name": "Studio Voice", "price": 18, "passed": True, "private": True}],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "logo.svg").write_text("<svg></svg>", encoding="utf-8")
    return tmp_path


def test_inspect_codebase_extracts_rubric_evidence_and_scrubs_secrets(tmp_path: Path):
    repo = _sample_repo(tmp_path)
    brief = inspect_codebase(repo)
    assert brief.name == "Row Check"
    assert brief.tagline == "Instant input diffing"
    assert brief.visual_identity.background == "#111827"
    assert brief.visual_identity.accent == "#22D3EE"
    assert brief.visual_identity.display_font == "Sora"
    assert "Fetch.ai uAgents" in brief.sponsors and "Runware" in brief.sponsors
    assert any("Studio Voice" in line for line in brief.evidence_lines)
    assert ".env" not in brief.files_read
    assert len(brief.rubric) == 9
    serialized = json.dumps(brief.to_dict())
    assert "rw_supersecretvalue12345" not in serialized
    assert "rw_inlineleaktoken12345" not in serialized
    assert "xoxb-1234567890-abcdef" not in serialized


def test_resolve_repo_rejects_bad_paths_and_non_github_urls(tmp_path: Path):
    with pytest.raises(InspectionError):
        inspect_codebase(tmp_path / "missing")
    with pytest.raises(InspectionError):
        inspect_codebase("https://example.com/owner/repo")
    assert parse_github_url("https://github.com/latent-spaces/brag/tree/main") == (
        "latent-spaces",
        "brag",
        "main",
    )


@pytest.mark.parametrize("tone", ["default", "polished", "yc-parody", "chaotic"])
@pytest.mark.parametrize("duration_s", [15, 20, 25])
def test_deterministic_storyboard_passes_validation_and_keeps_broll_text_free(
    tmp_path: Path, tone: str, duration_s: int
):
    brief = inspect_codebase(_sample_repo(tmp_path))
    sb = build_deterministic_storyboard(brief, tone=tone, duration_s=duration_s)
    assert validate_storyboard(sb) == []
    for scene in sb.scenes:
        assert not re.search(r"#[0-9a-fA-F]{3,8}", scene.visual_prompt)
        assert "no text" in scene.visual_prompt.lower()
        html_doc = render_scene_html(scene, brief, sb)
        assert "caption-bar" in html_doc
        assert brief.name in html_doc
    srt = render_srt(sb)
    assert "00:00:00,000 -->" in srt
    plan = render_plan_markdown(brief, sb)
    assert "## 9-Question Inspection Rubric" in plan


def test_validate_storyboard_catches_waffle_pacing_hex_and_missing_app():
    bad = Storyboard(
        project_name="BadApp",
        tone="default",
        creative_direction="default",
        aspect="landscape",
        width=1280,
        height=720,
        share_copy="BadApp",
        scenes=[
            Scene(
                id="intro",
                type="FeatureCallout",
                duration_ms=19000,
                narration="Hey everyone welcome to our demo " + "word " * 45,
                visual_prompt="Background #0B0F19",
                on_screen_text="Hey everyone",
            )
        ],
    )
    errors = validate_storyboard(bad)
    joined = "\n".join(errors)
    assert "duration_ms" in joined
    assert "HookCard" in joined
    assert "AppShowcase" in joined
    assert "150 WPM" in joined
    assert "waffle" in joined
    assert "hex" in joined


def test_dry_run_and_mocked_parallel_live_generation(tmp_path: Path):
    brief = inspect_codebase(_sample_repo(tmp_path))
    sb = build_deterministic_storyboard(brief, tone="polished", duration_s=20)

    dry = asyncio.run(generate_demo_video(brief, sb, dry_run=True, out_root=tmp_path / "out"))
    assert dry.status == "planned"
    assert dry.dry_run is True
    assert dry.video_path is None
    assert dry.estimated_cost_usd > 0
    assert Path(dry.captions_srt_path).is_file()
    assert Path(dry.plan_path).is_file()
    assert Path(dry.timeline_path).is_file()

    payload = build_video_payload(sb.scenes[0], sb, dry.model)
    assert payload["taskType"] == "videoInference"
    assert payload["includeCost"] is True
    assert "negativePrompt" in payload

    async def fake_run(req):
        if req["taskType"] == "audioInference":
            return [{"taskUUID": "a-1", "audioURL": "https://cdn.example/vo.mp3", "cost": 0.01}]
        return [{"taskUUID": "t-1", "videoURL": "https://cdn.example/clip.mp4", "cost": 0.12}]

    async def fake_dl(url: str, dest: Path):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"fake-media")

    live = asyncio.run(
        generate_demo_video(
            brief,
            sb,
            dry_run=False,
            with_voiceover=True,
            out_root=tmp_path / "out_live",
            run_task=fake_run,
            download_file=fake_dl,
        )
    )
    assert live.status == "ready"
    assert live.actual_cost_usd == pytest.approx(0.52)
    assert len(live.clips) == len(sb.scenes)
    assert all(c.audio_path is not None for c in live.clips)
    assert live.video_path is not None


def test_live_error_redacts_runware_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RUNWARE_API_KEY", "rw_secret_do_not_leak_999")
    brief = inspect_codebase(_sample_repo(tmp_path))
    sb = build_deterministic_storyboard(brief)

    async def failing_run(req):
        raise RuntimeError("Auth error with rw_secret_do_not_leak_999")

    with pytest.raises(RunwareGenerationError) as exc_info:
        asyncio.run(
            generate_demo_video(
                brief,
                sb,
                dry_run=False,
                with_voiceover=False,
                out_root=tmp_path / "out_err",
                run_task=failing_run,
            )
        )
    assert "rw_secret_do_not_leak_999" not in str(exc_info.value)


def test_chat_parser_and_handler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    assert parse_chat_request("hello") is None
    assert parse_chat_request("make me a cool video") is None
    req = parse_chat_request(
        "Plan a 25s yc-parody vertical video for https://github.com/latent-spaces/brag"
    )
    assert req is not None
    assert req.source == "https://github.com/latent-spaces/brag"
    assert req.tone == "yc-parody"
    assert req.aspect == "vertical"
    assert req.duration_s == 25
    assert req.live is False

    repo = _sample_repo(tmp_path)
    monkeypatch.chdir(repo)
    reply = asyncio.run(handle_chat("Plan a 20s polished demo video for this repo"))
    assert "Row Check" in reply
    assert "Dry-run plan ready" in reply
