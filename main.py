"""Entry point for CrackedIt.

This is placeholder scaffolding only — no CrewAI agents, tasks, or crew
logic have been added yet. Its only job right now is to confirm that the
required environment variables are present.
"""

import os

from dotenv import load_dotenv

REQUIRED_ENV_VARS = ["OPENAI_API_KEY", "TAVILY_API_KEY"]


def main() -> None:
    load_dotenv()

    missing = [name for name in REQUIRED_ENV_VARS if not os.getenv(name)]

    if missing:
        print(f"Missing environment variable(s): {', '.join(missing)}")
        return

    print("Environment OK")


if __name__ == "__main__":
    main()
