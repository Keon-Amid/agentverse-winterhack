# Shot list

One row per shot, same clock as [script.md](script.md). Every shot uses a `demo-video` scene type (`HookCard`, `AppShowcase`, `FeatureCallout`, `OutroCTA`) and cuts or reframes within 18 seconds. Prices, names, passes, and addresses come from the live run. Sample addresses in `examples/plan.json` stay off screen.

| Time | Scene type | On screen | Who drives | Must be visible |
|---|---|---|---|---|
| 0:00–0:20 | `HookCard` -> `AppShowcase` | ASI:One, buyer line typed into Scout | edan (delivery) | The product: the chat, the line "I have 50 credits. Keep my source links and leave internal notes out of the summary. Which one should I hire?" |
| 0:20–0:55 | `AppShowcase` (cut between report A and B) | Benchmark's two `test.report@2` files (`agents/tester.py`) | alistair | Source links in the passages and in each reply. Internal note masked. Pass or fail from `<from reports/….json>`. Both purchased agents, named. |
| 0:55–1:30 | `FeatureCallout` -> `AppShowcase` | Scout's reply and the `scout.plan@2` it hands to Pitch Crew | edan | Real listing prices. Which agent kept the links. Which repeated the note. One measured result: `<selected agent and price, or no purchase>`. Reason citing `<from reports/….json>`. |
| 1:30–1:55 | `AppShowcase` | Same ASI:One thread, cap lowered | edan | The budget change: `<new cap>`. The new answer: `<new selected, or none>`. No second test run. |
| 1:55–2:15 | `AppShowcase` | Pitch Crew's `pitch.delivery@1` reply | keon | Approved redacted evidence. Permitted walkthrough. Script and captions. Status. Clip path only when status is ready (`<video path or url, or blank>`). |
| 2:15–2:30 | `AppShowcase` | The part of the clip that explains the choice | keon | Clip audio and readable captions. If the clip is still pending, this shot stays on the script and captions. |
| 2:30–3:00 | `OutroCTA` | `BOUGHT.md` beside our three listings | edan (delivery) | Three credits by name: `<seller A name>` / `<creator A>` / `<price A>`; `<seller B name>` / `<creator B>` / `<price B>`; `<skill name>` / `<creator C>` / `<price C>`. Our prices: Benchmark 5, Scout free, Pitch Crew 15. |
