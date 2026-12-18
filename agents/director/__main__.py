"""Director agent entrypoint: run as an ASI:One uAgent or via CLI subcommands.

Run uAgent:  uv run python -m agents.director
Inspect:     uv run python -m agents.director inspect [path_or_github_url]
Generate:    uv run python -m agents.director generate [path_or_github_url] [--dry-run | --live]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from uagents import Agent

from agents.common import chat_protocol
from agents.director.chat import handle_chat
from agents.director.inspect_repo import inspect_codebase
from agents.director.runware_video import DEFAULT_VIDEO_MODEL, generate_demo_video
from agents.director.storyboard import (
    ASPECT_DIMENSIONS,
    TONE_PRESETS,
    build_storyboard,
    validate_storyboard,
)

load_dotenv()

PORT = 8004


def make_director_agent() -> Agent:
    seed = os.environ.get("AGENT_SEED")
    if not seed:
        raise SystemExit("AGENT_SEED is missing. Copy .env.example to .env and fill it in.")
    agent = Agent(
        name="director",
        seed=f"{seed}:director",
        port=PORT,
        mailbox=True,
        description=(
            "Inspects a codebase or GitHub repo, writes a paced demo storyboard and SRT captions, "
            "and generates demo video clips with Runware."
        ),
        readme_path=str(Path(__file__).with_name("profile.md")),
    )
    agent.include(chat_protocol(handle_chat), publish_manifest=True)
    return agent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")

    insp = sub.add_parser("inspect", help="Inspect a repo and print its 9-question brief.")
    insp.add_argument("source", nargs="?", default=".", help="Local path or public GitHub URL")

    gen = sub.add_parser("generate", help="Plan and optionally render a Runware demo video.")
    gen.add_argument("source", nargs="?", default=".", help="Local path or public GitHub URL")
    gen.add_argument("--tone", choices=sorted(TONE_PRESETS), default="default")
    gen.add_argument("--aspect", choices=sorted(ASPECT_DIMENSIONS), default="landscape")
    gen.add_argument("--duration", type=int, default=20, help="Target duration in seconds")
    gen.add_argument("--model", default=DEFAULT_VIDEO_MODEL, help="Runware video model AIR ID")
    gen.add_argument(
        "--no-voiceover",
        action="store_true",
        help="Disable Runware TTS voiceover synthesis",
    )
    gen.add_argument("--no-llm", action="store_true", help="Skip optional ASI:One prompt polish")
    mode = gen.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True, help="Plan only (default)")
    mode.add_argument("--live", action="store_true", help="Call Runware API to render MP4 clips")
    return parser


async def _run_generate(args: argparse.Namespace) -> int:
    brief = inspect_codebase(args.source)
    storyboard = await build_storyboard(
        brief,
        tone=args.tone,
        duration_s=args.duration,
        aspect=args.aspect,
        use_llm=not args.no_llm,
    )
    errors = validate_storyboard(storyboard)
    if errors:
        raise SystemExit("Storyboard validation failed:\n- " + "\n- ".join(errors))

    result = await generate_demo_video(
        brief,
        storyboard,
        model=args.model,
        dry_run=not args.live,
        with_voiceover=not args.no_voiceover,
    )
    print(json.dumps(result.to_dict(), indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command is None:
        make_director_agent().run()
        return 0
    if args.command == "inspect":
        brief = inspect_codebase(args.source)
        print(json.dumps(brief.to_dict(), indent=2))
        return 0
    if args.command == "generate":
        return asyncio.run(_run_generate(args))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
