"""Runware B-roll + TTS generation, deterministic HTML overlay compositing, and FFmpeg assembly."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiohttp
from runware import Runware

from agents.director.compositor import render_overlay_png
from agents.director.inspect_repo import ProjectBrief, redact_secrets
from agents.director.storyboard import (
    Scene,
    Storyboard,
    render_plan_markdown,
    render_srt,
)

DEFAULT_VIDEO_MODEL = "pixverse:1@5-fast"
DEFAULT_TTS_MODEL = "fishaudio:s2.1@pro"
OUT_ROOT = Path("out/director")

# Rough per-second guidance for dry-run estimation only; live runs read `cost` from Runware.
ESTIMATED_USD_PER_SEC: dict[str, float] = {
    "pixverse:1@5-fast": 0.025,
    "pixverse:1@6": 0.06,
    "alibaba:wan@3.0": 0.06,
    "google:3@3": 0.15,
}


class RunwareGenerationError(RuntimeError):
    """Raised when Runware video generation fails."""


@dataclass
class ClipArtifact:
    scene_id: str
    duration_s: int
    model: str
    video_url: str | None = None
    local_path: str | None = None
    overlay_path: str | None = None
    audio_path: str | None = None
    cost: float | None = None
    task_uuid: str | None = None


@dataclass
class GenerationResult:
    run_id: str
    output_dir: str
    status: str  # "planned" | "ready" | "failed"
    dry_run: bool
    model: str
    total_duration_s: int
    estimated_cost_usd: float
    actual_cost_usd: float | None
    plan_path: str
    timeline_path: str
    captions_srt_path: str
    share_copy_path: str
    manifest_path: str
    video_path: str | None = None
    poster_path: str | None = None
    clips: list[ClipArtifact] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


RunTask = Callable[[dict[str, Any]], Awaitable[list[dict[str, Any]]]]
DownloadFile = Callable[[str, Path], Awaitable[None]]


def _slugify(name: str) -> str:
    slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in name).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug[:36] or "project"


def _snap_duration(model: str, duration_s: int) -> int:
    if model.startswith("pixverse:1@5"):
        return 8 if duration_s >= 7 else 5
    if model == "google:3@3":
        if duration_s <= 4:
            return 4
        return 8 if duration_s >= 7 else 6
    return max(5, min(10, duration_s))


def build_video_payload(scene: Scene, storyboard: Storyboard, model: str) -> dict[str, Any]:
    """Build a schema-valid Runware videoInference request dictionary (strictly text-free)."""
    duration = _snap_duration(model, scene.duration_s)
    payload: dict[str, Any] = {
        "taskType": "videoInference",
        "model": model,
        "positivePrompt": scene.visual_prompt[:1800],
        "duration": duration,
        "width": storyboard.width,
        "height": storyboard.height,
        "outputFormat": "MP4",
        "outputType": "URL",
        "deliveryMethod": "async",
        "includeCost": True,
    }
    if model.startswith("pixverse:") and scene.negative_prompt:
        payload["negativePrompt"] = scene.negative_prompt[:500]
    return payload


def build_tts_payload(text: str, model: str = DEFAULT_TTS_MODEL) -> dict[str, Any]:
    """Build a schema-valid Runware audioInference TTS request dictionary."""
    return {
        "taskType": "audioInference",
        "model": model,
        "speech": {"text": text[:1000]},
        "outputFormat": "MP3",
        "outputType": "URL",
        "deliveryMethod": "async",
        "includeCost": True,
    }


def estimate_cost_usd(storyboard: Storyboard, model: str) -> float:
    rate = ESTIMATED_USD_PER_SEC.get(model, 0.03)
    total_s = sum(_snap_duration(model, s.duration_s) for s in storyboard.scenes)
    return round(total_s * rate, 4)


def _sanitize_error(message: str, api_key: str | None) -> str:
    cleaned = redact_secrets(message)
    if api_key:
        cleaned = cleaned.replace(api_key, "[REDACTED_RUNWARE_KEY]")
    return cleaned


async def _download_url(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    async with (
        aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as session,
        session.get(url) as resp,
    ):
        if resp.status != 200:
            raise RunwareGenerationError(f"Download failed ({resp.status}) for {url}")
        dest.write_bytes(await resp.read())


def _compose_with_ffmpeg(
    scenes: list[Scene],
    clip_paths: list[Path],
    overlay_paths: list[Path | None],
    audio_paths: list[Path | None],
    srt_path: Path,
    out_video: Path,
    out_poster: Path,
    width: int,
    height: int,
) -> bool:
    """Composite crisp HTML PNG overlays onto Runware B-roll, mix voiceover, and extract poster."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not clip_paths:
        return False

    cmd = [ffmpeg, "-y"]
    filter_parts: list[str] = []
    concat_video_inputs: list[str] = []
    concat_audio_inputs: list[str] = []
    has_any_audio = any(a is not None and a.is_file() for a in audio_paths)
    input_idx = 0

    for idx, (scene, clip) in enumerate(zip(scenes, clip_paths, strict=True)):
        dur_s = scene.duration_s
        v_in = input_idx
        cmd.extend(["-i", str(clip)])
        input_idx += 1

        overlay = overlay_paths[idx] if idx < len(overlay_paths) else None
        if overlay is not None and overlay.is_file():
            ov_in = input_idx
            cmd.extend(["-loop", "1", "-t", str(dur_s), "-i", str(overlay)])
            input_idx += 1
            filter_parts.append(
                f"[{v_in}:v]fps=30,scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,trim=0:{dur_s},"
                f"setpts=PTS-STARTPTS,format=rgba[bg{idx}];"
                f"[{ov_in}:v]format=rgba,fade=t=in:st=0:d=0.25:alpha=1[ov{idx}];"
                f"[bg{idx}][ov{idx}]overlay=0:0:shortest=1,format=yuv420p[v{idx}]"
            )
        else:
            filter_parts.append(
                f"[{v_in}:v]fps=30,scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,trim=0:{dur_s},"
                f"setpts=PTS-STARTPTS,format=yuv420p[v{idx}]"
            )
        concat_video_inputs.append(f"[v{idx}]")

        if has_any_audio:
            audio = audio_paths[idx] if idx < len(audio_paths) else None
            if audio is not None and audio.is_file():
                a_in = input_idx
                cmd.extend(["-i", str(audio)])
                input_idx += 1
                filter_parts.append(
                    f"[{a_in}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                    f"loudnorm=I=-14:TP=-1.5:LRA=11,apad=whole_dur={dur_s},"
                    f"atrim=0:{dur_s},asetpts=PTS-STARTPTS[a{idx}]"
                )
            else:
                filter_parts.append(
                    f"anullsrc=r=44100:cl=stereo,atrim=0:{dur_s},asetpts=PTS-STARTPTS[a{idx}]"
                )
            concat_audio_inputs.append(f"[a{idx}]")

    n = len(clip_paths)
    if has_any_audio:
        interleaved = "".join(
            f"{concat_video_inputs[i]}{concat_audio_inputs[i]}" for i in range(n)
        )
        filter_parts.append(f"{interleaved}concat=n={n}:v=1:a=1[vout][aout]")
    else:
        filter_parts.append(f"{''.join(concat_video_inputs)}concat=n={n}:v=1:a=0[vout]")

    stitched_raw = out_video.parent / "stitched_raw.mp4"
    cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[vout]"])
    if has_any_audio:
        cmd.extend(["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"])
    cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-movflags", "+faststart", str(stitched_raw)])

    proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=240)
    if proc.returncode != 0 or not stitched_raw.is_file():
        return False

    if srt_path.is_file():
        mux_cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(stitched_raw),
            "-i",
            str(srt_path),
            "-map",
            "0:v:0",
        ]
        if has_any_audio:
            mux_cmd.extend(["-map", "0:a:0", "-c:a", "copy"])
        mux_cmd.extend(["-map", "1:s:0", "-c:v", "copy", "-c:s", "mov_text", "-movflags", "+faststart", str(out_video)])
        mux = subprocess.run(mux_cmd, check=False, capture_output=True, text=True, timeout=120)
        if mux.returncode == 0 and out_video.is_file():
            stitched_raw.unlink(missing_ok=True)
        else:
            stitched_raw.replace(out_video)
    else:
        stitched_raw.replace(out_video)

    # Pull settled frame at 2.0s for a readable poster thumbnail.
    poster_cmd = [
        ffmpeg,
        "-y",
        "-ss",
        "00:00:02",
        "-i",
        str(out_video),
        "-frames:v",
        "1",
        str(out_poster),
    ]
    subprocess.run(poster_cmd, check=False, capture_output=True, text=True, timeout=30)
    return out_video.is_file()


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


