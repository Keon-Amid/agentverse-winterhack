# Director: why it can't make a 2.5-minute video, and the fix plan

Diagnosis from a read-only pass over `agents/director/`. Nothing here was run; scene counts and word budgets are arithmetic from the code's constants. Every layer is sized for a 20-second video.

| # | Where | Problem |
|---|---|---|
| 1 | `chat.py:76-78`, `__main__.py:65` | Default is 20s. Chat clamps requests to 15-40s, so "150 seconds" becomes 40. "2.5 min" isn't parsed. |
| 2 | `storyboard.py:216` `_scene_durations` | Returns at most 5 scenes (`[5,8,8,5,5]` = 31s). The scene count never scales with the target. 150s needs about 18-20 scenes of 8s. |
| 3 | `storyboard.py` scene builder | Only 3-5 hard-coded scene slots; no way to build 15+ scenes with their own copy. |
| 4 | `storyboard.py:79-85` validators | `MAX_BEFORE_APP_MS=20_000` and `MAX_HOOK_MS=10_000` are fixed. Narration budget (85% of 150 WPM, about 319 words at 150s) is only checked afterwards; nothing writes that much narration. |
| 5 | `inspect_repo.py:560` | Brief hard-codes "20s (4 scenes x 5s)" and doesn't extract enough components/flow/demo steps to fill 20 scenes. |
| 6 | `runware_video.py:95` `_snap_duration` | Clips snap to 5/6/8s, so 150s means about 20 Runware calls. |
| 7 | `runware_video.py:429` | `asyncio.gather` over every scene (video + TTS) = about 40 simultaneous requests, no concurrency cap, no retry; one failed scene fails the run. |
| 8 | `runware_video.py:154,243,261` | Fixed timeouts (120s download, 240s stitch, 120s mux). One `filter_complex` with 20+ inputs is untested. |
| 9 | stitch audio | Narration is `apad`/`atrim`'d to scene length, so long lines are cut mid-sentence. |

## Fix plan (in order)

1. Accept minutes and seconds ("2.5 min", "150s"); raise the clamp to about 180s; default stays 20s.
2. `_scene_durations` returns about target/8 scenes for long targets; the 20s path is untouched.
3. Build scenes from the brief's components, flow steps and demo steps (hook, problem, walkthrough, callouts, proof, outro).
4. Scale the validator limits (hook, before-app, word budget) with the target.
5. Richer brief in `inspect_repo.py`; remove the hard-coded "shortest video" line.
6. Live run: cap concurrency at about 4-5, retry per scene, keep finished clips so a failed run can resume.
7. Scale stitch timeouts by target; trim narration or stretch the scene to fit the audio.
8. Tests for 150s (scene count, word budget, SRT total); dry-run first and read `estimated_cost_usd` from `run.json`; one live run only after that.

## Open questions
- Does Pitch Crew call Director's duration range? If yes, that interface changes and needs a `CONTRACT.md` edit.
- Is a 150s Runware render worth the credits, or should long videos reuse fewer, longer clips?
