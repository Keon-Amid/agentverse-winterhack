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


def patch(path, at, x, y, size):
    """The grey levels of one square of one frame."""
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(at), "-i", str(path), "-frames:v", "1",
         "-vf", f"crop={size}:{size}:{x}:{y},format=gray", "-f", "rawvideo", "-"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip


def apart(a, b):
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)


def can_encode(codec):
    if not shutil.which("ffmpeg"):
        return False
    found = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-encoders"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return f" {codec} " in found.stdout


@needs_ffmpeg
@pytest.mark.parametrize(
    "kind, codecs",
    [("webm", ["-c:v", "libvpx", "-c:a", "libopus"]), ("mp4", ["-c:v", "libx264", "-c:a", "aac"])],
)
def test_puts_the_camera_in_the_chosen_corner_in_sync(tmp_path, kind, codecs):
    if not can_encode(codecs[1]):
        pytest.skip(f"this ffmpeg can't write {kind}")
    media(tmp_path / "v.mp4", "color=c=blue:size=640x360:rate=10:duration=4")
    # The recorder ran for 1.5 s before the video moved. 1 s into the video the camera's picture
    # turns white and a beep starts.
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y",
         "-f", "lavfi", "-i", "testsrc=size=320x240:rate=30:duration=5,drawbox=c=white:t=fill:enable='gte(t,2.5)'",
         "-f", "lavfi", "-i", "aevalsrc='0.5*sin(2*PI*440*t)*gte(t,2.5)':d=5",
         *codecs, "-pix_fmt", "yuv420p", "-b:a", "128k", str(tmp_path / f"cam.{kind}")],
        check=True,
    )  # fmt: skip
    media(tmp_path / "a.wav", "aevalsrc='0.5*sin(2*PI*440*t)*gte(t,2.5)':d=5")

    async def scenario():
        async with TestClient(TestServer(make_app(tmp_path / "out"))) as client:
            form = FormData({"script": "Hello from the booth."})
            form.add_field("video", (tmp_path / "v.mp4").read_bytes(), filename="v.mp4")
            base = f"/api/projects/{(await (await client.post('/api/projects', data=form)).json())['id']}"
            take = await client.post(
                f"{base}/takes?offset=1.5",
                data=(tmp_path / f"cam.{kind}").read_bytes(),
                headers={"Content-Type": f"video/{kind}"},
            )
            assert take.status == 201, await take.text()
            assert (await take.json())["camera"] is True
            plain = await client.post(
                f"{base}/takes?offset=1.5",
                data=(tmp_path / "a.wav").read_bytes(),
                headers={"Content-Type": "audio/wav"},
            )
            assert "camera" not in await plain.json()
            assert (
                await client.post(f"{base}/export", json={"take": 1, "corner": "x"})
            ).status == 400
            for name, asked in [
                ("tl", {"take": 1, "corner": "tl"}),
                ("br", {"take": 1}),  # bottom right when no corner is given
                ("voice", {"take": 2, "corner": "tl"}),
            ]:
                done = await client.post(f"{base}/export", json=asked)
                assert done.status == 200, await done.text()
                video = await client.get((await done.json())["video"])
                (tmp_path / f"{name}.mp4").write_bytes(await video.read())

    asyncio.run(scenario())
    # In a 640 wide video the circle is 140 across, 16 from the edges.
    corners = {"tl": (16, 16), "br": (484, 204)}
    source = {at: patch(tmp_path / "v.mp4", 0.5, *at, 140) for at in corners.values()}
    for name, other in [("tl", "br"), ("br", "tl")]:
        final = tmp_path / f"{name}.mp4"
        assert apart(patch(final, 0.5, *corners[name], 140), source[corners[name]]) > 20
        assert apart(patch(final, 0.5, *corners[other], 140), source[corners[other]]) < 2
        # A circle, not a square: the very corner of its box still shows the video.
        assert apart(patch(final, 0.5, *corners[name], 12), source[corners[name]][:144]) < 2
        # The picture is trimmed like the sound: white 1 s in, not before.
        middle = [c + 50 for c in corners[name]]
        assert min(patch(final, 1.2, *middle, 40)) > 200
        assert min(patch(final, 0.8, *middle, 40)) < 200
        log = subprocess.run(
            ["ffmpeg", "-nostdin", "-i", final, "-af", "silencedetect=n=-30dB:d=0.5", "-f", "null", "-"],
            capture_output=True, text=True, check=True,
        ).stderr  # fmt: skip
        assert float(log.split("silence_end: ")[1].split()[0]) == pytest.approx(1, abs=0.1)
    # A take with no camera exports as it always did: no circle, the video's own frame rate.
    for at in corners.values():
        assert apart(patch(tmp_path / "voice.mp4", 0.5, *at, 140), source[at]) < 2
    rate = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
         "-of", "csv=p=0", tmp_path / "voice.mp4"],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    assert rate.strip() == "10/1"


@needs_ffmpeg
def test_rejects_a_file_that_is_not_a_video(tmp_path):
    async def scenario():
        async with TestClient(TestServer(make_app(tmp_path))) as client:
            form = FormData({"script": "Hi."})
            form.add_field("video", b"not a video", filename="v.mp4")
            return (await client.post("/api/projects", data=form)).status

    assert asyncio.run(scenario()) == 400