async def generate_demo_video(
    brief: ProjectBrief,
    storyboard: Storyboard,
    *,
    model: str = DEFAULT_VIDEO_MODEL,
    dry_run: bool = True,
    with_voiceover: bool = True,
    out_root: Path = OUT_ROOT,
    run_task: RunTask | None = None,
    download_file: DownloadFile | None = None,
) -> GenerationResult:
    """Write plan/captions/overlays and optionally generate Runware video + TTS clips."""
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run_id = f"{_slugify(brief.name)}-{stamp}"
    out_dir = out_root / run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    plan_path = out_dir / "plan.md"
    storyboard_path = out_dir / "storyboard.json"
    timeline_path = out_dir / "timeline.json"
    srt_path = out_dir / "captions.srt"
    share_path = out_dir / "share-copy.txt"
    manifest_path = out_dir / "manifest.json"

    plan_path.write_text(render_plan_markdown(brief, storyboard), encoding="utf-8")
    _write_json(storyboard_path, storyboard.to_dict())
    _write_json(timeline_path, storyboard.to_timeline_dict())
    srt_path.write_text(render_srt(storyboard), encoding="utf-8")
    share_path.write_text(storyboard.share_copy + "\n", encoding="utf-8")

    payloads = [(scene, build_video_payload(scene, storyboard, model)) for scene in storyboard.scenes]
    est_cost = estimate_cost_usd(storyboard, model)
    total_s = sum(p["duration"] for _, p in payloads)

    overlay_paths: list[Path | None] = []
    for scene in storyboard.scenes:
        ov_png = out_dir / "overlays" / f"{scene.id}.png"
        rendered = await asyncio.to_thread(render_overlay_png, scene, brief, storyboard, ov_png)
        overlay_paths.append(rendered)

    if dry_run:
        clips = [
            ClipArtifact(
                scene_id=scene.id,
                duration_s=payload["duration"],
                model=model,
                overlay_path=str(ov) if ov else None,
            )
            for (scene, payload), ov in zip(payloads, overlay_paths, strict=True)
        ]
        result = GenerationResult(
            run_id=run_id,
            output_dir=str(out_dir),
            status="planned",
            dry_run=True,
            model=model,
            total_duration_s=total_s,
            estimated_cost_usd=est_cost,
            actual_cost_usd=None,
            plan_path=str(plan_path),
            timeline_path=str(timeline_path),
            captions_srt_path=str(srt_path),
            share_copy_path=str(share_path),
            manifest_path=str(manifest_path),
            clips=clips,
        )
        _write_json(
            manifest_path,
            {**result.to_dict(), "runware_requests": [payload for _, payload in payloads]},
        )
        return result

    api_key = os.environ.get("RUNWARE_API_KEY", "").strip()
    if run_task is None and not api_key:
        raise RunwareGenerationError(
            "RUNWARE_API_KEY is missing. Add it to .env or run with --dry-run."
        )

    downloader = download_file or _download_url
    clips: list[ClipArtifact] = []
    local_clip_paths: list[Path] = []
    local_audio_paths: list[Path | None] = []
    total_cost = 0.0
    has_cost = False

    async def process_scene(
        runner: RunTask, scene: Scene, payload: dict[str, Any], ov: Path | None
    ) -> tuple[ClipArtifact, Path, Path | None, float | None]:
        video_coro = runner(payload)
        audio_coro = (
            runner(build_tts_payload(scene.narration)) if with_voiceover else asyncio.sleep(0, None)
        )
        video_items, audio_items = await asyncio.gather(video_coro, audio_coro)

        if not video_items or not video_items[0].get("videoURL"):
            raise RunwareGenerationError(f"Runware returned no videoURL for scene {scene.id}")
        v_item = video_items[0]
        clip_url = str(v_item["videoURL"])
        clip_file = out_dir / "clips" / f"{scene.id}.mp4"
        await downloader(clip_url, clip_file)

        scene_cost = 0.0
        saw_cost = False
        if isinstance(v_item.get("cost"), (int, float)):
            scene_cost += float(v_item["cost"])
            saw_cost = True

        audio_file: Path | None = None
        if with_voiceover and audio_items and audio_items[0].get("audioURL"):
            audio_file = out_dir / "clips" / f"{scene.id}.mp3"
            await downloader(str(audio_items[0]["audioURL"]), audio_file)
            if isinstance(audio_items[0].get("cost"), (int, float)):
                scene_cost += float(audio_items[0]["cost"])
                saw_cost = True

        artifact = ClipArtifact(
            scene_id=scene.id,
            duration_s=payload["duration"],
            model=model,
            video_url=clip_url,
            local_path=str(clip_file),
            overlay_path=str(ov) if ov else None,
            audio_path=str(audio_file) if audio_file else None,
            cost=round(scene_cost, 6) if saw_cost else None,
            task_uuid=v_item.get("taskUUID"),
        )
        return artifact, clip_file, audio_file, (scene_cost if saw_cost else None)

    async def execute_with_client(runner: RunTask) -> None:
        nonlocal total_cost, has_cost
        results = await asyncio.gather(
            *(
                process_scene(runner, scene, payload, ov)
                for (scene, payload), ov in zip(payloads, overlay_paths, strict=True)
            )
        )
        for artifact, clip_file, audio_file, cost in results:
            clips.append(artifact)
            local_clip_paths.append(clip_file)
            local_audio_paths.append(audio_file)
            if cost is not None:
                total_cost += cost
                has_cost = True

    try:
        if run_task is not None:
            await execute_with_client(run_task)
        else:
            async with Runware(api_key=api_key, transport="rest", validate=True) as client:
                await execute_with_client(client.run)
    except Exception as exc:
        err = _sanitize_error(str(exc), api_key)
        failed = GenerationResult(
            run_id=run_id,
            output_dir=str(out_dir),
            status="failed",
            dry_run=False,
            model=model,
            total_duration_s=total_s,
            estimated_cost_usd=est_cost,
            actual_cost_usd=round(total_cost, 6) if has_cost else None,
            plan_path=str(plan_path),
            timeline_path=str(timeline_path),
            captions_srt_path=str(srt_path),
            share_copy_path=str(share_path),
            manifest_path=str(manifest_path),
            video_path=None,
            clips=clips,
            error=err,
        )
        _write_json(manifest_path, failed.to_dict())
        raise RunwareGenerationError(err) from exc

    final_video = out_dir / "demo.mp4"
    poster_file = out_dir / "poster.jpg"
    composed = await asyncio.to_thread(
        _compose_with_ffmpeg,
        storyboard.scenes,
        local_clip_paths,
        overlay_paths,
        local_audio_paths,
        srt_path,
        final_video,
        poster_file,
        storyboard.width,
        storyboard.height,
    )
    video_output = str(final_video) if composed else (clips[0].local_path if clips else None)
    poster_output = str(poster_file) if poster_file.is_file() else None

    result = GenerationResult(
        run_id=run_id,
        output_dir=str(out_dir),
        status="ready",
        dry_run=False,
        model=model,
        total_duration_s=total_s,
        estimated_cost_usd=est_cost,
        actual_cost_usd=round(total_cost, 6) if has_cost else None,
        plan_path=str(plan_path),
        timeline_path=str(timeline_path),
        captions_srt_path=str(srt_path),
        share_copy_path=str(share_path),
        manifest_path=str(manifest_path),
        video_path=video_output,
        poster_path=poster_output,
        clips=clips,
    )
    _write_json(manifest_path, result.to_dict())
    return result
