"""The three-agent crew - research, then interview questions and resume tips.

Lives at the project root rather than in agents/ because it composes agents
rather than being one, and because running it from here makes agents/ and
tools/ importable without any sys.path juggling.

The interview and resume tasks are siblings: both read the research, neither
reads the other.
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
from agents.resume_agent import build_resume_agent, build_resume_task


def build_prep_crew() -> Crew:
    """Build a fresh three-agent crew, so runs don't share state."""
    llm = build_llm()

    researcher = build_research_agent(llm)
    research_task = build_research_task(researcher)

    interviewer = build_interview_agent(llm)
    # The hand-off: CrewAI feeds research_task's output into this task rather
    # than us splicing the text into a prompt ourselves.
    interview_task = build_interview_task(interviewer, context=[research_task])

    resume_coach = build_resume_agent(llm)
    resume_task = build_resume_task(
        resume_coach,
        # INTENTIONAL: research_task only. Omitting interview_task is a design
        # decision, not an oversight. The interview questions are a sibling
        # output of the same research, not an input to resume tailoring -
        # feeding them in would only bloat the prompt and risk the resume
        # bullets drifting into answering interview questions. If you are here
        # wondering why the questions are missing: they are meant to be.
        context=[research_task],
    )

    return Crew(
        agents=[researcher, interviewer, resume_coach],
        tasks=[research_task, interview_task, resume_task],
        process=Process.sequential,
        verbose=False,
    )


def prepare(company: str, role: str) -> tuple[str, str, str]:
    """Run the crew, returning (research, interview questions, resume tips)."""
    try:
        result = build_prep_crew().kickoff(
            inputs={"company": company, "role": role, "year": CURRENT_YEAR}
        )
    except Exception as exc:
        print(f"Error: prep failed for {company!r}/{role!r}: "
              f"{type(exc).__name__}: {exc}")
        return "", "", ""

    outputs = [str(t) for t in result.tasks_output]
    outputs += [""] * (3 - len(outputs))
    return outputs[0], outputs[1], outputs[2]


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

        research, questions, resume = prepare(company, role)

        for label, text, empty in (
            ("RESEARCH", research, "(no research)"),
            ("INTERVIEW QUESTIONS", questions, "(no questions)"),
            ("RESUME SUGGESTIONS", resume, "(no suggestions)"),
        ):
            print("\n" + "=" * 70)
            print(label)
            print("=" * 70)
            print(text if text else empty)

        print()
