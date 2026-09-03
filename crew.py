"""The three-agent crew - research, then interview questions and resume tips.

Lives at the project root rather than in agents/ because it composes agents
rather than being one, and because running it from here makes agents/ and
tools/ importable without any sys.path juggling.

The interview and resume tasks are siblings: both read the research, neither
reads the other.
"""

import logging
import os
import sys
import time
from typing import TypeVar

from crewai import Crew, Process
from openai import OpenAI
from pydantic import BaseModel

from agents.interview_agent import build_interview_agent, build_interview_task
from agents.research_agent import (
    CURRENT_YEAR,
    GROQ_BASE_URL,
    MODEL,
    build_llm,
    build_research_agent,
    build_research_task,
)
from agents.resume_agent import build_resume_agent, build_resume_task
from errors import (
    ConfigurationError,
    ConversionError,
    PrepError,
    ProviderRateLimitError,
    classify,
    is_rate_limit,
)
from logging_config import setup_logging
from schemas import CompanyResearch, InterviewQuestionSet, ResumeSuggestionSet

logger = logging.getLogger(__name__)

ModelT = TypeVar("ModelT", bound=BaseModel)

# Set by the task callback so per-agent timing can be derived; CrewAI does not
# expose task start times.
_last_task_finished: float | None = None

# Verbatim conversion emits roughly as much JSON as the prose it is given,
# plus field scaffolding. Headroom is cheap; a truncated document is not.
STRUCTURING_MAX_TOKENS = 8000

# Structuring happens after the crew finishes, not inside it. CrewAI's
# output_pydantic sends the schema on the same call that carries the agent's
# tools, and Groq rejects that combination outright ("tool call validation
# failed"), so every tool-using agent fails. Converting the finished prose in
# a separate, tool-free call sidesteps it entirely and is reliable.
STRUCTURING_SYSTEM_PROMPT = (
    "You convert a finished report into the given schema. Copy the content "
    "across exactly as written: preserve every figure, metric, product name "
    "and phrasing verbatim. Do not summarise, reword, embellish, reorder or "
    "drop anything, and never add a fact the report does not contain. Split "
    "the prose into the schema's fields; if a field has no matching content, "
    "return an empty list for it."
)


def _log_task_finished(output) -> None:
    """Log each task as it completes, with the agent that produced it.

    CrewAI runs the tasks internally, so this callback is the only place a
    per-agent boundary is visible from outside.
    """
    global _last_task_finished
    now = time.perf_counter()
    elapsed = now - _last_task_finished if _last_task_finished else 0.0
    _last_task_finished = now

    logger.info(
        "agent finished | agent=%s | %.1fs | %d chars produced",
        getattr(output, "agent", "unknown"),
        elapsed,
        len(str(output)),
    )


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
        task_callback=_log_task_finished,
        verbose=False,
    )


def _structuring_client() -> tuple[OpenAI, str]:
    """An OpenAI-compatible client and model id for the conversion calls."""
    if MODEL.startswith("groq/"):
        return (
            OpenAI(api_key=os.getenv("GROQ_API_KEY"), base_url=GROQ_BASE_URL),
            MODEL.removeprefix("groq/"),
        )
    if MODEL.startswith("openai/"):
        return OpenAI(), MODEL.removeprefix("openai/")

    raise ConfigurationError(
        "structuring", f"No schema-parsing client for model {MODEL!r}."
    )


def structure(
    prose: str, model_cls: type[ModelT], company: str, role: str
) -> ModelT:
    """Convert one agent's prose output into its schema.

    No tools are involved in this call, which is precisely why it works.
    Raises ConversionError or ProviderRateLimitError rather than returning
    None, so the caller can tell an empty result from a failed one.
    """
    stage = f"structuring:{model_cls.__name__}"

    if not prose:
        raise ConversionError(stage, "The agent produced no prose to convert.")

    api, model_id = _structuring_client()

    try:
        completion = api.beta.chat.completions.parse(
            model=model_id,
            messages=[
                {"role": "system", "content": STRUCTURING_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Company: {company}\nRole: {role}\n\nReport:\n{prose}",
                },
            ],
            response_format=model_cls,
            # The research brief is the longest output and its JSON overflows
            # the default cap, which surfaces as json_validate_failed rather
            # than as a truncation error.
            max_completion_tokens=STRUCTURING_MAX_TOKENS,
        )
    except Exception as exc:
        if is_rate_limit(exc):
            raise ProviderRateLimitError(
                stage, "Rate limited while converting output to schema.", exc
            ) from exc
        raise ConversionError(
            stage,
            f"Could not convert {model_cls.__name__} for {company!r}/{role!r}: "
            f"{type(exc).__name__}: {exc}",
            exc,
        ) from exc

    parsed = completion.choices[0].message.parsed
    if parsed is None:
        raise ConversionError(
            stage, f"Provider returned no parsable {model_cls.__name__}."
        )
    return parsed


