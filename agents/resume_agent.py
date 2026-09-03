"""The resume-tailoring agent.

Suggests how a candidate should angle their resume for a specific company
and role, working from two sources: the research brief handed to it via task
context, and the candidate's actual resume via local retrieval.

Phase 4b: the resume is real. The agent searches a local vector index of it
rather than reasoning about experience the candidate might plausibly have.
"""

import sys
from pathlib import Path

# Running from agents/ puts this directory on sys.path, not the project root.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from crewai import LLM, Agent, Task  # noqa: E402

from agents.research_agent import build_llm  # noqa: E402
from tools.resume_retrieval_tool import resume_search  # noqa: E402


def build_resume_agent(llm: LLM | None = None) -> Agent:
    """The resume-tailoring agent, with retrieval over the real resume."""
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
            "adjectives where a specific detail would do more work. You read "
            "what the candidate has actually written before advising them, "
            "and you are comfortable saying an angle is not supported when "
            "their background does not support it."
        ),
        tools=[resume_search],
        llm=llm or build_llm(),
        verbose=False,
    )


def build_resume_task(agent: Agent, context: list[Task]) -> Task:
    """The resume task, fed the research brief via ``context``.

    ``context`` is the research task only - see the call site in crew.py.
    """
    return Task(
        description=(
            "Suggest how this candidate should tailor their resume for the "
            "{role} role at {company}.\n\n"
            "You have two sources, and you must use both:\n"
            "- The {company} research handed to you as context.\n"
            "- The candidate's REAL resume, via the Resume Search tool.\n\n"
            "START by searching the resume. Query the Resume Search tool with "
            "the {role} title plus the skills that role needs, so you find "
            "what this candidate has actually done. Search more than once if "
            "the first query does not surface enough - for example once for "
            "the role itself and once for a specific technology it needs.\n\n"
            "JUDGE WHAT COMES BACK. The search returns the closest chunks, not "
            "only the relevant ones - some will match weakly and come back for "
            "almost any query, a general skills list being the obvious case. "
            "Do not assume everything handed to you belongs in the output. "
            "Use the retrieved experience that genuinely fits {role} and "
            "ignore the rest. Three strong, well-matched bullets beat six that "
            "stretch to use every chunk you were given.\n\n"
            "Then write as many suggested resume bullet points as the "
            "retrieved context genuinely supports well, up to 6. Returning "
            "fewer is correct and expected when the role overlaps little with "
            "this resume - as few as 3. Never pad to reach a higher count: a "
            "weak bullet included to make up the number costs the candidate "
            "more than a shorter list would. Each bullet must be anchored on "
            "BOTH sides:\n"
            "- Grounded in real experience from a retrieved resume chunk.\n"
            "- Connected to something specific in the research - a named "
            "initiative, technology, client, business line, or strategic "
            "push.\n\n"
            "Every bullet must come from something the search actually "
            "returned. Do NOT invent employers, projects, technologies, "
            "metrics, or credentials the candidate has not claimed. If the "
            "resume does not support an angle the research suggests would be "
            "valuable, say so plainly in one line rather than inventing "
            "experience to fill the gap - that gap is useful information for "
            "the candidate.\n\n"
            "For each suggestion give:\n"
            "1. The suggested bullet, written the way it would appear on the "
            "resume - concrete, active, and quantified where a candidate "
            "would reasonably have a number.\n"
            "2. One short line naming what in the research makes this worth "
            "foregrounding for {company} specifically.\n\n"
            "Use the candidate's real numbers where the retrieved chunks give "
            "them - their own metrics are the strongest material you have. "
            "Never invent a figure, and never leave a blank for one.\n\n"
            "Do NOT write bullets that would apply unchanged to any employer. "
            "'Strong communication skills' and 'team player' are worthless "
            "here. If the research does not support an angle, leave it out "
            "rather than inventing a company detail.\n\n"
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
            "A numbered list of up to 6 tailored resume bullet suggestions "
            "for the {role} role at {company} - only as many as the resume "
            "genuinely supports, and as few as 3 when overlap is limited. "
            "Each entry gives the suggested bullet, then one short line on "
            "what in the research makes it worth foregrounding.\n\n"
            "Plain text only - no citation markers, footnote brackets, "
            "reference numbers, or bracketed placeholders anywhere."
        ),
        agent=agent,
        context=context,
    )
