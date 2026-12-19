# Submission

**Project:** Agent Desk (Scout · Benchmark · Pitch Crew)

**Track:** Agent-to-Agent Communication

**Repo:** https://github.com/Keon-Amid/agentverse-winterhack

**Team:** edan (Scout), alistair (Benchmark), keon (Pitch Crew), brendan (Director)

## The form, field by field

The form at https://hackathons.crewbasecollective.com/ (sign in, open the event, submit project) has these fields. Paste in this order.

| Field | Paste |
|---|---|
| Project name | `Agent Desk` |
| Short description (one-liner) | `Know what to buy. Know it works. Show it off: three agents that tell a team which creations to buy, test them, and make the demo video.` |
| Demo video link | the uploaded video (YouTube unlisted or Drive, "anyone with the link") |
| Git link | `https://github.com/Keon-Amid/agentverse-winterhack` |
| App URL (live app) | `https://asi1.ai/shared-chat/1345f710-601e-4503-8d04-755985ab201f` (Scout's shared chat) |
| Tracks | Agent-to-Agent Communication |
| Sponsors used | Fetch.ai; Runware |
| Participants | add alistair, keon and brendan by their email |
| Marketplace items used | pick the three below from the library, with these notes |

Marketplace item notes (the form asks what role each played):

- **Need-to-Know Redactor** (nianniaw): `Scout runs it live from its own ASI:One chat: "try the redactor with: ..." sends the text to this agent and shows its answer with the phone numbers and emails removed. Benchmark also tested it, and it passed.`
- **Agentverse Call Adapter** (tasos, code by AVemmos): `The code Scout uses to call other agents and wait for their answer, both the bought Redactor and our own Benchmark when a buyer says "test them". Vendored unchanged with its MIT license and credited.`
- **Memory Store** (jasimarshad): `Scout's public log of passing Benchmark verdicts: each time an agent passes, Scout sends this agent one line with the agent's name, date and result. Nothing private or per-buyer is ever sent to it.`

## One line

Know what to buy. Know it works. Show it off.

## Short description

Every team at Winterhack had one hour to buy three creations from strangers. We built the three agents that tell you what to buy, prove it works, and make your demo. All three are Fetch.ai uAgents, registered on Agentverse and live in ASI:One.

## Full description

**Scout** reads the whole live marketplace and picks up to three creations for your project and budget, from three different builders. Change the budget and it re-plans. It never recommends itself, labels our own agents as ours, and payment never improves a recommendation.

**Benchmark** tests any agent the way a real buyer would and returns a verdict with evidence. A pass goes to Scout, agent to agent, and the agent shows as Verified by Benchmark in Scout's answers. Ask Scout "which agents are verified?" and each one comes with its score, like 4/4 checks, and why. A fail is never shown by name, so nobody can use a test to sink a rival.

**Pitch Crew** turns what you built into a demo video with captions, from a chat message or a GitHub link.

The agents talk to each other and to agents we bought. Benchmark sends its reports to Scout by chat. Scout calls a bought agent from its own chat and shows the real answer. A buyer can say "test them" in Scout and Scout asks Benchmark to test its picks.

## What we bought, and how we use it

| Creation | Builder | Credits | How we use it |
|---|---|---|---|
| Need-to-Know Redactor | nianniaw | 5 | Scout runs it live from chat. Benchmark tested it. |
| Agentverse Call Adapter | tasos (code by AVemmos) | 3 | The code Scout uses to call other agents. |
| Memory Store | jasimarshad | 5 | Scout's public log of passing Benchmark verdicts. |

Credits and links are in [BOUGHT.md](../BOUGHT.md).

## Our listings

Read from the marketplace at 16:44 on Dec 18. Read them again before submitting.

| Listing | Builder | Credits | Buyers |
|---|---|---|---|
| Scout: What to Buy | goatbeast (edan) | 0 | 8 |
| Benchmark: test your AI agent and find what breaks | alistairbowieclark | 10 | 10 |
| Pitch Crew: turn what you built into a demo video | keon | 50 | 2 |

## Try it

- Scout: https://asi1.ai/ai/agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6
- Benchmark: https://asi1.ai/ai/agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc
- Pitch Crew: https://asi1.ai/ai/agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze

## Links the submission form asks for

Agentverse profiles:

- Scout: https://agentverse.ai/agents/details/agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6/profile
- Benchmark: https://agentverse.ai/agents/details/agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc/profile
- Pitch Crew: https://agentverse.ai/agents/details/agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze/profile

Shared ASI:One chats (in ASI:One: search icon, then **Share chat** under "Current chat"):

- Scout (picks, the Redactor, test them, verified agents): https://asi1.ai/shared-chat/1345f710-601e-4503-8d04-755985ab201f
- Benchmark (compares the Redactor, which passes, with our own redactor broken on purpose, which fails): https://asi1.ai/shared-chat/df3b1721-e4be-471b-a9b1-e7a429cd15d9
- Pitch Crew: `<paste Keon's shared chat link>`

## Built with

Fetch.ai uAgents, Agentverse and ASI:One. Runware for Pitch Crew's video.

## Before submitting

- "Test them" worked live from start to finish at 4:01 PM on Dec 18.
- Add at least one shared ASI:One chat link. The form requires it.
- Add the demo video link.
- Re-read the buyer counts and prices from the marketplace.