def prepare(
    company: str, role: str
) -> tuple[CompanyResearch, InterviewQuestionSet, ResumeSuggestionSet]:
    """Run the crew, then convert each prose output into its schema.

    Raises a PrepError subclass naming the stage that failed, rather than
    returning None and leaving the caller to guess why.
    """
    global _last_task_finished
    started = time.perf_counter()
    _last_task_finished = started
    logger.info("prep started | company=%s role=%s", company, role)

    try:
        result = build_prep_crew().kickoff(
            inputs={"company": company, "role": role, "year": CURRENT_YEAR}
        )
    except PrepError:
        raise
    except Exception as exc:
        logger.exception("crew execution failed | company=%s role=%s", company, role)
        raise classify("crew", exc) from exc

    elapsed = time.perf_counter() - started
    logger.info("crew finished in %.1fs | converting outputs to schemas", elapsed)

    prose = [str(t) for t in result.tasks_output]
    prose += [""] * (3 - len(prose))

    outputs = []
    for text, model_cls in (
        (prose[0], CompanyResearch),
        (prose[1], InterviewQuestionSet),
        (prose[2], ResumeSuggestionSet),
    ):
        convert_started = time.perf_counter()
        model = structure(text, model_cls, company, role)
        logger.info(
            "converted %s in %.1fs | %d chars of prose",
            model_cls.__name__,
            time.perf_counter() - convert_started,
            len(text),
        )
        outputs.append(model)

    logger.info(
        "prep complete in %.1fs | company=%s role=%s",
        time.perf_counter() - started,
        company,
        role,
    )
    return outputs[0], outputs[1], outputs[2]


if __name__ == "__main__":
    # LLM output carries rupee signs and curly quotes, which crash cp1252.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    setup_logging()

    cases = [("Zoho", "Backend Engineer - Database and Query Performance")]

    for company, role in cases:
        print("#" * 70)
        print(f"# {company} - {role}")
        print("#" * 70)

        research, questions, resume = prepare(company, role)

        print("\n" + "=" * 70)
        print(f"RESEARCH  ({type(research).__name__})")
        print("=" * 70)
        if research is None:
            print("(schema conversion failed)")
        else:
            print(f"company: {research.company}")
            for field in (
                "what_they_do",
                "recent_news",
                "what_a_candidate_should_know",
                "talking_points",
            ):
                values = getattr(research, field)
                print(f"\n{field}  ({len(values)} items)")
                for v in values:
                    print(f"  - {v}")

        print("\n" + "=" * 70)
        print(f"INTERVIEW QUESTIONS  ({type(questions).__name__})")
        print("=" * 70)
        if questions is None:
            print("(schema conversion failed)")
        else:
            print(f"company: {questions.company} | role: {questions.role}")
            print(f"questions: {len(questions.questions)}")
            for i, q in enumerate(questions.questions, start=1):
                print(f"\n  [{i}] question : {q.question}")
                print(f"      rationale: {q.rationale}")

        print("\n" + "=" * 70)
        print(f"RESUME SUGGESTIONS  ({type(resume).__name__})")
        print("=" * 70)
        if resume is None:
            print("(schema conversion failed)")
        else:
            print(f"company: {resume.company} | role: {resume.role}")
            print(f"bullets: {len(resume.bullets)} | gaps: {len(resume.gaps)}")
            for i, b in enumerate(resume.bullets, start=1):
                print(f"\n  [{i}] bullet   : {b.bullet}")
                print(f"      rationale: {b.rationale}")
            for g in resume.gaps:
                print(f"\n  gap: {g}")

        print()
