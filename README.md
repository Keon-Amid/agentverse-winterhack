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

```bash
uv sync && cp .env.example .env      # fill in .env
./check                              # lint and tests
uv run python -m agents.scout        # or agents.tester, agents.pitch.agent
```

The first time you run an agent, open the Agentverse link it prints and connect its mailbox, or nobody can
reach it.

Interfaces between the agents are versioned in [CONTRACT.md](CONTRACT.md).

## Team

edan (Scout) · alistair (Benchmark) · keon (Pitch Crew) · brendan (Director, the video engine)

<details>
<summary>Agent addresses</summary>

- Scout: `agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6`
- Benchmark: `agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc`
- Pitch Crew: `agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze`

</details>
