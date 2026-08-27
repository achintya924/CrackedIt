"""CrewAI-compatible wrapper around the Phase 1 Tavily search function.

This adds no search logic of its own: it imports search_web() and only
adapts its raw list[dict] into the trimmed string an LLM can consume.
"""

from crewai.tools import tool

from tools.search_tool import search_web

# Tavily snippets carry a lot of page furniture (nav text, cookie banners).
# Trimming each result keeps the agent's prompt cheap and on-topic.
MAX_RESULTS = 5
MAX_CHARS_PER_RESULT = 800


@tool("Tavily Web Search")
def tavily_search(query: str) -> str:
    """Search the web for current information and return the top results.

    Use this to find recent, factual information about a company: what it
    does, recent news, products, hiring, and interview process. Pass a
    focused search query as a plain string.
    """
    results = search_web(query)

    if not results:
        return f"No search results found for {query!r}."

    blocks = []
    for i, result in enumerate(results[:MAX_RESULTS], start=1):
        content = (result.get("content") or "").strip()
        if len(content) > MAX_CHARS_PER_RESULT:
            content = content[:MAX_CHARS_PER_RESULT] + "..."

        blocks.append(
            f"[{i}] {result.get('title', '(no title)')}\n"
            f"URL: {result.get('url', '(no url)')}\n"
            f"{content}"
        )

    return "\n\n".join(blocks)
