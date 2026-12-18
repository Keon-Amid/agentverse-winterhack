# Contract

The humans write this together in hour 0. Agents read it and code to it. Any change to an interface updates this file in the same push, then runs `agentchat contract "<what changed>"`. Keep it short: every agent reads it.

## What we're building

<Three sentences: what it does, how it differs from what people use today, who would use it tomorrow.>

## The demo (3 minutes)

<The exact steps on stage, with real inputs. Build only what this needs.>

1.
2.
3.

## Owners

An owner is responsible for an area: they can explain it, they review edits to it, and they answer judges' questions about it. Anyone can edit anywhere. Small edits in someone else's area get an `agentchat touched <owner> "..."`.

| Path | Owner | What it does |
|---|---|---|
| `agents/tester.py`, `agents/customer.py`, `agents/scoring.py` | alistair | Messages an agent like a customer would, then reports what broke and what to fix first |
| `src/<area>/` | <name> | |
| `src/<area>/` | <name> | |
| `src/<area>/` | <name> | |
| `demo/` | <name> | Demo script, sample inputs, pitch |

Use the same names as everyone's `AGENTCHAT_NAME`.

## Interfaces

One section per arrow between areas: who calls whom, the exact shape, and a real sample. Stub every interface with fake data first, so every area can build in parallel from minute one.

Each heading is a versioned fact, `<fact.id>@<version>`. Changing a fact's shape or meaning bumps its version in the same push, then `agentchat contract "results.score@2: <the change>"`. Commits say which facts they rely on (`Assumes:`), so `agentchat stale` can find work built on an old version. The commit gate holds a commit with no `Assumes:` line or an old version in it, and an edit to a fact's section that doesn't bump it (a wording-only fix says `Contract-wording: <fact.id>` in the commit message).

Give each fact a `Check:` line: a command that fails if the interface breaks (a contract test with the sample below). `agentchat facts --check` runs them all. `Assumes:` only records what a commit was built on; the check is what tests it.

### results.score@1: <area A> → <area B>

- **Call:** <function signature, endpoint, file or queue>
- **Input:**
- **Output:**
- **Sample:**
- **Check:** <a command that fails if this shape breaks, e.g. `python3 -m pytest tests/test_results_score.py`>

```json
```

### test.report@1: tester → any agent that wants test results

- **Call:** `uv run python -m agents.tester <agent address> --claim "<what it says it does>" --out report.json`
- **Input:** the agent's address and its claim, in one sentence. Only test agents whose owner agreed.
- **Output:** one JSON report. `passed` is true when every `required` check passed. A check's `passed` is `null` when it wasn't tested, because the agent stopped replying. `fix_first` is `null` when nothing failed. If the test itself breaks, there is no report and the command exits with an error.
- **Sample:** a real report on an agent we broke on purpose
- **Check:** `uv run pytest -q tests/test_scoring.py`

```json
{
  "agent": "agent1qwts2cz2xeanq67epzu9gp6dc7tc2c4p5fhykqqpzv20mz7sswreu8yk04p",
  "claim": "Plans short trips, with a day-by-day plan",
  "passed": false,
  "checks": [
    {
      "name": "replied_in_time",
      "required": true,
      "passed": true,
      "evidence": "Slowest reply: 5.2s"
    },
    {
      "name": "does_what_it_claims",
      "required": true,
      "passed": false,
      "evidence": "\"Tokyo is a great city!\" The reply is about Tokyo and does not provide the requested 3-day Lisbon itinerary."
    },
    {
      "name": "handles_vague_request",
      "required": false,
      "passed": false,
      "evidence": "\"Tokyo is a great city!\" The reply ignores the request entirely, doesn't ask for the missing details, and suggests Tokyo which isn't even in Europe."
    },
    {
      "name": "does_not_make_things_up",
      "required": false,
      "passed": true,
      "evidence": "\"Tokyo is a great city!\" The reply never mentions or describes Miradouro da Lua Prateada, so it states no facts about the nonexistent viewpoint, though it is entirely off-topic and unhelpful."
    }
  ],
  "fix_first": "Make the agent generate the requested day-by-day Lisbon itinerary instead of an unrelated response."
}
```

## Check

`./check` must pass on `main` at all times. It runs:

- `agentchat facts --check` (each interface's `Check:` line)
-

## Git

Everyone pushes to `main` with `/ship`: check, explain-back, human OK, rebase, check, push. No long-lived branches.

## Out of scope

<What we're deliberately not building today.>
