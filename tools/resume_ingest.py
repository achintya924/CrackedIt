"""Stage 1: one-time ingestion of the resume into a local vector store.

Parses data/resume.pdf, chunks it, embeds each chunk locally with
sentence-transformers, and persists the result to a ChromaDB collection.

Everything here runs on-device: no LLM calls, no API keys, no network, and
the resume text never leaves the machine. Both data/ and resume_db/ are
gitignored - this is personal data.
"""

import re
import shutil
import sys
from pathlib import Path

import chromadb
import pdfplumber
from sentence_transformers import SentenceTransformer

PROJECT_ROOT = Path(__file__).resolve().parent.parent

RESUME_PATH = PROJECT_ROOT / "data" / "resume.pdf"
DB_PATH = PROJECT_ROOT / "resume_db"
COLLECTION_NAME = "resume"
EMBED_MODEL = "all-MiniLM-L6-v2"

# Chunking is section-aware rather than fixed-width. Blind word windows cut
# straight through a job entry, stranding achievement stats in a chunk that no
# longer names the role that framed them - which is exactly why a frontend
# query missed the "improved page responsiveness by ~35%" bullet: the chunk
# holding it began mid-sentence, orphaned from "Software Development Intern".
#
# Sections split on their headings. Within these two, split again per entry so
# a job or project keeps its title, dates and bullets together.
ENTRY_SPLIT_SECTIONS = {"WORK EXPERIENCE", "PROJECTS"}

# Only an unusually long entry gets sub-split, and only at a bullet boundary.
MAX_ENTRY_WORDS = 180
OVERLAP_WORDS = 25


# Typographic characters pdfplumber extracts correctly but which are noise in
# an LLM prompt. This is normalisation, not repair: the PDF parses cleanly, and
# any U+FFFD seen in a terminal is that console failing to render, not bad data.
GLYPH_REPLACEMENTS = {
    "•": "-",  # bullet
    "‣": "-",  # triangular bullet
    "●": "-",  # black circle
    "▪": "-",  # small black square
    "—": "-",  # em dash
    "–": "-",  # en dash
    "‘": "'",
    "’": "'",
    "“": '"',
    "”": '"',
    " ": " ",  # non-breaking space
    "�": "",   # replacement char, if a PDF ever genuinely yields one
}


def clean_text(text: str) -> str:
    """Normalise typographic glyphs to plain ASCII and tidy whitespace."""
    for src, dst in GLYPH_REPLACEMENTS.items():
        text = text.replace(src, dst)

    # Collapse runs of spaces left behind by removed glyphs, per line.
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def extract_text(pdf_path: Path = RESUME_PATH) -> str:
    """Pull the text out of the resume PDF, one page at a time."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"Resume not found at {pdf_path}")

    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            if text.strip():
                pages.append(text)

    return clean_text("\n".join(pages))


def _is_heading(line: str) -> bool:
    """Section headings are the short all-caps lines."""
    return line.isupper() and len(line) < 60


def _is_dated_line(line: str) -> bool:
    """A "Company, City | Mon Year - Mon Year" line."""
    return "|" in line and bool(re.search(r"(19|20)\d{2}", line))


def _is_structural(lines: list[str], i: int) -> bool:
    """Is line ``i`` a title or company/date line rather than wrapped prose?

    Both a wrapped bullet continuation and an entry title lack a leading dash,
    so reflow needs this to tell them apart - otherwise a title like
    "Querious - ... | Node.js" gets swallowed into the bullet above it.
    """
    line = lines[i]
    if line.startswith("-"):
        return False
    if " | " in line:
        return True

    nxt = lines[i + 1] if i + 1 < len(lines) else ""
    return _is_dated_line(nxt)


def _reflow(lines: list[str]) -> list[str]:
    """Rejoin bullets the PDF wrapped across several lines.

    A wrapped continuation has no leading dash, so without this a chunk can
    end mid-sentence on a line break that only ever existed for layout.
    """
    logical: list[str] = []
    for i, line in enumerate(lines):
        starts_new = (
            line.startswith("-")
            or _is_structural(lines, i)
            or not logical
            or not logical[-1].startswith("-")
        )
        if starts_new:
            logical.append(line)
        else:
            logical[-1] = f"{logical[-1]} {line}"
    return logical


def _starts_entry(lines: list[str], i: int, started: bool) -> bool:
    """Does line ``i`` begin a new job or project entry?"""
    line = lines[i]
    if line.startswith("-"):
        return False

    # The company/date line belongs to the title above it, not to a new entry.
    if _is_dated_line(line):
        return False

    if not started:
        return True

    # A job entry's title is followed by "Company, City | Mon Year - Mon Year".
    if _is_dated_line(lines[i + 1] if i + 1 < len(lines) else ""):
        return True

    # A project entry names its tech stack on the title line itself.
    return " | " in line


def _split_entries(lines: list[str]) -> list[list[str]]:
    """Group a section's lines into one list per job or project entry."""
    entries: list[list[str]] = []
    current: list[str] = []
    started = False

    for i, line in enumerate(lines):
        if _starts_entry(lines, i, started):
            if current:
                entries.append(current)
            current = [line]
            started = True
        else:
            current.append(line)

    if current:
        entries.append(current)
    return entries


