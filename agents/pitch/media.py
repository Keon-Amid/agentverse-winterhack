"""Runs ffmpeg for Pitch Crew."""

import asyncio
import json
from pathlib import Path

TIMEOUT = 300


class MediaError(Exception):
    """ffmpeg couldn't read or write a file."""


async def run(*args: str) -> str:
    try:
        process = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as error:
        raise MediaError("ffmpeg isn't installed. On a Mac: brew install ffmpeg") from error
    try:
        out, err = await asyncio.wait_for(process.communicate(), TIMEOUT)
    except TimeoutError as error:
        raise MediaError("The video took too long to process. Try a shorter one.") from error
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise MediaError(err.decode(errors="replace").strip()[-400:])
    return out.decode()


async def video_seconds(path: Path) -> float:
    out = await run(
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(path),
    )  # fmt: skip
    info = json.loads(out)
    try:
        if not info["streams"]:
            raise KeyError("streams")
        return float(info["format"]["duration"])
    except (KeyError, ValueError) as error:
        raise MediaError("That file has no readable video.") from error


async def mix(video: Path, audio: Path, offset: float, seconds: float, srt: Path, out: Path):
    """Replace the video's sound with the take, trimmed so that it starts with the picture."""
    partial = out.with_name("partial.mp4")
    await run(
        "ffmpeg", "-nostdin", "-y", "-v", "error",
        "-i", str(video), "-i", str(audio), "-i", str(srt),
        "-filter_complex",
        f"[1:a]atrim=start={offset:.3f},asetpts=PTS-STARTPTS,"
        "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,"
        f"apad=whole_dur={seconds:.3f},atrim=end={seconds:.3f}[voice]",
        "-map", "0:v:0", "-map", "[voice]", "-map", "2:s", "-t", f"{seconds:.3f}",
        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", "-pix_fmt", "yuv420p", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
        # Not 192k: ffmpeg 9.1's encoder hangs on a steady mono tone at that rate.
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(partial),
    )  # fmt: skip
    partial.replace(out)
