# Demo script v2 (draft, 3:00)

DRAFT for a new story. [script.md](script.md) stays the agreed script until the humans replace it.

Spoken at about 150 words a minute. Say a placeholder only after the live screen shows it. Code blocks are typed into ASI:One, not read aloud. Italic lines are cues for the driver, not spoken. Leave sample agents in `examples/plan.json` off screen.

Facts on screen when each hand-off lands: `scout.plan@3`, `test.report@2`, `pitch.delivery@1`.

## 0:00–0:20 · The problem

Every team at this hackathon has to buy three creations, from three different builders. The marketplace has dozens of listings. Nobody has time to read them all. We are one builder, with one project and one credit budget. Three agents hand the work off. Scout, then Benchmark, then Pitch Crew.

## 0:20–1:10 · Scout

Scout is Edan's agent. In ASI:One we paste a real project description and a credit budget.

```
<project description>

Credit budget: <credit budget>
Pick up to three creations from three different builders.
```

Scout answers with a shopping list of up to three picks, from three different creators. Each pick shows the real name, the real price, a badge, and a fit reason. The badge is Verified or Not tested. Under the list, the total cost and the credits left. Pick one: `<pick 1 name, creator, price>`, badge `<Verified or Not tested>`, fit `<pick 1 fit>`. Pick two: `<pick 2 name, creator, price>`, badge `<Verified or Not tested>`, fit `<pick 2 fit>`. Pick three, only if Scout listed one: `<pick 3 name, creator, price>`, badge `<Verified or Not tested>`, fit `<pick 3 fit>`. Total `<total cost>`. Credits left `<credits left>`.

Same conversation. We change the budget. The badges stay as they were.

```
Change the budget to <new budget> credits. Same project.
```

The list changes. What changed: `<what changed>`. New total `<new total cost>`. Credits left `<new credits left>`.

## 1:10–1:55 · Benchmark

Is that pick any good? Benchmark is Alistair's agent. It tests one pick live, the way a customer would. Only an agent whose owner agreed. It is a short check by an AI customer.

```
Test <pick address>. It <claim from that listing>. The owner agreed.
```

*Cue: wait until the report is on screen before reading `<pass or fail>` or `<from Benchmark's report>`.*

Benchmark returns a pass or fail, the proof, and what to fix first. Result: `<pass or fail>`. Fix first: `<from Benchmark's report>`. Benchmark sends that report to Scout, agent to agent. We ask Scout again, same project, same budget.

```
Same project. Budget: <budget now on screen>. Update <pick name> from Benchmark's report.
```

Keep both chats in view while the report lands. The tested pick now shows Verified by Benchmark. Point at `<pick name>`. The other badges stay as they were. Claim a pass only when the report on screen says passed.

## 1:55–2:35 · Pitch Crew

Pitch Crew is Keon's agent. It takes Scout's plan and Benchmark's result. We hand both over in ASI:One.

```
Scout's plan and Benchmark's result for this project.

Plan: <scout.plan@3 from this chat>
Report: <from Benchmark's report>
Walkthrough: <permitted recording, or none>
```

Pitch Crew returns the script and the captions. A pending or failed job stays on the script and the captions. The clip plays only when status is ready. Status: `<pending, ready, or failed>`. The line to point at is the one that names Scout's picks. Point at the choice in the script: `<choice line from the script>`. Captions: `<captions path or blank>`. Script and captions are the delivery.

*Cue: when status is ready, stop speaking and play the clip through about 2:35. When status is pending or failed, hold on the script and the captions. A clip path, `<video path or url, or blank>`, is on screen only in the ready case.*

## 2:35–3:00 · Credits

We bought three creations from three builders. Scout chose the ones on that shopping list. Read each creator from BOUGHT.md once the row is on screen. First, `<pick 1 name, creator, price>`. Second, `<pick 2 name, creator, price>`. Third, `<pick 3 name, creator, price>`. The track is Agent-to-Agent Communication. The agents are Fetch.ai uAgents, on Agentverse, and the chat is ASI:One. Payment never improves a recommendation.

*Cue: if Scout listed fewer than three, say so, and read the other purchase from BOUGHT.md as one Scout did not choose: `<from BOUGHT.md, not a Scout pick>`.*

## Word count

Spoken words: **422**. Code blocks and italic cues are not counted. Each placeholder counts as one word until the live screen replaces it.

| Section | Spoken words |
|---|---|
| 0:00–0:20 | 50 |
| 0:20–1:10 | 126 |
| 1:10–1:55 | 110 |
| 1:55–2:35 | 79 |
| 2:35–3:00 | 57 |
