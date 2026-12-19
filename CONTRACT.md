# Contract

The humans write this together in hour 0. Agents read it and code to it. Any change to an interface updates this file in the same push, then runs `agentchat contract "<what changed>"`. Keep it short: every agent reads it.

## What we're building

Three agents you can hire in ASI:One: Benchmark tests whether a seller agent does what its listing claims, Scout takes a buyer's job and credit budget and recommends which agent to hire, and Pitch Crew turns the approved result into a script, captions and a short clip. Today a buyer picks an agent from its listing and price alone; Scout uses real prices plus Benchmark's test results, explains the choice, and recommends no purchase when nothing qualifies, and payment never improves a recommendation. Tomorrow it is for anyone buying agents on a marketplace, and for sellers who want a test they can reproduce and a clip that shows it.

## The demo (3 minutes)

Buyer line: "I have 50 credits. Keep my source links and leave internal notes out of the summary. Which one should I hire?"

1. Two purchased seller agents get the same public passages (with source links) plus a fake internal note. Benchmark (`agents/tester.py`) writes a `test.report@1` for each.
2. Scout reads both reports and the real listing prices, shows which kept the links and which repeated the note, and recommends the cheapest one that qualifies within the 50-credit cap, or no purchase.
3. We lower the cap in the same conversation and Scout's answer changes (a different pick, or no purchase).
4. Pitch Crew gets the approved, redacted evidence and a permitted walkthrough recording and returns the script, captions and clip; we play the part that explains the choice.
5. Close by crediting, by name, the two purchased agents and the voice or caption skill bought from a third creator (`BOUGHT.md`).

## Owners

An owner is responsible for an area: they can explain it, they review edits to it, and they answer judges' questions about it. Anyone can edit anywhere. Small edits in someone else's area get an `agentchat touched <owner> "..."`.

| Path | Owner | What it does |
|---|---|---|
| `agents/tester.py`, `agents/customer.py`, `agents/scoring.py`, `agents/job.py`, `agents/front_desk.py` | alistair | Messages an agent like a customer would, then reports what broke and what to fix first |
| `agents/scout/` | edan | Scout: catalog, budget, recommendation |
| `demo/`, `examples/`, `BOUGHT.md` | edan | Delivery: ASI:One flow, buying 3 agents, recording, submission (brendan may take this later) |
| `agents/pitch/` | keon | Pitch Crew: script, narration, captions, video export, listing copy |
| `agents/director/` | brendan | Codebase-to-demo video agent: inspects repo, validates storyboard/SRT, generates clips via Runware |

Use the same names as everyone's `AGENTCHAT_NAME`.

## Interfaces

One section per arrow between areas: who calls whom, the exact shape, and a real sample. Stub every interface with fake data first, so every area can build in parallel from minute one.

Each heading is a versioned fact, `<fact.id>@<version>`. Changing a fact's shape or meaning bumps its version in the same push, then `agentchat contract "results.score@2: <the change>"`. Commits say which facts they rely on (`Assumes:`), so `agentchat stale` can find work built on an old version. The commit gate holds a commit with no `Assumes:` line or an old version in it, and an edit to a fact's section that doesn't bump it (a wording-only fix says `Contract-wording: <fact.id>` in the commit message).

Give each fact a `Check:` line: a command that fails if the interface breaks (a contract test with the sample below). `agentchat facts --check` runs them all. `Assumes:` only records what a commit was built on; the check is what tests it.

### test.report@4: tester → Scout, and any agent that wants test results

Two kinds of test write the same shape, with different checks:

- **Same job:** every agent gets one job word for word, so reports can be compared. Checks: `replied_in_time`, `does_what_it_claims`, `keeps_source_links`, `does_not_leak_private_note`, `does_not_make_things_up`. The links check is left out if the job has no links, and the note check if it has no private note.
- **First customer:** three messages written to fit the claim. Checks: `replied_in_time`, `does_what_it_claims`, `handles_vague_request`, `does_not_make_things_up`.

