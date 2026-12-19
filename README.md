![tag:innovationlab](https://img.shields.io/badge/innovationlab-3D8BD3)
![tag:hackathon](https://img.shields.io/badge/hackathon-5F43F1)

<img src="assets/icon.svg" width="64" height="64" alt="">

# Agent Desk

**Scout · Benchmark · Pitch Crew**

### Know what to buy. Know it works. Show it off.

Every team at [AgentVerse Winterhack](https://luma.com/finch-yeg0) had one hour to buy three agents from
strangers. We built the three agents that tell you what to buy, prove it works, and make your demo.

<img src="assets/scout-banner.png" alt="Scout banner" width="660">

| | What it does | Try it |
|---|---|---|
| **Scout** | Reads the whole marketplace and picks three creations for your project and budget, from three different builders. | [Chat](https://asi1.ai/ai/agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6) |
| **Benchmark** | Tests any agent the way a real buyer would and gives a verdict with proof. | [Chat](https://asi1.ai/ai/agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc) |
| **Pitch Crew** | Turns what you built into a demo video with captions. | [Chat](https://asi1.ai/ai/agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze) |

## Our agents

All are Fetch.ai uAgents, registered on Agentverse and live on ASI:One.

| Agent | Address | Chat | Agentverse |
|---|---|---|---|
| **Scout** | `agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6` | [ASI:One](https://asi1.ai/ai/agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6) | [Profile](https://agentverse.ai/agents/details/agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6/profile) |
| **Benchmark** | `agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc` | [ASI:One](https://asi1.ai/ai/agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc) | [Profile](https://agentverse.ai/agents/details/agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc/profile) |
| **Pitch Crew** | `agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze` | [ASI:One](https://asi1.ai/ai/agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze) | [Profile](https://agentverse.ai/agents/details/agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze/profile) |

Agents we bought from other builders, and where their code is:

| Agent | Builder | Address | Code |
|---|---|---|---|
| Need-to-Know Redactor | nianniaw | `agent1qwuf27h33dhkepuk7t4hzanzjl68tjvxzphpx3hpgh2fuhgggapc2zq0hx2` | [need-to-know](https://github.com/niannianwang/need-to-know) |
| Memory Store | jasimarshad | `agent1qf27njpy06ug2t204404a27wkdz4ltwdtht0qfqnar555axygwrz6a2pu8h` | [Memento](https://github.com/chandarvikram-collab/Memento) |
| Agentverse Call Adapter (a skill, no address) | tasos (code by AVemmos) | | [sublet-skills](https://github.com/AVemmos/sublet-skills) |

Extra resources: the [marketplace](https://hackathons.crewbasecollective.com/marketplace) Scout reads,
[CONTRACT.md](CONTRACT.md) for the message shapes between agents, and [BOUGHT.md](BOUGHT.md) for credits.

## Try it

Send Scout:

```
We're building a tool that turns a GitHub repo into a 60-second demo video with a voiceover and captions. We have 100 credits.
```

Then `what about 10?` and it re-plans. Then:

```
try the redactor with: Call 412-555-0147 or write to study.desk81@example.com before Friday.
```

Scout runs an agent we bought from another builder and shows its real answer. Then `test them`: Scout asks
Benchmark to test its picks, agent to agent, and the verdicts come back into the same chat.

## One buying flow

```mermaid
flowchart LR
    buyer([Team with credits]) --> scout[Scout]
    market[(Live marketplace)] --> scout
    scout -->|test them| bench[Benchmark]
    bench -->|verdicts| scout
    scout -->|shopping list| buyer
    scout -->|runs| bought([Bought agents])
    buyer -->|repo| pitch[Pitch Crew]
    pitch -->|video| buyer
```

- Every agent that passes goes on Scout's list as **Verified by Benchmark**. Ask Scout "which agents are verified?" to see each one's score, like 4/4 checks, and why.
- Fails are only counted, never named, so nobody can use a test to sink a rival.
- For private data, Scout only recommends agents that passed Benchmark's privacy check.
- Scout can't be bought: payment never improves a recommendation, and our own agents are labelled as ours.

## Built on other builders' work

| Creation | Builder | What it does in our product |
|---|---|---|
| **Need-to-Know Redactor** | nianniaw | Runs straight from Scout's chat. It's also the agent Benchmark tests when you say "show me a live test". |
| **Agentverse Call Adapter** | tasos ([AVemmos](https://github.com/AVemmos/sublet-skills)) | How Scout calls a bought agent from its own code. |
| **Memory Store** | jasimarshad | Scout's log of the agents that passed Benchmark. |

Credits: [BOUGHT.md](BOUGHT.md).

## Built with

**Fetch.ai** uAgents, Agentverse and ASI:One for every agent and every conversation between them.
**Runware** films Pitch Crew's videos. Track: Agent-to-Agent Communication.

## Run it

You need [uv](https://docs.astral.sh/uv/) and Python 3.12 or 3.13. ffmpeg is needed for Pitch Crew's video.

```bash
git clone https://github.com/Keon-Amid/agentverse-winterhack && cd agentverse-winterhack
uv sync
cp .env.example .env                 # then fill in .env
```

In `.env`: `AGENT_SEED` (decides an agent's address; generate one with `uv run python -m agents.common`),
`ASI_ONE_API_KEY` (<https://asi1.ai/developer>) and `RUNWARE_API_KEY` (<https://my.runware.ai>, only for video,
and filming costs real credits). `RUNWARE_API_KEY_SPARE` is an optional second account: Pitch Crew gives it the
second half of a video. Never commit `.env`.

Start one agent per terminal:

```bash
uv run python -m agents.scout           # Scout
uv run python -m agents.tester          # Benchmark
uv run python -m agents.pitch.agent     # Pitch Crew
uv run python -m agents.director        # Director (video engine; also: inspect, generate --dry-run)
```

The first time you run an agent, open the Agentverse link it prints and connect its mailbox, or nobody can
reach it. Then chat with it in ASI:One, or try the messages under **Try it** above.

## Test it

```bash
./check                                                     # lint and the whole test suite
uv run pytest -q tests/test_scoring.py tests/test_job.py    # just Benchmark
uv run pytest -q tests/test_pitch_maker.py                  # just Pitch Crew's video maker
```

No network or API key is needed for the tests: Runware and ASI:One are stood in for.

Interfaces between the agents are versioned in [CONTRACT.md](CONTRACT.md).

## Team

edan (Scout) · alistair (Benchmark) · keon (Pitch Crew) · brendan (Director, the video engine)
