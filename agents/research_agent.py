"""The company research agent for interview preparation.

Run this file directly for single-agent mode. The agent and task are also
exposed separately so crew.py can compose them with the interview agent.
"""

import os
import sys
from datetime import datetime
from pathlib import Path

# Running this file directly puts agents/ on sys.path, not the project root,
# so `import tools...` would fail without this.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from crewai import LLM, Agent, Crew, Task  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

from tools.tavily_tool import tavily_search  # noqa: E402

# Load before reading MODEL below, and so importers get a configured LLM.
load_dotenv()

# Groq by default: its free tier (~1000/day) survives repeated development
# runs, where Gemini's 20/day does not. Switch providers via CRACKEDIT_MODEL
# without touching this file:
#   gemini/gemini-3.6-flash  |  openai/gpt-4o-mini
MODEL = os.getenv("CRACKEDIT_MODEL", "groq/openai/gpt-oss-120b")

GROQ_BASE_URL = "https://api.groq.com/openai/v1"

# Derived, not hardcoded, so the year instruction stays correct next January.
CURRENT_YEAR = datetime.now().year


def provider_key_name(model: str | None = None) -> str | None:
    """The env var holding the API key for the configured provider.

    Kept beside build_llm() so the two cannot drift: whatever provider that
    function routes to is the key an environment check should look for.
    Returns None for a provider whose key requirement is unknown.
    """
    model = model or MODEL
    for prefix, key in (
        ("groq/", "GROQ_API_KEY"),
        ("gemini/", "GEMINI_API_KEY"),
        ("openai/", "OPENAI_API_KEY"),
    ):
        if model.startswith(prefix):
            return key
    return None


def build_llm() -> LLM:
    """Build the LLM for MODEL, routing Groq around a CrewAI bug.

    CrewAI sends "groq/..." through LiteLLM, whose adapter never strips the
    cache_breakpoint marker CrewAI puts on agent messages; Groq rejects the
    unknown property and every call 400s. Groq's API is OpenAI-compatible,
    so we point the native OpenAI provider at it instead - that adapter does
    strip the marker. Gemini and OpenAI models pass through untouched.
    """
    if MODEL.startswith("groq/"):
        return LLM(
            model="openai/" + MODEL.removeprefix("groq/"),
            base_url=GROQ_BASE_URL,
            api_key=os.getenv("GROQ_API_KEY"),
            temperature=0.3,
        )

    return LLM(model=MODEL, temperature=0.3)


def build_research_agent(llm: LLM | None = None) -> Agent:
    """The research agent on its own, so a larger crew can reuse it."""
    return Agent(
        role="Company Research Analyst for Interview Preparation",
        goal=(
            "Research {company} and surface only what a candidate actually "
            "needs to walk into an interview there informed and credible."
        ),
        backstory=(
            "You coach placement candidates before interviews. You have sat "
            "through enough interviews to know that reciting a company's "
            "founding year impresses nobody. What earns marks is knowing what "
            "the company builds today, what changed recently, and being able "
            "to connect that to the role. You are ruthless about cutting "
            "filler and you never state a fact you did not find in search."
        ),
        tools=[tavily_search],
        llm=llm or build_llm(),
        # Without this the agent guesses the year and searches for stale news.
        inject_date=True,
        verbose=False,
    )


def build_research_task(agent: Agent) -> Task:
    """The research task on its own, so it can be passed as context."""
    return Task(
        description=(
            "Research the company: {company}.\n\n"
            "Search for current information, then report ONLY what is useful "
            "for an upcoming interview at {company}. Specifically:\n"
            "1. What the company actually does today - its main business "
            "lines, products, and who its customers are.\n"
            "2. Recent news from roughly the last year - results, launches, "
            "leadership changes, layoffs or hiring pushes.\n"
            "3. Anything notable a candidate should know - culture, work "
            "model, known hiring tracks or interview style.\n"
            "4. Two or three specific talking points the candidate could "
            "raise, each tied to something concrete you found.\n\n"
            "Do NOT include founding history, founder biographies, or general "
            "corporate trivia unless it directly affects an interview today. "
            "If search does not support a claim, leave it out.\n\n"
            "THE CURRENT YEAR IS {year}. When you search for recent or current "
            "news, put {year} in the search query. Do NOT search for 2024 or "
            "2025 news and do NOT treat any year before {year} as 'recent' - "
            "results from those years are out of date. If you find only older "
            "information, say so rather than presenting it as current.\n\n"
            "Write the report in clean prose and plain bullets. Do NOT include "
            "citation markup, footnote brackets, reference markers, source "
            "numbers, or any bracketed annotations of any kind. Name a source "
            "inline in ordinary words if it matters.\n\n"
            "NEVER write placeholder text such as [Name], [Date], [Number], "
            "[TBD], or any similar bracketed fill-in. If you know something "
            "happened but are missing a specific detail - a person's name, a "
            "figure, a date - you have two options: state only the part you "
            "are confident about, or leave the sentence out entirely. An "
            "incomplete sentence with a blank in it is never acceptable."
        ),
        expected_output=(
            "A structured brief on {company} with these four headed sections:\n"
            "WHAT THEY DO\nRECENT NEWS\nWHAT A CANDIDATE SHOULD KNOW\n"
            "TALKING POINTS\n\n"
            "Use short bullets. Keep the whole brief under 400 words. "
            "Plain text only - no citation markers, footnote brackets, or "
            "reference numbers anywhere in the output."
        ),
        agent=agent,
    )


def build_crew() -> Crew:
    """Build a fresh one-agent crew, so runs don't share state."""
    researcher = build_research_agent()
    return Crew(
        agents=[researcher],
        tasks=[build_research_task(researcher)],
        verbose=False,
    )


def research_company(company: str) -> str:
    """Run the crew for one company and return its findings as text."""
    try:
        result = build_crew().kickoff(
            inputs={"company": company, "year": CURRENT_YEAR}
        )
    except Exception as exc:
        print(f"Error: research failed for {company!r}: {type(exc).__name__}: {exc}")
        return ""

    return str(result)


if __name__ == "__main__":
    # LLM output contains the rupee sign and curly quotes, which crash the
    # default cp1252 Windows console.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    companies = ["Infosys", "TCS", "Zoho", "Wipro"]

    for company in companies:
        print("=" * 70)
        print(f"COMPANY: {company}")
        print("=" * 70)

        findings = research_company(company)
        print(findings if findings else "(no findings)")
        print()
