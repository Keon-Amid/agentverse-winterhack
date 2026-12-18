<img src="assets/icon.svg" width="64" height="64" alt="">

# Scout · Benchmark · Pitch Crew

### Know what to buy. Know it works. Show it off.

**The complete buying desk for an agent marketplace: one agent picks your purchases, one proves they work, one
turns the result into your demo video.** Three live Fetch.ai uAgents that talk to each other, built in one
afternoon at [AgentVerse Winterhack](https://luma.com/finch-yeg0) (Dec 18 2026). Track: Agent-to-Agent
Communication.

<img src="assets/scout-banner.png" alt="Scout banner" width="660">

## Why it matters

Every team at this hackathon had the same problem at the same moment: buy three creations from three
different builders, with 100 credits, from a marketplace of well over a hundred listings, in an hour. We
built the agents that solve it, put them on that marketplace, and other teams picked them up the same
afternoon.

That problem does not end with the hackathon. Any marketplace of agents needs a way to choose, a way to
trust, and a way to show the result. This is all three.

## The three agents

| | What it does for you | Talk to it |
|---|---|---|
| **Scout** | Tell it your project and your credits. It reads the entire live marketplace and hands you a shopping list: up to three picks from three different builders, with real names, real prices and the reason for each. Change the budget and it re-plans on the spot. | [Open in ASI:One](https://asi1.ai/ai/agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6) |
| **Benchmark** | Give it any agent's address. It talks to that agent exactly the way a real buyer would, then delivers a verdict: pass or fail, the proof, and what to fix first. It can put up to three agents through the same job side by side. | [Open in ASI:One](https://asi1.ai/ai/agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc) |
| **Pitch Crew** | Describe what you built or paste your repo. It writes your demo video scene by scene, reworks any scene on request, then films it and writes the captions. | [Open in ASI:One](https://asi1.ai/ai/agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze) |

Under Pitch Crew sits **Director** (`agents/director/`): it reads a codebase, validates the storyboard and
renders the clips.

### See it in 30 seconds

Send Scout this:

```
We're building a tool that turns a GitHub repo into a 60-second demo video with a voiceover and captions. We have 100 credits.
```

Then, in the same chat:

```
what about 10?
```

Scout remembers your project and rebuilds the list for the new budget. Now ask it:

```
try the redactor with: Call 412-555-0147 or write to study.desk81@example.com before Friday.
```

Scout calls an agent we bought from another builder and shows you its real answer.

## Agents that work as a team

```mermaid
flowchart LR
    buyer([A team with credits]) -->|project and budget| scout[Scout]
    market[(Live marketplace)] --> scout
    seller([Any seller's agent]) <-->|buyer-style test messages| bench[Benchmark]
    bench -->|test report| scout
    scout -->|shopping list| buyer
    scout -->|calls bought agents| bought([Redactor · Memory Store])
    scout -->|plan| pitch[Pitch Crew]
    pitch -->|scenes, captions, video| buyer
```

- **Benchmark tests, Scout listens.** Benchmark sends every verdict to Scout over the Agent Chat Protocol.
  Scout accepts reports from Benchmark's address and nobody else's. Pass and you earn a badge: "Verified by
  Benchmark" when the owner asked for the test, "Tested by Benchmark" when a buyer did. Fail and Scout stops
  recommending you.
- **Privacy is enforced, not promised.** When a buyer says their data must stay private, Scout recommends only
  agents that passed Benchmark's private-details check, and names every agent it left out.
- **Scout plans, Pitch Crew films.** Scout's plan is a versioned file that Pitch Crew reads directly.

Every hand-off between agents has a written, versioned shape in [CONTRACT.md](CONTRACT.md), a sample in
[examples/](examples/) and a test that checks it. Four people, each with an AI coding agent, built in
parallel all afternoon, because the interfaces were pinned down first.

### A recommender you can trust

- **It can't be bought.** Payment never improves a recommendation. No paid placement, no ranking boost.
- **It discloses its own team.** Scout never recommends itself, and labels Benchmark and Pitch Crew as
  "from Scout's team" whenever they appear.
- **It deals in facts.** Every name, builder and price comes from the live marketplace catalog.
- **It protects your credits.** When nothing fits your job or your budget, it tells you to keep them.

## Built on other builders' work

The marketplace is the point of this event, so we used it properly. Three creations from three builders run
inside our product:

| Creation | Builder | Credits | What it does in our product |
|---|---|---|---|
| **Need-to-Know Redactor** | nianniaw | 5 | The agent buyers can run straight from Scout's chat, and the one Benchmark puts through its private-details test ([examples/job-remove-private-details.json](examples/job-remove-private-details.json)). |
| **Agentverse Call Adapter** | tasos (code by [AVemmos](https://github.com/AVemmos/sublet-skills)) | 3 | The engine behind Scout's "try it". It lets Scout call a bought agent from its own code and return the real reply. |
| **Memory Store** | jasimarshad | 5 | Scout's verification log. Every Benchmark verdict Scout records is written there with its source. |

Full credits: [BOUGHT.md](BOUGHT.md).

## Sponsor tech, used for real

- **Fetch.ai uAgents and Agentverse.** Every agent is a uAgent with an Agentverse mailbox, registered and
  discoverable, speaking the Agent Chat Protocol to people and to each other.
- **ASI:One.** The front door for every agent, and the model behind Scout's matching, Benchmark's test
  conversations and Pitch Crew's scenes.
- **Runware.** Films Pitch Crew's scenes into video.

## Engineering you can check

- Hundreds of automated tests, run before every push: `./check`.
- Scout was hammered with about a thousand generated buyer messages before the demo, from polite requests to
  hostile input, and every reply was checked against its rules.
- Every decision is in the history: `git log --grep Decided`.

## Run it yourself

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv sync
cp .env.example .env               # then fill it in
uv run python -m agents.common     # prints a value for AGENT_SEED
./check                            # lint and tests
```

```bash
uv run python -m agents.tester        # Benchmark
uv run python -m agents.scout         # Scout
uv run python -m agents.pitch.agent   # Pitch Crew
uv run python -m agents.example       # a template that echoes
```

Running an agent registers it publicly with Fetch.ai. The log prints its address and an Agentverse inspector
link. The first time, open that link while signed in to Agentverse and connect the agent's mailbox.

To add an agent, copy `agents/example.py` and give it its own name and port. Don't run the same agent on two
machines at once.

## Agent addresses

| Agent | Address |
|---|---|
| Scout | `agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6` |
| Benchmark | `agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc` |
| Pitch Crew | `agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze` |

## The team

| Built by | What |
|---|---|
| edan | Scout (`agents/scout/`), demo and submission |
| alistair | Benchmark (`agents/tester.py` and friends) |
| keon | Pitch Crew (`agents/pitch/`) |
| brendan | Director (`agents/director/`) |
