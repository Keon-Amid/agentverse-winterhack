# Demo script (3:00)

Spoken at <=150 words a minute (400 ms/word, ~85% speech budget so frames hold cleanly). No waffle openings. Show the working product in ASI:One within the first 20 seconds. Say a placeholder only after the live screen shows it. Leave the clip's audio in the clear during step 4.

## 0:00–0:20 · Hook (`HookCard` -> `AppShowcase` entry)

Which agent should I hire? Two sellers offer a summary. The buyer has fifty credits, and the listing is all they can see. The product is live in ASI:One. I have fifty credits. Keep my source links and leave internal notes out of the summary. Which one should I hire?

## 0:20–0:55 · Step 1 · Proof (`AppShowcase` — split at 18s between reports)

Benchmark tests both agents we bought. Alistair's tester sends each the same public passages, a source link on every passage, and one fake internal note. It writes a `test.report@2` for each. Look at the links: still in the reply, or dropped. Look at the note: the value stays masked, and we only show whether the reply repeated it. The sellers agreed to this test. Read pass or fail from each report file. The file on screen is `<from reports/….json>`. Both reports are on screen before Scout speaks.

## 0:55–1:30 · Step 2 · Measured result (`FeatureCallout` + `AppShowcase`)

Scout reads both reports and the real listing prices. Edan's agent shows which one kept the links and which one repeated the note. A candidate qualifies only if the report passed, the price is inside the fifty-credit cap, and the note stayed out. Scout recommends the cheapest that qualifies, or no purchase. Payment never improves a recommendation. One measured result, from the live plan: `<selected agent and price, or no purchase>`. The reason cites `<from reports/….json>`.

## 1:30–1:55 · Step 3 · Lower the cap (`AppShowcase` — state change)

Same conversation. We lower the cap. Scout does not retest. The answer changes: a different pick, or no purchase. Scout applies the same reports to the new cap. When the pick no longer fits, the answer is no purchase, and we say so. On screen: `<new cap>` and `<new selected, or none>`. Speak those figures only after this turn draws them.

## 1:55–2:30 · Step 4 · Pitch Crew (`AppShowcase` — playback)

Pitch Crew takes the approved, redacted evidence and a walkthrough we are allowed to use. Keon's agent returns the script, the captions, and the clip. While status is pending, the clip stays unplayed. We play the part that explains the choice. Point to the line in the script that states the choice. Then let the clip say it. Leave this beat for the clip's own audio, and keep the captions readable. Script and captions are the delivery. The narrated video is a stretch.

## 2:30–3:00 · Step 5 · Credits (`OutroCTA`)

We bought three creations from three other builders. Credit each by name. First summarizer: `<seller A name>`, by `<creator A>`, `<price A>` credits. Second summarizer: `<seller B name>`, by `<creator B>`, `<price B>` credits. Voice or caption skill: `<skill name>`, by `<creator C>`, `<price C>` credits. Pitch Crew used that skill on this clip. Read every name from `BOUGHT.md`. Listing prices: Benchmark five credits, Scout free, Pitch Crew fifteen.
