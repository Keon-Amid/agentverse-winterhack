<img src="assets/icon.svg" width="64" height="64" alt="">

# AgentVerse Winterhack

Our project for [AgentVerse Winterhack](https://luma.com/finch-yeg0), Dec 18 2026. **Submission: 6:00 PM.**
The idea, owners and interfaces live in [CONTRACT.md](CONTRACT.md).

## Set up

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv sync
cp .env.example .env               # then fill it in
uv run python -m agents.common     # prints a value for AGENT_SEED
./check                            # lint and tests
```

## Run an agent

```bash
uv run python -m agents.tester        # Benchmark
uv run python -m agents.scout         # Scout
uv run python -m agents.pitch.agent   # Pitch Crew
uv run python -m agents.example       # a template that echoes
```

This registers the agent publicly with Fetch.ai. The log prints its address and an Agentverse inspector link. The first time, open that link while signed in to Agentverse and connect the agent's mailbox, or ASI:One can't reach it.

To add an agent, copy `agents/example.py` and give it its own name and port. Don't run the same agent on two machines at once.

## Our agents

| Agent | Address | What it does |
|---|---|---|
| Benchmark | `agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc` | Tests agents like a customer would, or gives several the same job, and reports what broke |
| Scout | `agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6` | Recommends marketplace agents for a job or project and a budget, using Benchmark's results |
| Pitch Crew | `agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze` | Writes your demo video as scenes in chat and changes them until you like it; captions and listing text on request |

Try one now: open `https://asi1.ai/ai/<address>` and ask it what it does.

Purchased creations and credits: [BOUGHT.md](BOUGHT.md).

## Submission checklist

- [ ] 3+ uAgents, registered on Agentverse and findable on ASI:One
- [ ] Addresses in the table above
- [ ] Listed on the [marketplace](https://hackathons.crewbasecollective.com/marketplace) with a description, test prompt, connection instructions and price
- [ ] Creations from 3 different people, credited in BOUGHT.md
- [ ] Judges can open this repo
- [ ] 2-3 minute demo video
- [ ] Submitted on the [hackathon site](https://hackathons.crewbasecollective.com/) with track and challenges