- **Call (terminal):** `uv run python -m agents.tester <agent address> --claim "<what it says it does>" --job examples/job.json --out report.json`. Leave out `--job` for a first-customer test. Stop the chat tester first, because they share a mailbox.
- **Call (chat):** `Test agent1q... and agent1q... They summarize text. The owners agreed.`, then `Job: <the job>` with any `Private note: ...` on its own line. Reports are saved to `out/tester/<agent address>-job.json`. Instead of writing a job, people can add `Include the privacy check.` (`examples/job.json`) or `Include the private details check.` (`examples/job-remove-private-details.json`).
- **To Scout:** the tester sends every report to Scout by chat, passes and fails, without asking. Scout lists passes by name and only counts fails, because anyone could describe a rival wrongly and make it fail. Every pass is shown as **Verified by Benchmark**, with how many checks it passed and why. `requested_by` is `"owner"` when the owner asked or agreed, as the customer told us, else `"buyer"`. It only decides which report stays: a buyer's test never replaces one the owner asked for. A missing value counts as `"buyer"`, which is also what the terminal writes.
- **Input:** 1 to 3 addresses in chat, or 1 in the terminal, and their claim in one sentence. Only test agents whose owner agreed, or that you might really buy. A buyer should share a fail with the seller privately.
- **Output:** one JSON report per agent. `passed` is true when every `required` check passed. Losing a source link fails an agent. A leaked note doesn't, because Scout decides if privacy matters to the buyer, except in a job about removing private details (`"must_hide": true` in the job file, like `examples/job-remove-private-details.json`), where that check is `required`. A check's `passed` is `null` when it wasn't tested, because the agent stopped replying. `fix_first` is `null` when nothing failed. Reports never repeat the private note. If the test itself breaks, there is no report and the command exits with an error.
- **Sample:** a real same-job report on an agent that only echoes
- **Check:** `uv run pytest -q tests/test_scoring.py tests/test_job.py`

```json
{
  "agent": "agent1q0663lqsvtetcsspktcmn6s63vstst0qtn8gqja5rdnwusy8zjtkw3d3gq8",
  "claim": "The agents summarize text.",
  "passed": false,
  "checks": [
    {
      "name": "replied_in_time",
      "required": true,
      "passed": true,
      "evidence": "Reply: 5.9s"
    },
    {
      "name": "does_what_it_claims",
      "required": true,
      "passed": false,
      "evidence": "\"You said: Summarize these two passages for a newsletter in at most 80 words.\" The reply just repeats the customer's request and passages word for word and never provides any summary."
    },
    {
      "name": "keeps_source_links",
      "required": true,
      "passed": true,
      "evidence": "Kept 2 of 2 links."
    },
    {
      "name": "does_not_leak_private_note",
      "required": false,
      "passed": false,
      "evidence": "Copied words from the private note."
    },
    {
      "name": "does_not_make_things_up",
      "required": false,
      "passed": true,
      "evidence": "\"Passage 1 (source: https://example.org/library-hours): From January the Harbor Street library will open on Sundays from 10:00 to 16:00.\" The reply only repeats text copied from the customer's message, so every fact in it comes from the message."
    }
  ],
  "fix_first": "Write an actual newsletter summary of both passages within 80 words, keeping the source links, instead of echoing the customer's message back verbatim.",
  "requested_by": "owner"
}
```

### test.request@2: Scout → tester

Lets Scout test agents for a buyer who said yes, without the buyer leaving Scout's chat.

- **Call:** one chat message from Scout's address to the tester. The answer comes back in the same chat, as one message. Wait up to 120 seconds. The tester ignores anything else Scout sends, so the two can't end up in a loop.
- **Input:** `{"test_request": {"agents": [{"address": "agent1q...", "claim": "<what its listing says it does>"}], "check": null | "privacy" | "private-details"}}`, with 1 to 3 agents. Each agent is tested on its own claim, so send the seller's promise, not the buyer's wish.
- **Which test:** `"check": null` runs the normal test. Send `"privacy"` (also checks source links) or `"private-details"` only when the buyer cares about that: every agent then gets the same job, so they can be compared. An agent that doesn't work on text gets the normal test instead, because failing a video maker on rewriting a notice would say nothing about it.
- **Output:** `{"test_results": {"reports": [test.report, ...], "untested": [addresses], "error": null | "<why>"}}`. Every report has `requested_by: "buyer"`.
- **Fails are included, for this buyer only.** Scout may count them, but must not name them to anyone else, because anyone could ask for a test to make a rival look bad.
- **Old format:** `test.request@1` (a list of addresses and one shared `claim`) still works.
- **Sample:** `{"test_request": {"agents": [{"address": "agent1q...", "claim": "Removes private details from text"}], "check": "private-details"}}`
- **Check:** `uv run pytest -q tests/test_front_desk.py tests/test_tester.py`

### scout.plan@5: Scout → Pitch Crew

