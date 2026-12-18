# Demo

Delivery docs for the 3-minute demo. Live names, prices, and measured results stay as placeholders until the run.

- [script.md](script.md) — spoken script, five steps, 0:00–3:00
- [shot-list.md](shot-list.md) — one row per shot
- [run-of-show.md](run-of-show.md) — clock checklist for the delivery owner
- [listing-scout.md](listing-scout.md) — Scout marketplace copy (free)
- [listing-benchmark.md](listing-benchmark.md) — Benchmark marketplace copy (10 credits)
- [submission.md](submission.md) — submission write-up (track: Agent-to-Agent Communication)

## Framing and Vocabulary Standards

Adapted from [brag](https://github.com/latent-spaces/brag/tree/main) and [hackathon-workflow `demo-video`](https://github.com/alistaircllark/hackathon-workflow/tree/main/tools/demo-video):

- **Scene vocabulary:** `HookCard` (first 2–10s, <=25 words), `AppShowcase` (working product flow visible by 20s), `FeatureCallout` (measured proof & architecture), `StatBanner` (single verified number), `OutroCTA` (project name, repo URL, credits).
- **Show the thing:** Lead with the working user flow (`entry -> key action -> result`) in ASI:One and real report JSON files, never abstract diagrams or generic SaaS copy.
- **Pacing and readability:** Speak at <=150 WPM (400 ms/word) targeting <=85% of the scene duration so visuals hold cleanly; split any continuous shot within 18 seconds; hold on-screen labels at least ~0.8s and sentences ~0.3s/word.
- **No waffle / no leaks:** Ban filler openings (*"hey everyone"*, *"welcome to our demo"*, *"streamline your workflow"*). Scrub API keys, tokens, and raw private notes before anything reaches prompts, captions, or video frames.
- **Automated video generation (`agents/director/`):** Inspects a local repo or public GitHub URL, writes a validated `plan.md` + `timeline.json` + `captions.srt`, estimates Runware cost with `--dry-run`, and renders MP4 clips via Runware (`--live`).
