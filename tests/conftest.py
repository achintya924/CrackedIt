"""Shared fixtures.

Nothing in this suite touches Groq, Tavily or the embedding model: every
test replaces crew.prepare() with a stub. A test that spends tokens would
be a bug in the test, not a feature.
"""

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import api  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from schemas import (  # noqa: E402
    CompanyResearch,
    InterviewQuestion,
    InterviewQuestionSet,
    ResumeBullet,
    ResumeSuggestionSet,
)

VALID_BODY = {"company": "Zoho", "role": "Backend Engineer"}


@pytest.fixture
def client() -> TestClient:
    """A test client for the API."""
    return TestClient(api.app)


@pytest.fixture(autouse=True)
def released_lock():
    """Guarantee the pipeline lock is free before and after every test.

    A test that leaves it held would make every later test fail with 429,
    which is a confusing way to discover an unrelated bug.
    """
    if api._pipeline_lock.locked():  # pragma: no cover - defensive
        api._pipeline_lock.release()
    yield
    if api._pipeline_lock.locked():
        api._pipeline_lock.release()


def make_report(company: str = "Zoho", role: str = "Backend Engineer"):
    """A minimal but schema-valid set of the three agent outputs."""
    return (
        CompanyResearch(
            company=company,
            what_they_do=["Builds an integrated SaaS suite."],
            recent_news=["Launched an ERP product."],
            what_a_candidate_should_know=["Hybrid work model."],
            talking_points=["Ask about the ERP rollout."],
        ),
        InterviewQuestionSet(
            company=company,
            role=role,
            questions=[
                InterviewQuestion(question="How would you index this?", rationale="Tests SQL depth.")
            ],
        ),
        ResumeSuggestionSet(
            company=company,
            role=role,
            bullets=[ResumeBullet(bullet="Built a query engine.", rationale="Matches their stack.")],
            gaps=[],
        ),
    )


@pytest.fixture
def stub_success(monkeypatch):
    """Replace prepare() with one that succeeds instantly and spends nothing."""

    def fake_prepare(company: str, role: str):
        return make_report(company, role)

    monkeypatch.setattr(api, "prepare", fake_prepare)
    return fake_prepare


@pytest.fixture
def stub_failure(monkeypatch):
    """Replace prepare() with one that raises whatever the test supplies."""

    def install(exc: Exception):
        def fake_prepare(company: str, role: str):
            raise exc

        monkeypatch.setattr(api, "prepare", fake_prepare)

    return install
