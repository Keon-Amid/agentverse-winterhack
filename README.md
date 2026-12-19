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
| **Pitch Crew** | Turns what you built into a demo video that shows the real project, with your own voice and captions. | [Chat](https://asi1.ai/ai/agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze) |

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

## Pitch Crew, in detail

Pitch Crew turns a project into a demo video, then puts your own voice on it. You give it a description, a
public GitHub link or a web address. It writes the video scene by scene, films it, and opens a voice booth
where the script lights up word by word while you record, karaoke style.

The rule it was built around: **a demo video shows the real project.** Real footage comes first. Runware
animates the scenes in between. Nobody invented, no stock people, no robots.

<img src="assets/pitch-crew-video.jpg" alt="Twelve scenes from the Agent Desk demo video" width="900">

Those are scenes from our own submission video. Pitch Crew made it and Keon narrated it in the booth:
[watch the 3-minute video](https://drive.google.com/file/d/18L1bQFYUADXZSX7zlVM7NtCWHTP1tB3d/view).

### How a video gets made

1. **You say what you built**, and how long the video should be: 15 seconds to 3 minutes.
2. **It reads the project.** For a GitHub link it reads the README, plus what Director's inspection finds
   in the code. On the owner's machine it can also read a private repo with that machine's own sign-in.
3. **It records the real product**, when there is one to record. See the three ways below.
4. **ASI:One writes the script**, six scenes at a time so a 3-minute script never times out. Each scene has
   the line to say and a headline of a few words. It only uses facts you gave it. If you gave few, it
   says so instead of making things up.
5. **You change it in plain words.** "Change scene 16" only touches scene 16, and scenes you didn't touch
   keep their footage, so nothing is filmed or paid for twice.
6. **It shows the price, then films** what needs filming with Runware, four clips at a time.
7. **You land in the voice booth**, where you record your voice, or let an AI voice read it, and export
   the finished video with captions.

### Three ways it gets real footage

| Your project is | What Pitch Crew does | Where |
|---|---|---|
| **A web app in a repo** | Clones it, runs `npm install` and its `dev`, `start` or `preview` script (and a separate `web`, `client` or `ui` script if the first has no page), or serves a static `index.html`. Then it opens the app in a hidden Chrome, scrolls, clicks its main buttons and records the screen. | Only on the machine Pitch Crew runs on, because starting a repo runs that repo's code. |
| **A live website** | Opens the public address, closes cookie banners and pop-ups, and records a click-through. | Anywhere, including for strangers in ASI:One chat. |
| **Agents, like ours** | Finds the agent addresses in your README, writes each agent a fitting first message from what the README says it does, sends it from Pitch Crew's own agent, and films the question and the real answer as a chat on screen. The screen says it is a real reply and how long it took. | Anywhere. |

The recorder drives Chrome through its DevTools connection, with no browser-automation library. It never
types into fields and never clicks buttons like delete, sign in, pay or upload.

ASI:One then decides which scenes each piece of footage fits. If it gives no answer, the words decide: each
recorded step goes to the scene that shares the most words with it. Between two product scenes the recording
keeps rolling, and a screen where nothing moves is never shown twice in a row.

You can also drop your own screen recording on any scene. A long one carries on through the next scenes by
itself.

### The scenes with no real footage

These are your own headline, animating in over a moving background that Runware films. Plain title cards
are the free choice.

<img src="assets/pitch-crew-runware.jpg" alt="Six headline scenes over Runware backgrounds" width="900">

### The voice booth

<img src="assets/pitch-crew-booth.jpg" alt="The voice booth: the video on top, the script lighting up below" width="900">

- The script is timed to the video. Each word fills in as it should be said, with a 3-2-1 count-in and a
  rehearsal mode.
- Record as many takes as you like and play each back in sync. The booth measures how long the microphone
  ran before the first video frame, so your voice lands where you said it.
- Turn the camera on and your face is recorded with your voice, then placed as a circle in the corner you
  pick.
- "Use an AI voice" adds a take read by Runware, one line at a time, each starting when its scene does. You
  can compare it with your own and keep either.
- "Make the video" exports an mp4 with the chosen voice, evened-out loudness and a caption track, plus the
  `.srt` file.

### In ASI:One chat

The whole job works in chat, with no page needed. Tell Pitch Crew what you built. It replies with the video
as scenes. Then:

- `make it 2 minutes`, `open with the problem`, `change scene 3` rewrite the script
- `film it` films it, adds an AI voice and captions, and sends a link to watch and download
- `captions` gives the caption file, and `listing` writes marketplace listing text
- `new` starts over

Each reply also links to the studio page, for people who want to swap in recordings or use the voice booth.

### Rules that keep it safe and cheap

- **You see the price before anything is filmed.** Pictures come first because they cost a fraction of a
  cent, and filming only starts when you ask.
- **Nothing is paid for twice.** A clip is stored under a name made from its picture, length and quality,
  so an unchanged scene is reused. A failed film keeps the clips that finished, and asking again films only
  the missing ones.
- **Strangers never run code here.** For people on the public link or in chat, a repo is never started, a
  private repo is never read, and only a public web address is opened. Every request that page makes is
  checked, so it can't reach this machine or its network.
- **Strangers share one filming budget** (1,000 seconds), so the page can't drain the account.

### What it can't do yet

- The recorder clicks but never types, so a product that needs typed input only shows what buttons reach.
- An agent's reply is the first message it sends back. A result that arrives as a second message is missed.
- The backgrounds Runware films for headline scenes look alike. They are abstract on purpose.
- ASI:One takes about 45 seconds per six scenes, so a 3-minute script takes about 3 minutes to write.
- The studio runs on one laptop. If it sleeps, the chat agent and the public link stop.

### Where the code is

| File | What it does |
|---|---|
| `agents/pitch/agent.py` | The uAgent in ASI:One: scenes, changes, `film it`, captions, listing |
| `agents/pitch/maker.py` | Writes the scenes with ASI:One, and the Runware client |
| `agents/pitch/studio.py`, `maker.html`, `studio.html` | The video maker page and the voice booth |
| `agents/pitch/tour.py` | Starts a project and records the real screen in Chrome |
| `agents/pitch/talk.py` | Films real answers from a project's agents |
| `agents/pitch/cards.py` | Headlines, title cards and the animation over Runware footage |
| `agents/pitch/timing.py`, `media.py` | Word timing for the booth, and every ffmpeg step |
| `agents/pitch/share.py`, `public.py` | The public watch page, and what strangers may do |

## How we use Runware

Runware does every piece of generation in Pitch Crew. We use four parts of its API, all through one small
client in [`agents/pitch/maker.py`](agents/pitch/maker.py).

| Runware capability | Model | What Pitch Crew does with it |
|---|---|---|
| **Text to image** (`imageInference`) | `bfl:flux@3-image-klein` | Draws a picture for every scene before any video is made, so you approve a storyboard that costs about a tenth of a cent a picture. |
| **Reference images** (`inputs.referenceImages`) | `bfl:flux@3-image-klein` | Draws later scenes from the first scene's picture, so a character keeps the same face and clothes. Without it we got three different people in three scenes. |
| **Image to video** (`videoInference` with `inputs.frameImages`) | `lightricks:ltx@2.3` | Films each scene starting from its approved picture, so the video matches the storyboard. Clips are 3 to 10 seconds, one per scene. |
| **Text to speech** (`audioInference`) | `fishaudio:s2.1@pro` | Reads the script one line at a time, and each line is placed where its scene starts. This is the AI voice in the booth and in chat. |

How we get the most out of it:

- **Three looks, priced from our own test clips.** LTX 2.3 fast at 720p cost us $0.03 a second, LTX 2.3 at
  720p $0.04, and 1080p $0.12. Every video uses LTX 2.3 at 720p. A 3-minute video filmed end to end is
  about $7.20.
- **Exact costs, not estimates.** Every request asks Runware for its cost (`includeCost`), and the studio
  adds it to the video's running total. The price on the Film button comes from the same numbers.
- **Long jobs done properly.** Video and speech run as background tasks that we poll with `getResponse`.
  A dropped connection while polling is retried, because asking is free. A paid request is never resent.
- **Two accounts as one.** Work alternates between two Runware keys. If one is out of credit or refuses,
  the other takes the request, which can't pay twice because a refused request did no work.
- **Runware never sees the headline.** We learned this the hard way: given the words, the video model drew
  them into the background as gibberish. It now gets only a description of abstract motion.
- **Runware is not asked to fake the product.** The app on screen is always a real recording. Runware makes
  what a recording can't: the storyboard, the motion between scenes and the voice.

What we used on hackathon day, from [`demo/pitch-crew-usage.json`](demo/pitch-crew-usage.json), which was
read from Runware's account API and the studio's own files at 8:21 PM:

| | |
|---|---|
| Runware spend across both accounts | $40.00 |
| Video clips filmed | 96 |
| Pictures drawn | 182 |
| Videos put together | 16 |
| Videos exported with a voice | 10 |
| Scripts written | 32, with 192 scenes |

Our submission video is 3:00 long in 22 scenes: 9 are real footage, 11 are headlines over Runware
backgrounds and 2 are title cards.

## Built on other builders' work

| Creation | Builder | What it does in our product |
|---|---|---|
| **Need-to-Know Redactor** | nianniaw | Runs straight from Scout's chat. It's also the agent Benchmark tests when you say "show me a live test". |
| **Agentverse Call Adapter** | tasos ([AVemmos](https://github.com/AVemmos/sublet-skills)) | How Scout calls a bought agent from its own code. |
| **Memory Store** | jasimarshad | Scout's log of the agents that passed Benchmark. |

Credits: [BOUGHT.md](BOUGHT.md).

## Built with

**Fetch.ai** uAgents, Agentverse and ASI:One for every agent and every conversation between them. ASI:One
also writes Pitch Crew's scripts. **Runware** draws, films and voices Pitch Crew's videos: see
[How we use Runware](#how-we-use-runware). Track: Agent-to-Agent Communication.

## Run it

You need [uv](https://docs.astral.sh/uv/) and Python 3.12 or 3.13. ffmpeg is needed for Pitch Crew's video.

```bash
git clone https://github.com/Keon-Amid/agentverse-winterhack && cd agentverse-winterhack
uv sync
cp .env.example .env                 # then fill in .env
```

In `.env`: `AGENT_SEED` (decides an agent's address; generate one with `uv run python -m agents.common`),
`ASI_ONE_API_KEY` (<https://asi1.ai/developer>) and `RUNWARE_API_KEY` (<https://my.runware.ai>, only for video,
and filming costs real credits). `RUNWARE_API_KEY_SPARE` is an optional second account: Pitch Crew alternates
between the two, and one covers when the other is out of credit. Never commit `.env`.

Start one agent per terminal:

```bash
uv run python -m agents.scout           # Scout
uv run python -m agents.tester          # Benchmark
uv run python -m agents.pitch.agent     # Pitch Crew in ASI:One
uv run python -m agents.pitch.studio    # Pitch Crew's pages: http://127.0.0.1:8010/make and the voice booth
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
