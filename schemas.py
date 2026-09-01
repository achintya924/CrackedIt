"""Pydantic models describing each agent's output.

These are the contract between the crew and anything consuming it. They live
at the project root rather than under agents/ because they are shared by all
three agents, by crew.py, and by whatever serves them later.

The field descriptions are not decoration: CrewAI feeds this schema to the
model when coercing an agent's prose into structured form, so they act as
instructions during that conversion.
"""

from pydantic import BaseModel, Field


class CompanyResearch(BaseModel):
    """The research agent's brief on a company, for interview preparation."""

    company: str = Field(description="The company researched.")
    what_they_do: list[str] = Field(
        description=(
            "What the company actually does today - main business lines, "
            "products, and who its customers are. One point per item."
        )
    )
    recent_news: list[str] = Field(
        description=(
            "Recent developments: results, launches, leadership changes, "
            "layoffs or hiring pushes. One item per development."
        )
    )
    what_a_candidate_should_know: list[str] = Field(
        description=(
            "Culture, work model, hiring tracks and interview style a "
            "candidate should know before interviewing."
        )
    )
    talking_points: list[str] = Field(
        description=(
            "Specific points the candidate could raise, each tied to "
            "something concrete in the research."
        )
    )


class InterviewQuestion(BaseModel):
    """One likely interview question and why it is likely."""

    question: str = Field(description="The interview question itself.")
    rationale: str = Field(
        description=(
            "One short line on why this question is likely to come up and "
            "what the interviewer is really testing."
        )
    )


class InterviewQuestionSet(BaseModel):
    """The interview agent's question list for one company and role."""

    company: str = Field(description="The company being interviewed at.")
    role: str = Field(description="The role being interviewed for.")
    questions: list[InterviewQuestion] = Field(
        description="The likely interview questions, most relevant first."
    )


class ResumeBullet(BaseModel):
    """One suggested resume bullet and the reason to foreground it."""

    bullet: str = Field(
        description=(
            "The suggested bullet, written as it would appear on the resume "
            "- concrete, active, and grounded in the candidate's real "
            "experience."
        )
    )
    rationale: str = Field(
        description=(
            "One short line on what in the company research makes this worth "
            "foregrounding for this employer specifically."
        )
    )


class ResumeSuggestionSet(BaseModel):
    """The resume agent's tailored bullet suggestions for one application."""

    company: str = Field(description="The company being applied to.")
    role: str = Field(description="The role being applied for.")
    bullets: list[ResumeBullet] = Field(
        description="The suggested resume bullets, strongest first."
    )
    gaps: list[str] = Field(
        default_factory=list,
        description=(
            "Angles the research suggests would be valuable but the "
            "candidate's resume does not support. Empty if there are none. "
            "Never invent experience to fill one of these."
        ),
    )
