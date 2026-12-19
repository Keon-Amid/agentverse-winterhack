"""Films a real conversation with a project's agents.

Some projects have no page to open: they are agents you talk to. For those, the real product is
the conversation, so Pitch Crew asks each agent what it does and films the question and the real
answer as a chat on screen.
"""

import asyncio
import html
import re
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path

import aiohttp

from agents.pitch import tour

ADDRESS = re.compile(r"\bagent1q[a-z0-9]{58}\b")
QUESTION = "What do you do? Show me a sample result."
MOST_AGENTS = 3
SECONDS_EACH = 10  # how long each question and answer stays on screen
START_AFTER = 3.0  # the page waits this long, so the camera is rolling when the first message lands
LEAD_IN = 0.8  # about how far into the video the first message appears
TALK_URL = "http://127.0.0.1:8005/talk"
TALK_KEY = Path("out/pitch/talk.key")
LONGEST_REPLY = 900

Ask = Callable[[str, str], Awaitable[str]]


def agents_in(text: str) -> list[dict]:
    """The agents a README names, in order: `{"name", "address"}`. The name is taken from the line."""
    found: dict[str, str] = {}
    for line in text.splitlines():
        for address in ADDRESS.findall(line):
            if address in found:
                continue
            label = re.search(r"\*\*([^*|]{2,40})\*\*|^[\s|*-]*([A-Z][\w .'-]{1,38}?)\s*[:|]", line)
            found[address] = (label[1] or label[2]).strip() if label else "This agent"
    return [{"name": name, "address": address} for address, name in found.items()][:MOST_AGENTS]


async def ask(address: str, text: str) -> str:
    """Send one chat message from Pitch Crew's own agent and return the reply ("" if none came)."""
    try:
        key = TALK_KEY.read_text().strip()
        async with (
            aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=90)) as session,
            session.post(TALK_URL, json={"key": key, "address": address, "text": text}) as reply,
        ):
            return str((await reply.json(content_type=None)).get("text") or "")
    except (OSError, ValueError, aiohttp.ClientError, TimeoutError, AttributeError):
        return ""


def _rich(text: str) -> str:
    """Just enough of the chat formatting agents use: bold, quotes, code and line breaks."""
    if len(text) > LONGEST_REPLY:
        text = text[:LONGEST_REPLY].rsplit(" ", 1)[0] + " …"
    lines = []
    for line in html.escape(text).splitlines():
        line = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)
        line = re.sub(r"`([^`]+)`", r"<code>\1</code>", line)
        quoted = re.match(r"\s*&gt;\s?(.*)", line)
        lines.append(f"<q>{quoted[1]}</q>" if quoted else f"<p>{line}</p>" if line.strip() else "")
    return "".join(lines)


def page(exchanges: list[dict]) -> str:
    """One screen per agent: the question, then the real answer. It plays by itself."""
    screens = "".join(
        f"""<section>
<aside><h1>{html.escape(one["name"])}</h1><p class="who">{one["address"][:12]}…{one["address"][-6:]}</p>
<p class="real">A real reply from the live agent, received in {one["seconds"]:.0f} seconds.</p></aside>
<div class="thread"><p class="mine">{html.escape(one["question"])}</p>
<div class="wait"><i></i><i></i><i></i></div><div class="theirs">{_rich(one["answer"])}</div></div>
</section>"""
        for one in exchanges
    )
    return (
        PAGE.replace("SCREENS", screens)
        .replace("EACH", str(SECONDS_EACH))
        .replace("START", str(START_AFTER))
    )


