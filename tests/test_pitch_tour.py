"""Filming a real page: a real local server, real Chrome and real ffmpeg. No network."""

import asyncio
import json
import re
import shutil
import socket
import subprocess
from urllib.parse import urlsplit

import aiohttp
import pytest

from agents.pitch import tour

needs_chrome = pytest.mark.skipif(
    not tour.chrome_path() or not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="needs Chrome and ffmpeg",
)

PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>Tiny checker</title>
<style>
  body { margin: 0; width: 1280px; height: 2000px; background: #fff; font: 20px sans-serif; }
  button { font-size: 24px; margin: 24px; padding: 12px 24px; }
  #out div { width: 900px; height: 300px; margin-left: 24px; background: #00e000; }
</style></head>
<body>
  <h1>Tiny checker</h1>
  <p>It checks three things.</p>
  <button id="wipe">Delete everything</button>
  <button id="run">Run the check</button>
  <div id="out"></div>
  <script>
    document.getElementById('run').onclick = () => setTimeout(() => {
      document.getElementById('out').innerHTML = '<div></div><p>All 3 checks passed</p>';
    }, 300);
    document.getElementById('wipe').onclick = () => { document.body.style.background = 'red'; };
  </script>
</body></html>
"""


@pytest.fixture
def site(tmp_path):
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "index.html").write_text(PAGE)
    return folder


def green_pixels(video, at):
    """How many bright green pixels the picture at second `at` has."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1"]
        + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
        check=True,
    ).stdout
    assert len(raw) == tour.WIDTH * tour.HEIGHT * 3
    return sum(
        1 for n in range(0, len(raw), 3) if raw[n] < 90 and raw[n + 1] > 180 and raw[n + 2] < 90
    )


def test_running_serves_a_static_site_and_stops_it(site):
    said = []

    async def go():
        async with (
            tour.running(site, log=said.append) as url,
            aiohttp.ClientSession() as session,
            session.get(url) as reply,
        ):
            return url, reply.status, await reply.text()

    url, status, body = asyncio.run(go())
    assert status == 200 and "Tiny checker" in body
    assert said == [f"It's running at {url}."]
    with socket.socket() as sock:
        assert sock.connect_ex(("127.0.0.1", urlsplit(url).port)) != 0


@needs_chrome
def test_film_repo_records_the_page_and_a_click(site, tmp_path):
    out = tmp_path / "videos"
    said = []
    made = asyncio.run(tour.film_repo(site, out, log=said.append))

    assert re.fullmatch(r"own-[0-9a-f]{12}\.mp4", made["video"])
    video = out / made["video"]
    assert video.exists()
    probe = json.loads(
        subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-of", "json"]
            + [
                "-show_entries",
                "stream=codec_name,width,height,pix_fmt,r_frame_rate:format=duration",
                str(video),
            ],
            capture_output=True,
            check=True,
        ).stdout
    )
    stream = probe["streams"][0]
    assert (stream["codec_name"], stream["width"], stream["height"]) == ("h264", 1280, 704)
    assert (stream["pix_fmt"], stream["r_frame_rate"]) == ("yuv420p", "30/1")
    assert 8 <= float(probe["format"]["duration"]) <= 75
    assert made["seconds"] == pytest.approx(float(probe["format"]["duration"]), abs=0.1)

    assert made["title"] == "Tiny checker"
    assert "It checks three things." in made["text"]
    did = [step["did"] for step in made["steps"]]
    assert did == ["Opened the page", "Scrolled through the page", 'Clicked "Run the check"']
    assert not any("Delete everything" in one for one in did)
    assert [step["at"] for step in made["steps"]] == sorted(step["at"] for step in made["steps"])
    click = made["steps"][2]
    assert "All 3 checks passed" in click["text"]
    assert "Tiny checker" not in click["text"]  # only what is new since the click

    assert green_pixels(video, 1) == 0
    assert green_pixels(video, click["at"] + 3) > 50_000
    assert "Recording the screen…" in said


def test_a_repo_with_only_a_readme_cannot_be_filmed(tmp_path):
    (tmp_path / "README.md").write_text(
        "# A library\n\nRun it at http://localhost:3000 once you have built it.\n"
    )
    assert asyncio.run(tour.film_repo(tmp_path, tmp_path / "videos")) is None


def test_a_project_with_package_json_is_not_run_unless_allowed(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"dev": "node server.js"}}))
    assert tour._script(tmp_path) == "dev"
    assert asyncio.run(tour.film_repo(tmp_path, tmp_path / "videos", run_code=False)) is None


def test_the_project_never_sees_our_secrets():
    ours = {
        "RUNWARE_API_KEY": "x",
        "PITCH_PUBLIC": "y",
        "Agent_Seed": "z",
        "GH_TOKEN": "t",
        "PATH": "/bin",
        "CI": "0",
    }
    assert tour.child_env(ours) == {"PATH": "/bin", "BROWSER": "none", "CI": "1", "NO_COLOR": "1"}


def test_finds_the_address_a_dev_server_prints():
    assert tour._address("  ➜  Local:   http://localhost:5173/") == "http://localhost:5173"
    assert tour._address("listening on http://0.0.0.0:8787") == "http://127.0.0.1:8787"
    assert tour._address("see https://example.com:8080") is None


@needs_chrome
def test_an_error_page_is_not_filmed(site, tmp_path):
    (site / "index.html").rename(site / "other.html")

    async def go():
        async with tour._static(site, lambda _: None) as url:
            await tour.record(url + "/missing", tmp_path / "videos")

    with pytest.raises(tour.TourError, match=r"error page \(404\)"):
        asyncio.run(go())
    assert not list((tmp_path / "videos").glob("*")) if (tmp_path / "videos").exists() else True


def test_a_strangers_page_may_only_be_on_the_open_internet(tmp_path):
    """Strangers must never get Chrome to open something on this machine or its network."""

    async def go():
        local = [await tour.is_public(url) for url in (
            "http://127.0.0.1:8010/make", "http://localhost:8010", "http://192.168.1.1/",
            "http://169.254.169.254/latest/meta-data", "file:///etc/passwd", "http://[::1]:8010/",
        )]  # fmt: skip
        with pytest.raises(tour.TourError, match="public on the internet"):
            await tour.record("http://127.0.0.1:8010/make", tmp_path, public_only=True)
        return local

    assert asyncio.run(go()) == [False] * 6


@pytest.mark.skipif(not tour.chrome_path(), reason="Chrome isn't installed")
def test_a_pop_up_is_closed_before_filming_and_the_light_version_is_used(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("""<!doctype html><title>Shop</title>
<style>body{margin:0;background:#fff;color:#111;font:40px sans-serif}
@media (prefers-color-scheme: dark){body{background:#000;color:#fff}}
#cookie-banner{position:fixed;inset:0;background:#f0f;display:grid;place-content:center}</style>
<h1>Welcome to the shop</h1>
<div id="cookie-banner">We use cookies <button onclick="this.parentElement.remove()">Accept all</button></div>""")

    async def go():
        async with tour.running(site) as url:
            return await tour.record(url, tmp_path / "out", most_clicks=0)

    recording = asyncio.run(go())
    frame = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", "1", "-i", str(tmp_path / "out" / recording["video"]),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "8x8", "-"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    bright = sum(frame) / len(frame)
    magenta = sum(1 for n in range(0, len(frame), 3) if frame[n] > 200 and frame[n + 1] < 80)
    assert magenta == 0 and bright > 200  # no banner over the page, and a white page, not black
    assert recording["changes"][0] == 0.0
