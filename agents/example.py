"""Copy this file to make a new agent, then delete it. Run: uv run python -m agents.example"""

from agents.common import make_agent


async def handle(text: str) -> str:
    return f"You said: {text}"


if __name__ == "__main__":
    make_agent("example", "Template agent. Replace me.", 8001, handle).run()