async def film(readme: str, folder: Path, log, ask: Ask = ask) -> dict | None:
    """Ask the project's agents what they do and film it. None if the README names no agents."""
    agents = agents_in(readme)
    if not agents:
        return None
    log("Asking " + " and ".join(agent["name"] for agent in agents) + " what they do…")
    began = asyncio.get_running_loop().time()

    async def one(agent: dict) -> dict:
        answer = await ask(agent["address"], QUESTION)
        seconds = asyncio.get_running_loop().time() - began
        return {**agent, "question": QUESTION, "answer": answer.strip(), "seconds": seconds}

    exchanges = [e for e in await asyncio.gather(*(one(agent) for agent in agents)) if e["answer"]]
    if not exchanges:
        raise tour.TourError("I messaged the project's agents, but none of them answered in time.")
    with tempfile.TemporaryDirectory(prefix="pitch-talk-") as site:
        (Path(site) / "index.html").write_text(page(exchanges))
        async with tour.running(Path(site), run_code=False, log=lambda _: None) as url:
            recording = await tour.record(
                url, folder, most_clicks=0, log=log, hold=len(exchanges) * SECONDS_EACH
            )
    recording["title"] = "A conversation with " + ", ".join(e["name"] for e in exchanges)
    recording["steps"] = [
        {
            "at": round(LEAD_IN + n * SECONDS_EACH, 1),
            "did": f'Asked {e["name"]} "{e["question"]}"',
            "text": f"{e['name']} answered: {' '.join(e['answer'].split())[:260]}",
        }
        for n, e in enumerate(exchanges)
    ]
    recording["kind"] = "chat"
    return recording


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>A conversation</title>
<style>
* { box-sizing: border-box; margin: 0 }
html, body { height: 100%; overflow: hidden; background: #f4f5f7; color: #16181d;
  font: 400 26px/1.42 "Helvetica Neue", "Segoe UI", Arial, sans-serif }
section { display: none; height: 100%; grid-template-columns: 340px 1fr; }
section.on { display: grid }
aside { padding: 56px 36px; background: #16181d; color: #f1f2f4 }
h1 { font-size: 52px; line-height: 1.05; letter-spacing: -.02em }
.who { margin-top: 12px; color: #9ba1ad; font-size: 19px }
.real { margin-top: 40px; color: #c9ced6; font-size: 21px }
.thread { padding: 40px 44px; overflow: hidden; display: flex; flex-direction: column; gap: 18px; align-items: flex-start }
.mine { align-self: flex-end; max-width: 70%; padding: 14px 20px; border-radius: 18px 18px 4px 18px;
  background: #16181d; color: #fff; opacity: 0; transform: translateY(12px); transition: .35s }
.wait { display: flex; gap: 6px; padding: 16px 18px; border-radius: 18px; background: #fff; opacity: 0 }
.wait i { width: 9px; height: 9px; border-radius: 50%; background: #9ba1ad; animation: dot 1s infinite }
.wait i:nth-child(2) { animation-delay: .15s } .wait i:nth-child(3) { animation-delay: .3s }
@keyframes dot { 50% { opacity: .25 } }
.theirs { max-width: 96%; padding: 18px 24px; border-radius: 18px 18px 18px 4px; background: #fff;
  box-shadow: 0 1px 2px rgb(22 24 29 / .08); display: none; transition: transform 5s linear }
.theirs > * { opacity: 0; transform: translateY(8px); transition: .3s }
.theirs p + p, .theirs q + p, .theirs p + q { margin-top: 8px }
q { display: block; quotes: none; padding-left: 14px; border-left: 3px solid #c9ced6; color: #444a55 }
code { font: 21px ui-monospace, Menlo, monospace; background: #eef0f3; padding: 1px 5px; border-radius: 4px; overflow-wrap: anywhere }
.shown { opacity: 1 !important; transform: none !important }
</style>
SCREENS
<script>
const screens = [...document.querySelectorAll('section')], each = EACH * 1000
const later = (ms, job) => setTimeout(job, ms)
function play(n) {
  if (n >= screens.length) return
  screens.forEach((s, i) => s.classList.toggle('on', i === n))
  const s = screens[n], mine = s.querySelector('.mine'), wait = s.querySelector('.wait'), theirs = s.querySelector('.theirs')
  later(300, () => mine.classList.add('shown'))
  later(900, () => wait.classList.add('shown'))
  later(2100, () => {
    wait.style.display = 'none'; theirs.style.display = 'block'
    ;[...theirs.children].forEach((line, i) => later(60 + i * 110, () => line.classList.add('shown')))
  })
  // A long answer drifts up slowly, so all of it is seen.
  later(4300, () => {
    const over = theirs.getBoundingClientRect().bottom - (innerHeight - 30)
    if (over > 0) theirs.style.transform = `translateY(${-over}px)`, mine.style.opacity = 0
  })
  later(each, () => play(n + 1))
}
later(START * 1000, () => play(0))
</script></html>
"""
