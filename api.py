"""HTTP service wrapping the three-agent prep pipeline.

Lives at the project root beside crew.py: main.py stays an environment check,
crew.py stays the pipeline, and this file is only transport - request
validation, concurrency control, and error mapping. It adds no reasoning of
its own and calls prepare() unchanged.
"""

import threading

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from crew import prepare
from schemas import CompanyResearch, InterviewQuestionSet, ResumeSuggestionSet

app = FastAPI(
    title="CrackedIt",
    description="Multi-agent placement prep: company research, likely "
    "interview questions, and resume suggestions grounded in a real resume.",
    version="0.8.0",
)

# One report at a time. A single run already makes six LLM calls, and Groq's
# free tier caps at 8000 tokens per minute - two concurrent runs reliably trip
# it and both fail. Rejecting the second caller immediately is more useful
# than queueing them behind a request that takes minutes.
#
# This is a threading.Lock rather than an asyncio.Lock on purpose: the
# endpoint below is a sync def, so FastAPI runs it in its worker threadpool,
# not on the event loop. An asyncio primitive would guard the wrong thing.
_pipeline_lock = threading.Lock()


class PrepRequest(BaseModel):
    """A request for one prep report."""

    company: str = Field(
        min_length=1,
        max_length=120,
        description="Company to research, e.g. Zoho.",
    )
    role: str = Field(
        min_length=1,
        max_length=160,
        description="Target role, e.g. Backend Engineer.",
    )

    @field_validator("company", "role", mode="before")
    @classmethod
    def _strip(cls, value: str) -> str:
        """Trim surrounding whitespace so ' ' cannot pass min_length."""
        return value.strip() if isinstance(value, str) else value


class PrepReport(BaseModel):
    """The three agent outputs for one company and role."""

    company: str
    role: str
    research: CompanyResearch
    interview_questions: InterviewQuestionSet
    resume_suggestions: ResumeSuggestionSet


@app.post(
    "/prep-report",
    response_model=PrepReport,
    summary="Generate a full interview prep report",
    responses={
        429: {"description": "Another report is already being generated."},
        502: {"description": "The agent pipeline or its providers failed."},
    },
)
def prep_report(request: PrepRequest) -> PrepReport:
    """Run the crew for one company and role.

    Declared as a sync ``def`` deliberately. CrewAI's kickoff blocks for
    minutes, so declaring this ``async def`` would stall the event loop and
    freeze every other connection. FastAPI runs a sync endpoint in its
    threadpool instead, which keeps the server responsive - and is what lets
    a second caller get a 429 back while the first request is still running.
    """
    if not _pipeline_lock.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "Another request is already processing, please retry shortly. "
                "Only one report is generated at a time to stay within the "
                "LLM provider's rate limit."
            ),
        )

    try:
        research, questions, suggestions = prepare(request.company, request.role)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Prep pipeline failed: {type(exc).__name__}.",
        ) from exc
    finally:
        _pipeline_lock.release()

    # prepare() reports its own failures by returning None rather than raising,
    # so a missing section is the signal that something upstream went wrong.
    missing = [
        name
        for name, value in (
            ("research", research),
            ("interview_questions", questions),
            ("resume_suggestions", suggestions),
        )
        if value is None
    ]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                f"Prep pipeline produced no {', '.join(missing)}. This is "
                "usually an LLM rate limit, a search failure, or a schema "
                "conversion failure; the server log has the cause."
            ),
        )

    return PrepReport(
        company=request.company,
        role=request.role,
        research=research,
        interview_questions=questions,
        resume_suggestions=suggestions,
    )