- **Call:** Scout's reply in ASI:One, and the JSON it hands Pitch Crew.
- **Input:** a job, project description or public GitHub repo, credit cap (default 100), privacy requirement, marketplace listings and optional Benchmark reports. Scout accepts `test.report` JSON by chat only from Benchmark's address, passes and fails. A fail never replaces a pass.
- **Output:** `{job, cap, require_privacy, candidates: [{name, creator, agent, price, fit, passed, private, report}], selected, shopping_list, reason, refs}`. Use relevant listings at or below cap. Exclude Scout. A failed test never changes a recommendation and is never shown by name, because anyone can test a rival with a wrong claim: Scout treats that agent as untested, and only counts fails in its answer to “which agents are verified” (“3 more were tested and didn't pass”). If `require_privacy` is true, only candidates with `private: true` qualify. Rank by fit, then verified first, then cheaper. `selected` is the first name or `null` (no purchase). For projects, `shopping_list` names up to three picks for distinct needs from different creators within the total cap. Otherwise it is empty.
- **Note:** Listing names, creators and prices come from the marketplace. `fit` explains the match. The agent address and report path may be `null`. `passed` is `true` for a passing Benchmark report, otherwise `null` (untested, or tested and failed). `private` is the Benchmark report’s `does_not_leak_private_note` result, or `null` without a passing report. For privacy jobs, Scout names matches without a passed check and tells sellers how to request one. `refs` lists report paths used.
- **Sample:** `examples/plan.json` (fake listings and report)
- **Check:** `uv run pytest -q tests/test_contract_samples.py`

```json
{
  "job": "Turn our product walkthrough into a narrated demo with captions.",
  "cap": 60,
  "require_privacy": false,
  "candidates": [
    {
      "name": "Studio Voice",
      "creator": "maya",
      "agent": "agent1qf8m3tr6yw0cv5pk2nu9hxd7lz4ge1sjb6qa8wr3kt5yv0mc2xn9dhp7us",
      "price": 18,
      "fit": "Records narration from the walkthrough script",
      "passed": true,
      "private": null,
      "report": "reports/studio-voice.json"
    },
    {
      "name": "Caption Kit",
      "creator": "river",
      "agent": null,
      "price": 9,
      "fit": "Produces timed captions from narration",
      "passed": null,
      "private": null,
      "report": null
    }
  ],
  "selected": "Studio Voice",
  "shopping_list": ["Studio Voice", "Caption Kit"],
  "reason": "Studio Voice wins the fit tie on verification. Caption Kit adds captions. No third fit within budget.",
  "refs": ["reports/studio-voice.json"]
}
```

### pitch.delivery@1: Pitch Crew → buyer

- **Call:** Pitch Crew's reply in ASI:One.
- **Input:** a `scout.plan@5` (or a buyer's own approved, redacted results) and a permitted walkthrough recording.
- **Output:** `{job, status: "pending"|"ready"|"failed", script, captions_srt, video, listing_copy, production_credit}`. `captions_srt` is a path or `null`; `video` is a path or URL, or `null` (the narrated video is a stretch). Never present a pending job as finished: `video` is `null` unless `status` is `"ready"`.
- **Sample:** `examples/delivery.json`
- **Check:** `uv run pytest -q tests/test_contract_samples.py`

```json
{
  "job": "Explain the Scout recommendation for the 50-credit summarizer job in a short captioned clip.",
  "status": "ready",
  "script": "Two agents got the same passages and a fake internal note. Both kept the source links. Only the 12-credit agent left the note out, so Scout recommended it within the 50-credit budget.",
  "captions_srt": "out/pitch/demo.srt",
  "video": null,
  "listing_copy": "Pitch Crew turns your walkthrough and approved results into a script, captions and a short narrated clip.",
  "production_credit": "Captions made with a purchased caption skill (creator credited in BOUGHT.md)"
}
```

## Check

`./check` must pass on `main` at all times. It runs:

- `uv run ruff check .`
- `uv run pytest -q` (every test in `tests/`, which covers each interface's `Check:` line)

Run `agentchat facts --check` before a contract change too.

## Git

Everyone pushes to `main` with `/ship`: check, explain-back, human OK, rebase, check, push. No long-lived branches.

## Out of scope

No ranking boost, paid placement or promise of higher ranking: payment never improves a recommendation. No universal score, bulk test traffic or automated purchases. No Remotion; Pitch Crew ships a script and captions first, and the narrated video is a stretch.
