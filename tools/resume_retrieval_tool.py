"""Stage 2: local retrieval over the ingested resume.

Embeds a query with the same model used at ingestion and returns the closest
chunks from ChromaDB. Runs entirely on-device - no API keys, no LLM calls, no
token cost - so this is the cheap place to iterate on retrieval quality.

Run tools/resume_ingest.py first to build the collection.
"""

import logging
import sys
from pathlib import Path

# Running this file directly puts tools/ on sys.path, not the project root.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import chromadb  # noqa: E402
from crewai.tools import tool  # noqa: E402

from tools.resume_ingest import (  # noqa: E402
    COLLECTION_NAME,
    DB_PATH,
    get_embedder,
)

logger = logging.getLogger(__name__)

# 3 is enough now that section-aware chunking keeps each entry intact. The
# 4th slot was insurance against boundary damage, and with that fixed it only
# ever returned the skills list - which matches almost any query and adds
# noise rather than grounding.
TOP_K = 3

# Loading the embedding model takes a second or two, so keep one around rather
# than rebuilding it on every query.
_embedder = None


def _get_embedder():
    global _embedder
    if _embedder is None:
        _embedder = get_embedder()
    return _embedder


def search_resume(query: str, top_k: int = TOP_K) -> list[dict]:
    """Return the resume chunks closest to ``query``.

    Each result is {"id", "text", "distance"}, nearest first. Returns an
    empty list (after logging why) rather than raising.
    """
    if not DB_PATH.exists():
        logger.error(
            "No resume index at %s. Run tools/resume_ingest.py first.", DB_PATH
        )
        return []

    try:
        collection = chromadb.PersistentClient(path=str(DB_PATH)).get_collection(
            COLLECTION_NAME
        )
        embedding = _get_embedder().encode([query])[0].tolist()
        result = collection.query(query_embeddings=[embedding], n_results=top_k)
    except Exception as exc:
        logger.exception("Resume search failed | query=%r", query)
        return []

    ids = result.get("ids", [[]])[0]
    docs = result.get("documents", [[]])[0]
    dists = result.get("distances", [[]])[0]

    return [
        {"id": i, "text": d, "distance": dist}
        for i, d, dist in zip(ids, docs, dists)
    ]


@tool("Resume Search")
def resume_search(query: str) -> str:
    """Search the candidate's own resume for relevant experience.

    Use this to find what the candidate has actually done before writing any
    resume suggestion. Pass a plain-text query describing the skills or
    experience you are looking for, such as the target role plus the
    technologies it needs. Only what this returns is real; anything it does
    not return is not in the candidate's resume.
    """
    results = search_resume(query)

    if not results:
        return f"No resume content found for {query!r}."

    return "\n\n".join(
        f"[{r['id']}] (relevance distance {r['distance']:.3f})\n{r['text']}"
        for r in results
    )


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    # Chosen to target different parts of the resume: QA/testing, frontend,
    # and data/backend each live in separate chunks.
    queries = [
        "QA engineer manual testing regression defect tracking",
        "frontend engineer TypeScript React UI performance",
        "backend data engineer database indexing query performance pipelines",
    ]

    retrieved = {}
    for query in queries:
        print("=" * 70)
        print(f"QUERY: {query}")
        print("=" * 70)

        results = search_resume(query)
        retrieved[query] = [r["id"] for r in results]

        if not results:
            print("(no results)\n")
            continue

        for rank, r in enumerate(results, start=1):
            print(f"\n  #{rank}  {r['id']}  (distance {r['distance']:.3f})")
            print(f"      {r['text'][:400]}")
        print()

    print("#" * 70)
    print("OVERLAP ANALYSIS")
    print("#" * 70)
    for query, ids in retrieved.items():
        print(f"  {ids}  <- {query[:45]}")

    import chromadb as _chromadb

    total = (
        _chromadb.PersistentClient(path=str(DB_PATH))
        .get_collection(COLLECTION_NAME)
        .count()
    )
    unique = sorted({i for ids in retrieved.values() for i in ids})
    print(f"\n  distinct chunks across all queries: {len(unique)} of {total}  {unique}")
    print(f"  rank-1 chunk per query: {[ids[0] for ids in retrieved.values()]}")

    keys = list(retrieved)
    for a in range(len(keys)):
        for b in range(a + 1, len(keys)):
            shared = set(retrieved[keys[a]]) & set(retrieved[keys[b]])
            print(
                f"  query{a + 1} vs query{b + 1}: {len(shared)}/{TOP_K} shared "
                f"{sorted(shared) if shared else '(none)'}"
            )
