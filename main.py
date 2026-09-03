"""Entry point for CrackedIt.

Confirms the environment is configured before anything tries to use it. The
LLM key it looks for follows whichever provider CRACKEDIT_MODEL selects, so
switching providers does not leave this checking a key nothing needs.
"""

import os

from dotenv import load_dotenv

from agents.research_agent import MODEL, provider_key_name

# Needed whatever the LLM provider: the research agent always searches.
ALWAYS_REQUIRED = ["TAVILY_API_KEY"]


def main() -> None:
    load_dotenv()

    required = list(ALWAYS_REQUIRED)

    llm_key = provider_key_name()
    if llm_key is None:
        print(f"Unrecognised provider in CRACKEDIT_MODEL: {MODEL!r}")
        return
    required.insert(0, llm_key)

    missing = [name for name in required if not os.getenv(name)]

    if missing:
        print(f"Missing environment variable(s): {', '.join(missing)}")
        return

    print("Environment OK")


if __name__ == "__main__":
    main()
