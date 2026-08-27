"""The interview-question agent.

Drafts likely interview questions from the research agent's findings. It has
no tools on purpose: its job is synthesising the research it is handed via
task context, not going and finding more of its own.
"""

import sys
from pathlib import Path

# Running from agents/ puts this directory on sys.path, not the project root.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from crewai import LLM, Agent, Task  # noqa: E402

from agents.research_agent import build_llm  # noqa: E402


def build_interview_agent(llm: LLM | None = None) -> Agent:
    """The interview-question agent, with no tools by design."""
    return Agent(
        role="Interview Coach Preparing Likely Questions",
        goal=(
            "Turn the research on {company} into the questions a candidate "
            "for the {role} role is actually likely to be asked."
        ),
        backstory=(
            "You have prepped candidates through enough real interview loops "
            "to know that generic question lists are useless - anyone can "
            "find 'tell me about yourself'. What earns a candidate their "
            "offer is having thought about the questions this company asks "
            "for this role, given what it is dealing with right now. You "
            "work strictly from the research you are handed. When the "
            "research is thin on something, you say so rather than padding "
            "the list with filler."
        ),
        llm=llm or build_llm(),
        verbose=False,
    )


def build_interview_task(agent: Agent, context: list[Task]) -> Task:
    """The interview task, fed the research task's output via ``context``."""
    return Task(
        description=(
            "Using the {company} research handed to you as context, draft the "
            "interview questions a candidate for the {role} role is most "
            "likely to face.\n\n"
            "Write 5 to 8 questions. Cover a mix of:\n"
            "1. Questions tied to something specific and current about "
            "{company} - a recent launch, deal, leadership change, or "
            "strategic push named in the research.\n"
            "2. Technical or role-specific questions that fit {role} at this "
            "particular company, given the work it actually does.\n"
            "3. One or two behavioural or fit questions that reflect this "
            "company's stated culture or work model.\n\n"
            "After each question add a single short line on why it is likely "
            "to come up and what the interviewer is really testing.\n\n"
            "Ground every question in the research context you were given. Do "
            "NOT invent company facts, and do NOT rely on your own background "
            "knowledge about {company} - if the research does not mention it, "
            "you do not know it. Skip generic questions that would apply "
            "unchanged to any employer.\n\n"
            "THE CURRENT YEAR IS {year}. Do not describe anything from before "
            "{year} as recent or current.\n\n"
            "Write in clean prose. Do NOT include citation markup, footnote "
            "brackets, reference markers, or source numbers.\n\n"
            "NEVER write placeholder text such as [Name], [Date], [Number], "
            "[TBD], [role you are applying for], or any similar bracketed "
            "fill-in. If a specific detail is missing from the research, "
            "write the question without it or leave that question out. An "
            "incomplete sentence with a blank in it is never acceptable."
        ),
        expected_output=(
            "A numbered list of 5 to 8 interview questions for the {role} "
            "role at {company}. Each question is followed by one short line "
            "explaining why it is likely and what is being tested.\n\n"
            "Plain text only - no citation markers, footnote brackets, "
            "reference numbers, or bracketed placeholders anywhere."
        ),
        agent=agent,
        context=context,
    )
