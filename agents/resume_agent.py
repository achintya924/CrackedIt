"""The resume-tailoring agent.

Suggests how a candidate should angle their resume for a specific company
and role, reasoning from the research brief it is handed via task context.

Phase 4a: suggestions are reasoned from the research and the role, not read
out of a real uploaded resume. Retrieval over an actual resume is Phase 4b.
Like the interview agent, this one has no tools by design.
"""

import sys
from pathlib import Path

# Running from agents/ puts this directory on sys.path, not the project root.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from crewai import LLM, Agent, Task  # noqa: E402

from agents.research_agent import build_llm  # noqa: E402


def build_resume_agent(llm: LLM | None = None) -> Agent:
    """The resume-tailoring agent, with no tools by design."""
    return Agent(
        role="Resume Coach Tailoring Experience to a Target Role",
        goal=(
            "Show a candidate for the {role} role at {company} which parts of "
            "their experience to foreground, and how to word them, given what "
            "{company} is actually working on."
        ),
        backstory=(
            "You have rewritten enough resumes to know that the same "
            "experience lands differently depending on who is reading it. A "
            "candidate rarely needs new achievements - they need the right "
            "ones pulled to the top and framed in the language the company "
            "already uses about itself. You never invent accomplishments a "
            "candidate has not claimed, and you never pad a bullet with "
            "adjectives where a specific detail would do more work."
        ),
        llm=llm or build_llm(),
        verbose=False,
    )


def build_resume_task(agent: Agent, context: list[Task]) -> Task:
    """The resume task, fed the research brief via ``context``.

    ``context`` is the research task only - see the call site in crew.py.
    """
    return Task(
        description=(
            "Using the {company} research handed to you as context, suggest "
            "how a candidate should tailor their resume for the {role} role "
            "at {company}.\n\n"
            "Write 4 to 6 suggested resume bullet points. Each one must be "
            "anchored to something specific in the research - a named "
            "initiative, technology, client, business line, or strategic "
            "push - and connect it to experience a {role} candidate "
            "plausibly has.\n\n"
            "For each suggestion give:\n"
            "1. The suggested bullet, written the way it would appear on the "
            "resume - concrete, active, and quantified where a candidate "
            "would reasonably have a number.\n"
            "2. One short line naming what in the research makes this worth "
            "foregrounding for {company} specifically.\n\n"
            "Where a real figure would belong but you cannot know it, write "
            "the bullet so the candidate can drop their own number in "
            "naturally - phrase it in words, never as a blank to fill.\n\n"
            "Do NOT write bullets that would apply unchanged to any employer. "
            "'Strong communication skills' and 'team player' are worthless "
            "here. If the research does not support an angle, leave it out "
            "rather than inventing a company detail.\n\n"
            "Do NOT invent accomplishments, employers, or credentials for the "
            "candidate. You are suggesting how to frame experience they may "
            "have, so phrase suggestions as guidance about what to emphasise.\n\n"
            "THE CURRENT YEAR IS {year}. Do not describe anything from before "
            "{year} as recent or current.\n\n"
            "Write in clean prose. Do NOT include citation markup, footnote "
            "brackets, reference markers, or source numbers.\n\n"
            "NEVER write placeholder text such as [Name], [Date], [Number], "
            "[X], [TBD], or any similar bracketed fill-in. If a specific "
            "detail is missing, write the sentence without it or leave that "
            "suggestion out. A bullet with a blank in it is never acceptable."
        ),
        expected_output=(
            "A numbered list of 4 to 6 tailored resume bullet suggestions for "
            "the {role} role at {company}. Each entry gives the suggested "
            "bullet, then one short line on what in the research makes it "
            "worth foregrounding.\n\n"
            "Plain text only - no citation markers, footnote brackets, "
            "reference numbers, or bracketed placeholders anywhere."
        ),
        agent=agent,
        context=context,
    )
