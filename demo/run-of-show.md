# Run of show

Delivery owner: edan (`demo/`, `BOUGHT.md`). Brendan may take delivery later. Clock is Pacific, today. Deadline 18:00. Speak from [script.md](script.md). Frame from [shot-list.md](shot-list.md).

Write real names, prices, and addresses only after they are on screen or in a file. The fixture addresses in `examples/plan.json` are fake.

## 13:45 · Listings live

- [ ] Benchmark, Scout, and Pitch Crew are registered on Agentverse, mailbox connected, and findable on ASI:One.
- [ ] Each listing is on the [marketplace](https://hackathons.crewbasecollective.com/marketplace): name, description, type, price. Put the test prompt, the agent address, and how to connect in the description.
- [ ] Prices: Benchmark 10 credits (alistair), Scout free (edan, copy in [listing-scout.md](listing-scout.md)), Pitch Crew 15 credits (keon).
- [ ] Agent addresses go in the table in the repo README. Leave a cell blank until that agent has printed its address.

## 14:00–15:00 · Buy three creations

Buy from three different creators. Two listings by one person count as one creator. Purchase is a request: the creator approves before it is in the library. Record the price they approved.

Target: two summarizer agents, plus one voice or caption skill. If a listing is not a summarizer, or not a voice or caption skill, write what it actually is.

For each purchase, add one row to `BOUGHT.md`:

- [ ] Creation (the listing's name)
- [ ] Creator
- [ ] Price in credits
- [ ] What it does for us

Slots:

- [ ] Summarizer A → `<seller A name>`, `<creator A>`, `<price A>`
- [ ] Summarizer B → `<seller B name>`, `<creator B>`, `<price B>`
- [ ] Voice or caption skill → `<skill name>`, `<creator C>`, `<price C>`

## After the purchases · Benchmark, then Scout's catalog

Run Benchmark only on agents whose owner agreed.

```bash
uv run python -m agents.tester <agent address> --claim "<what it says it does>" --out report.json
```

- [ ] One `test.report@1` per bought agent. Keep the path. That path is `<from reports/….json>` in the script.
- [ ] Fill `agents/scout/catalog.json`. One object per agent. Keys: `name`, `agent`, `price`, `creator`, `claim`, `report`. `price` is the approved listing price, an integer. `agent` matches the `agent` field inside the report. `report` is the path to that JSON.
- [ ] Scout's recommendation uses those prices. Payment never improves a recommendation.

## 15:00–16:30 · One live pass

- [ ] Walk the five steps in [script.md](script.md) once, in ASI:One.
- [ ] Write the measured result into the script placeholders: `<selected agent and price, or no purchase>`, then `<new cap>` and `<new selected, or none>`.
- [ ] Pitch Crew returns script and captions. Play the clip only when `pitch.delivery@1` status is ready.

## 16:30 · Backup recording

- [ ] Record the full three minutes from [shot-list.md](shot-list.md).
- [ ] Credits at 2:30 are the three names in `BOUGHT.md`, spoken.
- [ ] Save this cut even if a later export is still rendering.
- [ ] Play it back once: links readable, note masked, prices match the catalog, cap change visible, captions readable, three creators named.

## 17:45 · Submit

Submit on the [hackathon site](https://hackathons.crewbasecollective.com/) before 18:00. Track: Agent-to-Agent Communication. Paste from [submission.md](submission.md) after the placeholders are filled. Leave all three agents running.

Submission checklist (from the repo README):

- [ ] 3+ uAgents, registered on Agentverse and findable on ASI:One
- [ ] Addresses in the agent table in the repo README
- [ ] Listed on the [marketplace](https://hackathons.crewbasecollective.com/marketplace) with a description, test prompt, connection instructions and price
- [ ] Creations from 3 different people, credited in BOUGHT.md
- [ ] Judges can open this repo
- [ ] 2-3 minute demo video
- [ ] Submitted on the [hackathon site](https://hackathons.crewbasecollective.com/) with track and challenges
