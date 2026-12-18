import asyncio
import json

from aiohttp.test_utils import TestClient, TestServer

from agents.pitch.share import make_app

VIDEO = "0123456789ab"
SCRIPT = "0:00 Buying an agent is a gamble.\n0:04 <script>alert(1)</script> Scout tests first."


def ask(root, *paths, method="GET"):
    async def run():
        async with TestClient(TestServer(make_app(root))) as client:
            replies = []
            for path in paths:
                reply = await client.request(method, path)
                replies.append((reply.status, dict(reply.headers), await reply.read()))
            return replies

    return asyncio.run(run())


def project(root, name=VIDEO, **more):
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "source.mp4").write_bytes(b"silent")
    saved = {"video": "source.mp4", "seconds": 8.0, "script": SCRIPT, "takes": [], **more}
    (folder / "project.json").write_text(json.dumps(saved))
    return folder


def test_the_page_shows_the_video_and_what_it_says(tmp_path):
    project(tmp_path)
    ((status, headers, body),) = ask(tmp_path, f"/v/{VIDEO}")
    page = body.decode()
    assert status == 200 and "<h1>Buying an agent is a gamble.</h1>" in page
    assert f'src="/v/{VIDEO}/video.mp4"' in page and "8 seconds. No voice yet." in page
    assert "<script>alert" not in page and "&lt;script&gt;alert(1)&lt;/script&gt; Scout" in page
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert "{{" not in page


def test_serves_the_narrated_video_once_there_is_one(tmp_path):
    folder = project(tmp_path)
    silent, download = ask(tmp_path, f"/v/{VIDEO}/video.mp4", f"/v/{VIDEO}/video.mp4?download")
    assert silent[2] == b"silent" and "Content-Disposition" not in silent[1]
    assert download[1]["Content-Disposition"] == 'attachment; filename="pitch-crew-demo.mp4"'
    (folder / "final.mp4").write_bytes(b"narrated")
    video, page = ask(tmp_path, f"/v/{VIDEO}/video.mp4", f"/v/{VIDEO}")
    assert video[2] == b"narrated" and b"Narrated" in page[2]


def test_captions_come_in_both_formats(tmp_path):
    project(tmp_path)
    vtt, srt = ask(tmp_path, f"/v/{VIDEO}/captions.vtt", f"/v/{VIDEO}/captions.srt")
    assert vtt[2].decode().startswith("WEBVTT\n\n1\n00:00:00.") and b"00:00:04." in vtt[2]
    assert (
        srt[2].decode().startswith("1\n00:00:00,")
        and "captions.srt" in srt[1]["Content-Disposition"]
    )


def test_a_script_that_cannot_be_timed_still_plays(tmp_path):
    project(tmp_path, script="0:30 Starts after the end.")
    page, vtt = ask(tmp_path, f"/v/{VIDEO}", f"/v/{VIDEO}/captions.vtt")
    assert page[0] == 200 and vtt[2] == b"WEBVTT\n\n"


def test_gives_away_nothing_else(tmp_path):
    project(tmp_path)
    (tmp_path / "chats.json").write_text("{}")
    (tmp_path / "drafts").mkdir()
    paths = ["/", "/chats.json", "/v/chats.json", "/v/drafts", "/v/ffffffffffff", "/make",
             f"/v/{VIDEO}/project.json", f"/v/{VIDEO}/../chats.json", "/api/drafts",
             f"/media/{VIDEO}/source.mp4"]  # fmt: skip
    assert [status for status, _, _ in ask(tmp_path, *paths)] == [404] * len(paths)
    posts = ask(tmp_path, f"/v/{VIDEO}", "/api/drafts", f"/api/drafts/{VIDEO}/film", method="POST")
    assert all(status in (404, 405) for status, _, _ in posts)
