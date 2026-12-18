import asyncio
import itertools
import shutil
import subprocess

import pytest
from aiohttp import FormData
from aiohttp.test_utils import TestClient, TestServer

from agents.pitch.studio import make_app, video_seconds
from agents.pitch.timing import time_script, to_srt

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg isn't installed")


def test_words_run_in_order_and_fit_the_video():
    lines, words = time_script("Meet Scout.\nIt finds the right agent.", 12)
    assert [w.text for w in words][:2] == ["Meet", "Scout."]
    assert all(a.end <= b.start + 0.002 for a, b in itertools.pairwise(words))
    assert words[0].start > 0 and words[-1].end < 12
    assert lines[1].start - lines[0].end > 1  # spare time is a pause, not slow words


def test_a_timestamp_pins_its_line():
    lines, _ = time_script("Hello there.\n0:08 Now watch this.", 15)
    assert lines[1].start == 8 and lines[1].text == "Now watch this."


def test_flags_a_line_that_cannot_be_said_in_time():
    lines, _ = time_script("0:00 " + "unreasonably long words " * 10 + "\n0:03 Done.", 10)
    assert lines[0].too_fast and not lines[1].too_fast


@pytest.mark.parametrize("script", ["", "0:05 Late.\n0:02 Early.", "0:30 After the end."])
def test_refuses_a_script_it_cannot_time(script):
    with pytest.raises(ValueError):
        time_script(script, 10)


def test_captions():
    _, words = time_script("0:01 One two.", 5)
    assert to_srt(words).startswith("1\n00:00:01,000 --> 00:00:0")


def media(path, *args):
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", *args, str(path)],
        check=True,
    )


@needs_ffmpeg
def test_records_and_exports_a_take_in_sync(tmp_path):
    media(tmp_path / "v.mp4", "testsrc=size=321x181:rate=10:duration=4", "-pix_fmt", "yuv444p")
    # The mic ran for 1.5 s before the video moved, then a beep starts 1 s into the video.
    media(tmp_path / "a.wav", "aevalsrc='0.5*sin(2*PI*440*t)*gte(t,2.5)':d=5")

    async def scenario():
        async with TestClient(TestServer(make_app(tmp_path / "out"))) as client:
            form = FormData({"script": "Hello from the booth."})
            form.add_field("video", (tmp_path / "v.mp4").read_bytes(), filename="v.mp4")
            made = await client.post("/api/projects", data=form)
            assert made.status == 201, await made.text()
            base = f"/api/projects/{(await made.json())['id']}"
            assert (await client.post(f"{base}/export", json={"take": 1})).status == 400
            take = await client.post(
                f"{base}/takes?offset=1.5",
                data=(tmp_path / "a.wav").read_bytes(),
                headers={"Content-Type": "audio/wav"},
            )
            assert take.status == 201, await take.text()
            done = await client.post(f"{base}/export", json={"take": 1})
            assert done.status == 200, await done.text()
            video = await client.get((await done.json())["video"])
            (tmp_path / "final.mp4").write_bytes(await video.read())
            assert (await client.get(f"/media/{base[-12:]}/project.json")).status == 404
        return await video_seconds(tmp_path / "final.mp4")

    assert asyncio.run(scenario()) == pytest.approx(4, abs=0.15)
    log = subprocess.run(
        ["ffmpeg", "-nostdin", "-i", tmp_path / "final.mp4", "-af", "silencedetect=n=-30dB:d=0.5", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    ).stderr  # fmt: skip
    beep = float(log.split("silence_end: ")[1].split()[0])
    assert beep == pytest.approx(1, abs=0.1)


@needs_ffmpeg
def test_rejects_a_file_that_is_not_a_video(tmp_path):
    async def scenario():
        async with TestClient(TestServer(make_app(tmp_path))) as client:
            form = FormData({"script": "Hi."})
            form.add_field("video", b"not a video", filename="v.mp4")
            return (await client.post("/api/projects", data=form)).status

    assert asyncio.run(scenario()) == 400
