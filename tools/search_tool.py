"""Standalone check that the Tavily search API works.

Phase 1 scratch tool: no CrewAI, no LLM calls, no agent logic. It exists
only to answer "does search work, and what does Tavily actually return?"
Results are passed back raw and unfiltered on purpose.
"""

import logging
import os
import sys

from dotenv import load_dotenv
from tavily import TavilyClient
from tavily.errors import (
    InvalidAPIKeyError,
    MissingAPIKeyError,
    UsageLimitExceededError,
)

logger = logging.getLogger(__name__)


def search_web(query: str) -> list[dict]:
    """Run a Tavily search and return the raw list of result dicts.

    Returns an empty list (after printing why) instead of raising, so a
    missing key or a failed call doesn't dump a traceback.
    """
    load_dotenv()

    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        logger.error("TAVILY_API_KEY is not set. Add it to your .env file.")
        return []

    try:
        client = TavilyClient(api_key=api_key)
        response = client.search(query)
    except (MissingAPIKeyError, InvalidAPIKeyError):
        logger.error("TAVILY_API_KEY was rejected by Tavily. Check the key in .env.")
        return []
    except UsageLimitExceededError:
        logger.error("Tavily usage limit exceeded for this API key.")
        return []
    except Exception as exc:
        logger.exception("Tavily search failed | query=%r", query)
        return []

    return response.get("results", [])


if __name__ == "__main__":
    # Snippets routinely contain non-cp1252 characters (₹, curly quotes, em
    # dashes), which crash the default Windows console encoding.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    queries = [
        "Infosys company news 2026",
        "TCS interview process",
        "Zoho recent product launches",
    ]

    for query in queries:
        print("=" * 70)
        print(f"QUERY: {query}")
        print("=" * 70)

        results = search_web(query)
        if not results:
            print("(no results)\n")
            continue

        for i, result in enumerate(results, start=1):
            print(f"\n[{i}] {result.get('title', '(no title)')}")
            print(f"    URL: {result.get('url', '(no url)')}")
            print(f"    {result.get('content', '(no content)')}")

        print(f"\n-- {len(results)} results --\n")
