from agents.common import make_agent
from agents.scout.chat import handle

if __name__ == "__main__":
    make_agent(
        "scout",
        "I compare test results and prices to recommend an agent within your credit budget.",
        8003,
        handle,
    ).run()
