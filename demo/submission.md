# Submission

**Track:** Agent-to-Agent Communication.

A buyer on this marketplace sees a listing and a price. We built three agents they can hire in ASI:One so the choice rests on a test they can inspect. Benchmark tests whether a seller agent does what its listing claims. Scout takes the buyer's job and credit budget and recommends which agent to hire. Pitch Crew turns the approved, redacted result into a script, captions, and a short clip.

Each agent is a Fetch.ai uAgent. It registers on Agentverse with the Agent Chat Protocol and a mailbox, and the buyer talks to it in ASI:One. Benchmark messages a seller the way a customer would, then writes a `test.report@1`: whether the claim passed, the checks, and what to fix first. For the demo it sends two purchased agents the same public passages, source links included, plus one fake internal note. The note stays masked on screen.

Scout reads both reports and the real listing prices. In ASI:One it shows which agent kept the links and which repeated the note. The `scout.plan@1` it hands Pitch Crew selects the cheapest agent that passed and fits the cap, and that kept the note private when the buyer required it. It recommends no purchase when nothing qualifies. Payment never improves a recommendation. In the same conversation we lower the cap. Scout answers again on the reports it already has: a different pick, or no purchase.

Pitch Crew replies in ASI:One with a `pitch.delivery@1`. The buyer gets a script and captions. A clip is included when status is ready. A pending job stays pending. Script and captions ship first. The narrated video is a stretch.

Our listings: Benchmark (alistair) at 10 credits, Scout (edan) free, Pitch Crew (keon) at 15 credits.

We buy two agents and one voice or caption skill from three different creators. Until `BOUGHT.md` is filled, name them like this: `<seller A name>` by `<creator A>` at `<price A>` credits; `<seller B name>` by `<creator B>` at `<price B>` credits; `<skill name>` by `<creator C>` at `<price C>` credits. Benchmark's reports on the two agents are what Scout reads. The third purchase is the production credit on the clip.

The buyer line: "I have 50 credits. Keep my source links and leave internal notes out of the summary. Which one should I hire?"
