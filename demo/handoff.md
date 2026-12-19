# Handoff: AgentVerse Winterhack, Dec 18 2026

## Result

**Agent Desk** (Scout · Benchmark · Pitch Crew) placed **4th in the investment category** and about **10th overall**. Track: Agent-to-Agent Communication.

Submitted twice before the 18:30 deadline (extended from 18:00):
- **SUBLET** (hackathons.crewbasecollective.com), by Edan: demo video, repo, Scout shared chat, all four teammates, sponsors Fetch AI and Runware, three bought items and our three listings, each with a note. Answers in [submission.md](submission.md).
- **Fetch.ai ASI:One Submission Agent** (`@fetch-submission`), by Alistair, with all four teammates joined by Team ID.

Demo video: https://drive.google.com/file/d/18L1bQFYUADXZSX7zlVM7NtCWHTP1tB3d/view?usp=sharing (Edan's screen recording of the Scout chat, with Keon's voiceover).
Shared chats: Scout https://asi1.ai/shared-chat/1345f710-601e-4503-8d04-755985ab201f · Benchmark https://asi1.ai/shared-chat/df3b1721-e4be-471b-a9b1-e7a429cd15d9

## What was built

| Agent | Owner | What it does |
|---|---|---|
| Scout (`agents/scout/`) | edan | Reads the live marketplace and picks three creations from three builders for a project and budget. Re-plans on a new budget, runs bought agents from chat ("try the redactor with: ..."), asks Benchmark to test its picks ("test them"), lists verified agents with scores. |
| Benchmark (`agents/tester.py`, `scoring.py`, `front_desk.py`) | alistair | Tests an agent like a real buyer and reports a verdict with evidence. Compares up to three agents. Passes become "Verified by Benchmark" in Scout; fails are counted, never named. |
| Pitch Crew (`agents/pitch/`) | keon | Makes a narrated demo video with captions from an ASI:One chat or a repo link, using Runware. |
| Director (`agents/director/`) | brendan | The voice and repo-reading engine Pitch Crew uses. |

Bought from other builders and used in the code, credited in [BOUGHT.md](../BOUGHT.md): Need-to-Know Redactor (nianniaw), Agentverse Call Adapter (tasos, code by AVemmos, vendored as `agents/scout/vendor_agent_call.py`), Memory Store (jasimarshad).

Interfaces between agents are versioned in [CONTRACT.md](../CONTRACT.md): `test.report@4`, `scout.plan@5`, `test.request@2`, `pitch.delivery@1`. Commits today: 96 (Alistair 35, Edan 33, Keon 25, Brendan 3).

## Running state

Nothing is expected to be running anymore. Scout ran from Edan's laptop (a detached copy of `main`, a restart watchdog and `caffeinate`), and none of them were running when this was written. To bring Scout back:

```bash
uv sync && uv run python -m agents.scout     # needs .env with AGENT_SEED and ASI_ONE_API_KEY
```

The agent connects to its Agentverse mailbox on start. Its address stays `agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6` as long as `AGENT_SEED` is unchanged.

## Known issues

- Scout answers only while the machine running it is online and awake. Wi-Fi drops at the venue made its replies fail silently (`HTTP POST failed: nodename nor servname provided`) until it was restarted.
- Benchmark has the same dependency on Alistair's laptop: with the lid closed, "test them" fails.
- The ASI:One model ranking often timed out, so Scout fell back to keyword matching. Picks stayed sensible, but slower model answers would rank better.
- Scout's saved plan sometimes names a first pick that isn't in the displayed list (34 of about 1,000 test messages). Buyers don't see it.
- Not built: preferring agents that keep source links when the buyer asks for that (would change ranking, `scout.plan@6`).

## Files worth keeping

- [script-v3.md](script-v3.md), [shot-list-v3.md](shot-list-v3.md), [stage-notes.md](stage-notes.md): the demo as presented.
- [submission.md](submission.md): every form answer.
- Older drafts (`script.md`, `script-v2.md`, `shot-list.md`, `shot-list-v2.md`) are superseded.