def _split_long_entry(header: list[str], bullets: list[str]) -> list[list[str]]:
    """Sub-split an oversized entry at bullet boundaries, never mid-sentence.

    Each part repeats the entry header, and carries the tail of the previous
    bullet as overlap so context isn't lost across the seam.
    """
    parts: list[list[str]] = []
    current: list[str] = []
    carry: list[str] = []

    for bullet in bullets:
        prospective = header + carry + current + [bullet]
        if current and len(" ".join(prospective).split()) > MAX_ENTRY_WORDS:
            parts.append(header + carry + current)
            carry = [" ".join(current[-1].split()[-OVERLAP_WORDS:])]
            current = [bullet]
        else:
            current.append(bullet)

    if current:
        parts.append(header + carry + current)
    return parts


def chunk_text(text: str) -> list[str]:
    """Chunk the resume by section, and by entry within experience sections."""
    sections: list[tuple[str, list[str]]] = []
    heading = ""
    body: list[str] = []

    for line in text.splitlines():
        if _is_heading(line):
            if heading or body:
                sections.append((heading, body))
            heading, body = line, []
        else:
            body.append(line)
    if heading or body:
        sections.append((heading, body))

    chunks: list[str] = []
    for heading, body in sections:
        lines = _reflow([ln for ln in body if ln.strip()])
        if not lines:
            continue

        if heading not in ENTRY_SPLIT_SECTIONS:
            chunks.append("\n".join([heading, *lines]) if heading else "\n".join(lines))
            continue

        for entry in _split_entries(lines):
            # Header is the title plus any company/date line before the bullets.
            split_at = next(
                (i for i, ln in enumerate(entry) if ln.startswith("-")), len(entry)
            )
            header, bullets = entry[:split_at], entry[split_at:]

            if len(" ".join(entry).split()) <= MAX_ENTRY_WORDS or not bullets:
                chunks.append("\n".join([heading, *entry]))
            else:
                for part in _split_long_entry(header, bullets):
                    chunks.append("\n".join([heading, *part]))

    return chunks


def get_embedder(model_name: str = EMBED_MODEL) -> SentenceTransformer:
    """Load the local embedding model (downloaded once, then cached)."""
    return SentenceTransformer(model_name)


def ingest(rebuild: bool = True) -> int:
    """Ingest the resume into ChromaDB and return the chunk count.

    Rebuilds by default so re-running doesn't stack duplicate chunks.
    """
    text = extract_text()
    chunks = chunk_text(text)
    if not chunks:
        raise ValueError("No text extracted from the resume - is the PDF scanned?")

    if rebuild and DB_PATH.exists():
        shutil.rmtree(DB_PATH)

    embeddings = get_embedder().encode(chunks, show_progress_bar=False)

    client = chromadb.PersistentClient(path=str(DB_PATH))
    collection = client.get_or_create_collection(COLLECTION_NAME)
    collection.add(
        ids=[f"chunk-{i}" for i in range(len(chunks))],
        documents=chunks,
        embeddings=[e.tolist() for e in embeddings],
        metadatas=[{"chunk_index": i} for i in range(len(chunks))],
    )

    return len(chunks)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    raw = extract_text()
    print(f"Extracted {len(raw.split())} words from {RESUME_PATH.name}")

    count = ingest()
    print(f"Created {count} section-aware chunks")
    print(f"Persisted to {DB_PATH}\n")

    for i, chunk in enumerate(chunk_text(raw)):
        lines = chunk.splitlines()
        section = lines[0]
        title = lines[1] if len(lines) > 1 else ""
        print(f"  chunk-{i}: [{section}] {title[:60]}  ({len(chunk.split())}w)")
