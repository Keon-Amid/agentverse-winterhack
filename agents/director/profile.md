# Director — Codebase-to-Demo Video Agent

## Summary

Director inspects a local repository or public GitHub URL, extracts the working user flow and visual identity using a 9-question planning rubric, validates narration pacing and captions, and generates demo video clips through Runware (`videoInference`).

## Key features

- **Codebase inspection:** Reads `README.md`, `CONTRACT.md`, HTML/CSS, and module entrypoints while scrubbing secrets and skipping `.env` files.
- **Structured framing:** Applies tone presets (`default`, `polished`, `yc-parody`, `chaotic`, `deadpan`, `cinematic`, `app-store`), 150 WPM pacing limits, HookCard/AppShowcase ordering, and banned-waffle checks.
- **Runware generation + dry-run:** Estimates Runware credit cost in dry-run mode, or generates scene MP4 clips (`pixverse:1@5-fast` by default) and stitches them with timed `.srt` captions via FFmpeg.

## Usage

- `"Plan a 20s polished demo video for https://github.com/latent-spaces/brag"`
- `"Render live a yc-parody demo video for this repo"`

## Limitations

Only public `https://github.com/<owner>/<repo>` URLs or local directories can be inspected. Live MP4 rendering requires `RUNWARE_API_KEY` and Runware credits.
