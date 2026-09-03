# CrackedIt

A multi-agent interview preparation assistant. Give it a company and a target
role, and it returns a researched company brief, the interview questions you
are most likely to face, and resume bullets tailored to that role — the last
of these grounded in your actual resume rather than invented.

Built with [CrewAI](https://github.com/crewAIInc/crewAI), served over
[FastAPI](https://fastapi.tiangolo.com/), and backed by a local
retrieval-augmented generation (RAG) pipeline that keeps your resume on your
own machine.

```bash
curl -X POST http://127.0.0.1:8000/prep-report \
  -H "Content-Type: application/json" \
  -d '{"company": "Zoho", "role": "Backend Engineer"}'
```

```jsonc
{
  "company": "Zoho",
  "role": "Backend Engineer",
  "research": {
    "what_they_do": ["Provides an integrated SaaS suite (Zoho One) covering CRM, finance, HR..."],
    "recent_news": ["Launched Zoho ERP in January 2026, targeting mid-market manufacturers..."],
    "what_a_candidate_should_know": ["Hybrid-flexible work model; self-management culture..."],
    "talking_points": ["Ask how the ERP team balances rapid rollout against compliance..."]
  },
  "interview_questions": {
    "questions": [
      {
        "question": "Zoho ERP launched in January 2026 and ties inventory and order-to-cash data across the suite. How would you design a query-optimization strategy for real-time reporting under 200 ms in a multi-tenant environment?",
        "rationale": "Tests indexing, partitioning and caching knowledge against a real, current product."
      }
    ]
  },
  "resume_suggestions": {
    "bullets": [
      {
        "bullet": "Engineered the data layer of a FastAPI analytics platform handling 270,000+ records, selecting GIST and B-tree indexes and adding an LRU/TTL cache that reduced query latency by ~80%.",
        "rationale": "Directly supports Zoho Analytics' push for high-performance data connectors."
      }
    ],
    "gaps": []
  }
}
```

## What makes it different

**The resume suggestions are grounded, not generated.** The resume agent
searches a local vector index of your real resume and may only use what it
finds. Ask it about a role your experience does not support and it says so
rather than inventing something:

> **gaps:** "No iOS/Swift development experience, which is a core technical
> requirement for the Mobile App Developer role."

**Each agent's output is schema-validated.** Every response is a typed
Pydantic model, so the API returns structured data rather than prose an
integrator has to parse.

**Your resume never leaves your machine.** Parsing, chunking, embedding and
retrieval all run locally. `data/` and `resume_db/` are gitignored and have
never been committed.

## Architecture

```
POST /prep-report ─► api.py ──► crew.py ──► [ CrewAI sequential crew ]
   validation          │           │
   single-flight lock  │           ├─ 1. Research Agent ──► Tavily web search
   error mapping       │           │        │
                       │           │        └── context ──┬──► 2. Interview Agent
                       │           │                      │
                       │           │                      └──► 3. Resume Agent ──► local RAG
                       │           │                                                (ChromaDB)
                       │           └─► structure() ──► Pydantic models
                       │
                       └─────────────────► PrepReport JSON
```

### The three agents

| Agent | Tools | Input | Produces |
|---|---|---|---|
| **Research Analyst** | Tavily web search | company, year | What they do, recent news, what a candidate should know, talking points |
| **Interview Coach** | none | research (via task context) | 5–8 likely questions, each with a rationale |
| **Resume Coach** | local resume search | research + your resume | 3–6 tailored bullets, plus gaps it cannot support |

The interview and resume agents are **siblings**, not a chain: both read the
research, neither reads the other. The resume agent has no access to the
interview questions, because they are a parallel output of the same research
rather than an input to resume tailoring.

Neither downstream agent has web access. Their job is to reason over what
they were handed, and removing the ability to search is the most reliable way
to enforce that.

### The RAG pipeline

`tools/resume_ingest.py` parses `data/resume.pdf`, normalises typographic
glyphs to ASCII, chunks it, embeds each chunk with `all-MiniLM-L6-v2`, and
persists to ChromaDB. `tools/resume_retrieval_tool.py` embeds a query with
the same model and returns the nearest chunks as a CrewAI tool.

Chunking is **section-aware** rather than fixed-width, and that detail
matters more than it sounds. Fixed 100-word windows cut through job entries:
the chunk containing "improved page responsiveness by ~35%" began
mid-sentence, severed from the "Software Development Intern" heading that
gave it meaning — so a frontend query never retrieved it at all. Splitting on
section headings, and per entry within Work Experience and Projects, moved
that chunk from *absent at top-3* to *rank 1*.

## Tech stack, and why

| Choice | Why |
|---|---|
| **CrewAI** | Sequential multi-agent orchestration with first-class context passing between tasks, so the hand-off is framework-managed rather than string concatenation. |
| **Groq** (`openai/gpt-oss-120b`) | Free tier of roughly 1000 requests/day. Gemini's free tier allows 20/day — about 3 companies — which is unusable for development. Model IDs are verified against Groq's live list rather than assumed. |
| **Tavily** | Search API that returns clean extracted content, avoiding a scraping layer. |
| **sentence-transformers** + **ChromaDB** | Local embeddings and vector storage. Free, no API key, and the resume never leaves the machine — which matters because it is personal data. |
| **Pydantic** | Schema validation for every agent output, and request validation at the API boundary. |
| **FastAPI** | Async-capable HTTP layer with automatic OpenAPI docs and Pydantic integration built in. |

### Two decisions worth explaining

**Schema conversion is decoupled from the agents.** CrewAI's `output_pydantic`
sends the schema on the same LLM call that carries an agent's tools, and Groq
rejects that combination outright (`tool call validation failed`) — so every
tool-using agent fails. Each part works alone; only the combination breaks.
`crew.py` instead converts the finished prose in a separate, tool-free call.

**The endpoint is a sync `def`, not `async def`.** A full run blocks for around
two minutes. On the event loop that would freeze every other connection, so
FastAPI runs the sync endpoint in its worker threadpool instead. That in turn
dictates the concurrency primitive: a `threading.Lock`, not an `asyncio.Lock`,
because the handler executes in a worker thread.

## Rate limits and concurrency

One report makes six LLM calls, and Groq's free tier caps at 8,000 tokens per
minute. Two concurrent runs reliably trip that and both fail, so the service
processes **one report at a time**. A second caller receives `429` immediately
rather than being queued behind a two-minute job. The lock is acquired before
the pipeline is entered, so a rejected request costs nothing upstream —
measured at 429 in 0.29s against a successful 122.7s run.

| Status | Meaning |
|---|---|
| `200` | Report generated |
| `422` | Invalid request (empty, whitespace-only, over-length, or missing field) |
| `429` | Either another report is in progress, or an upstream provider rate-limited us (`Retry-After` is passed through when supplied) |
| `500` | Server misconfiguration, such as an unusable model |
| `502` | Pipeline or provider failure |

## Setup

### 1. Clone and install

```bash
git clone https://github.com/achintya924/CrackedIt.git
cd CrackedIt
python -m venv venv
```

```powershell
# Windows (PowerShell)
.\venv\Scripts\Activate.ps1
```
```bash
# macOS / Linux
source venv/bin/activate
```

```bash
pip install -r requirements.txt
```

The first install pulls PyTorch for the local embedding model, so expect it to
take a few minutes.

### 2. Configure API keys

```bash
cp .env.example .env
```

Fill in `.env`:

| Variable | Required | Get one at |
|---|---|---|
| `GROQ_API_KEY` | yes | [console.groq.com](https://console.groq.com) — free tier |
| `TAVILY_API_KEY` | yes | [tavily.com](https://tavily.com) — free tier |
| `OPENAI_API_KEY` | no | Only if `CRACKEDIT_MODEL` points at an OpenAI model |
| `GEMINI_API_KEY` | no | Only if `CRACKEDIT_MODEL` points at Gemini |
| `CRACKEDIT_MODEL` | no | Overrides the model, e.g. `gemini/gemini-3.6-flash` or `openai/gpt-4o-mini` |

Verify:

```bash
python main.py     # prints "Environment OK", or names the missing key
```

The check follows whichever provider `CRACKEDIT_MODEL` selects, so pointing
it at Gemini makes it require `GEMINI_API_KEY` rather than `GROQ_API_KEY`.

### 3. Supply your resume — required, not in the repo

```bash
mkdir -p data
cp /path/to/your/resume.pdf data/resume.pdf
```

`data/` is gitignored. Your resume is personal data and is deliberately not
part of this repository — a fresh clone will not have one.

### 4. Build the resume index — required, not in the repo

```bash
python tools/resume_ingest.py
```

```
Extracted 622 words from resume.pdf
Created 10 section-aware chunks
Persisted to .../resume_db
```

This runs entirely locally: no API keys, no network, no cost. It downloads the
embedding model (~90 MB) on first run, then caches it. `resume_db/` is also
gitignored, so this step is required on every fresh clone. Re-run it whenever
you update your resume — it rebuilds rather than appending.

Sanity-check retrieval before spending any tokens:

```bash
python tools/resume_retrieval_tool.py
```

### 5. Run

```bash
uvicorn api:app --reload
```

Interactive docs at <http://127.0.0.1:8000/docs>.

Or run the pipeline directly, without the HTTP layer:

```bash
python crew.py
```

## Tests

```bash
python -m pytest
```

```
37 passed in 0.24s
```

No test calls a real LLM or search API — `prepare()` is stubbed throughout, so
the suite costs nothing and runs in under a second. Coverage is request
validation, the concurrency lock's full acquire/reject/release/re-acquire
cycle, and error classification to HTTP status codes.

## Logging

Console output plus a rotating file at `logs/crackedit.log` (2 MB × 5), so a
failure during an unattended run is still reviewable afterwards.

```
INFO  crew  agent finished | agent=Company Research Analyst... | 41.2s | 3263 chars produced
INFO  crew  prep complete in 113.4s | company=Zoho role=Backend Engineer
ERROR api   pipeline failure | stage=crew | type=ProviderRateLimitError |
            cause=RateLimitError: 429 tokens per minute exceeded
```

Failures record the pipeline **stage** and the underlying **cause**, not just
a message.

## Project layout

```
api.py                        FastAPI service: validation, locking, error mapping
crew.py                       Crew assembly, execution, prose → schema conversion
schemas.py                    Pydantic models for the three agent outputs
errors.py                     Typed pipeline exceptions carrying stage and cause
logging_config.py             Console + rotating file logging
main.py                       Environment check
agents/
  research_agent.py           Research agent, task, and LLM/provider routing
  interview_agent.py          Interview-question agent and task
  resume_agent.py             Resume-tailoring agent and task
tools/
  search_tool.py              Tavily search
  tavily_tool.py              Tavily wrapped as a CrewAI tool
  resume_ingest.py            PDF → chunks → embeddings → ChromaDB
  resume_retrieval_tool.py    Resume retrieval as a CrewAI tool
tests/                        37 tests, none of which call a real API
data/                         Your resume (gitignored, you supply it)
resume_db/                    Vector index (gitignored, you build it)
```

## Known limitations

- **Single user by design.** One report at a time is right for personal use;
  serving multiple users concurrently needs a job queue and a paid tier.
- **Not every failure is distinguishable.** Groq occasionally returns an empty
  response with nothing identifying it as a rate limit, so that case surfaces
  as `502` rather than `429`.
- **Model output still needs a human check.** Figures are copied verbatim from
  search results and carried through conversion intact, but a wrong number in
  a source stays wrong. Currency conversions in particular have been observed
  to be unreliable.
- **The `groq/` routing is a workaround.** It exists because CrewAI's LiteLLM
  adapter does not strip the `cache_breakpoint` marker Groq rejects. Worth
  retesting on a CrewAI upgrade.
