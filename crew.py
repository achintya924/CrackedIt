"""Phase 3: the two-agent crew - research, then interview questions.

Lives at the project root rather than in agents/ because it composes agents
rather than being one, and because running it from here makes agents/ and
tools/ importable without any sys.path juggling.
"""

import sys

from crewai import Crew, Process

from agents.interview_agent import build_interview_agent, build_interview_task
from agents.research_agent import (
    CURRENT_YEAR,
    build_llm,
    build_research_agent,
    build_research_task,
)


def build_prep_crew() -> Crew:
    """Build a fresh two-agent crew, so runs don't share state."""
    llm = build_llm()

    researcher = build_research_agent(llm)
    research_task = build_research_task(researcher)

    interviewer = build_interview_agent(llm)
    # The hand-off: CrewAI feeds research_task's output into this task rather
    # than us splicing the text into a prompt ourselves.
    interview_task = build_interview_task(interviewer, context=[research_task])

    return Crew(
        agents=[researcher, interviewer],
        tasks=[research_task, interview_task],
        process=Process.sequential,
        verbose=False,
    )


def prepare(company: str, role: str) -> tuple[str, str]:
    """Run the crew and return (research brief, interview questions)."""
    try:
        result = build_prep_crew().kickoff(
            inputs={"company": company, "role": role, "year": CURRENT_YEAR}
        )
    except Exception as exc:
        print(f"Error: prep failed for {company!r}/{role!r}: "
              f"{type(exc).__name__}: {exc}")
        return "", ""

    outputs = [str(t) for t in result.tasks_output]
    research = outputs[0] if outputs else ""
    questions = outputs[1] if len(outputs) > 1 else ""
    return research, questions


if __name__ == "__main__":
    # LLM output carries rupee signs and curly quotes, which crash cp1252.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    cases = [
        ("Infosys", "Digital Specialist Engineer"),
        ("Zoho", "Software Development Engineer"),
    ]

    for company, role in cases:
        print("#" * 70)
        print(f"# {company} - {role}")
        print("#" * 70)

        research, questions = prepare(company, role)

        print("\n" + "=" * 70)
        print("RESEARCH")
        print("=" * 70)
        print(research if research else "(no research)")

        print("\n" + "=" * 70)
        print("INTERVIEW QUESTIONS")
        print("=" * 70)
        print(questions if questions else "(no questions)")
        print()
