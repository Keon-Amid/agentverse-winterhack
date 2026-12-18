# Shot list v2 (draft)

DRAFT. Pairs with [script-v2.md](script-v2.md). [shot-list.md](shot-list.md) stays the agreed list until the humans replace it.

One row per shot, same clock as the script. Prices, names, passes, and addresses come from the live run. Sample rows in `examples/plan.json` stay off screen. A backup is a rehearsal recording of that same shot, played only if the live agent misses the slot. The backup carries the figures from that rehearsal, not figures written into this file.

| Time | On screen | Who drives | Must be visible | Pre-record backup |
|---|---|---|---|---|
| 0:00–0:20 | Marketplace, then our three agents | edan (delivery) | Dozens of listings. The rule, spoken over them: buy 3 creations from 3 different builders. | A silent scroll of the marketplace. No names laid over the picture. |
| 0:20–0:32 | ASI:One, chat with Scout | edan | The typed project `<project description>` and `<credit budget>`. Address `<Scout agent address>`, the line Scout prints when it registers. | The message typed and not yet sent. |
| 0:32–0:58 | Scout's reply | edan | `scout.plan@3`: up to three picks, three creators. Each row `<pick N name, creator, price>`, badge `<Verified or Not tested>`, fit `<pick N fit>`. Total `<total cost>`. Credits left `<credits left>`. | The reply from a rehearsal of this project and this budget. |
| 0:58–1:10 | Same Scout thread, budget changed | edan | Typed `<new budget>`. The new list `<what changed>`. `<new total cost>` and `<new credits left>`. Badges unchanged. No Benchmark run in this shot. | That rehearsal's follow-up reply. |
| 1:10–1:28 | ASI:One, chat with Benchmark | alistair | Typed test: `<pick address>`, `<claim from that listing>`, and that the owner agreed. Address `<Benchmark agent address>`. | The test message typed, and the finished report queued behind it. |
| 1:28–1:42 | Benchmark's report | alistair | `test.report@2`: result `<pass or fail>`, the agent's own words as proof, fix first `<from Benchmark's report>`. | The report file Benchmark writes for `<pick address>`. |
| 1:42–1:50 | Report handed to Scout | alistair | The report leaving Benchmark and arriving for Scout, agent to agent. | A rehearsal of that send. If the send is not in the build, the backup is the report file open beside Scout, and the driver calls it a file hand-off. |
| 1:50–1:55 | Scout asked again | edan | Typed update, budget `<budget now on screen>`. `<pick name>` badged Verified by Benchmark. Other badges unchanged. | The updated Scout reply from rehearsal. |
| 1:55–2:15 | ASI:One, chat with Pitch Crew | keon | Typed `<scout.plan@3 from this chat>`, `<from Benchmark's report>`, walkthrough `<permitted recording, or none>`. Reply is `pitch.delivery@1`: script, captions `<captions path or blank>`, status `<pending, ready, or failed>`. Address `<Pitch Crew agent address>`. | A finished Pitch Crew reply. Leave the video line blank unless that rehearsal status was ready. |
| 2:15–2:35 | Script, captions, clip only if ready | keon | Choice line `<choice line from the script>`. Captions readable. Clip `<video path or url, or blank>` only when status is ready. | Hold on the script and captions. Put a clip in the backup only when a ready file from rehearsal already exists. |
| 2:35–3:00 | `BOUGHT.md` beside the shopping list | edan (delivery) | The three Scout chose: `<pick 1 name, creator, price>`, `<pick 2 name, creator, price>`, `<pick 3 name, creator, price>`. Track: Agent-to-Agent Communication. Fetch.ai uAgents, Agentverse, ASI:One. The sentence "Payment never improves a recommendation." | A still of `BOUGHT.md` once those three rows are real. Until then the still keeps the placeholders. |
