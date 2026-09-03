"""Request validation on POST /prep-report.

These were manual checks in Phase 6; here they are automated. A validation
failure must be rejected before the pipeline runs, so a malformed request
never costs tokens.
"""

import pytest

from tests.conftest import VALID_BODY

MAX_COMPANY = 120
MAX_ROLE = 160


def test_valid_request_is_accepted(client, stub_success):
    """The happy path still works, so the rejections below mean something."""
    response = client.post("/prep-report", json=VALID_BODY)

    assert response.status_code == 200
    body = response.json()
    assert body["company"] == "Zoho"
    assert body["role"] == "Backend Engineer"
    assert set(body) == {
        "company",
        "role",
        "research",
        "interview_questions",
        "resume_suggestions",
    }


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"company": "", "role": "Backend Engineer"}, id="empty-company"),
        pytest.param({"company": "Zoho", "role": ""}, id="empty-role"),
        pytest.param({"company": "", "role": ""}, id="both-empty"),
    ],
)
def test_empty_strings_rejected(client, stub_success, body):
    assert client.post("/prep-report", json=body).status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"company": "   ", "role": "Backend Engineer"}, id="spaces-company"),
        pytest.param({"company": "Zoho", "role": "\t\n "}, id="whitespace-role"),
    ],
)
def test_whitespace_only_rejected(client, stub_success, body):
    """min_length alone would let '   ' through; the strip validator catches it."""
    assert client.post("/prep-report", json=body).status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"company": "A" * (MAX_COMPANY + 1), "role": "Dev"}, id="company-too-long"),
        pytest.param({"company": "Zoho", "role": "R" * (MAX_ROLE + 1)}, id="role-too-long"),
    ],
)
def test_over_length_rejected(client, stub_success, body):
    assert client.post("/prep-report", json=body).status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"role": "Backend Engineer"}, id="missing-company"),
        pytest.param({"company": "Zoho"}, id="missing-role"),
        pytest.param({}, id="missing-both"),
    ],
)
def test_missing_fields_rejected(client, stub_success, body):
    assert client.post("/prep-report", json=body).status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"company": "A" * MAX_COMPANY, "role": "Dev"}, id="company-at-limit"),
        pytest.param({"company": "Zoho", "role": "R" * MAX_ROLE}, id="role-at-limit"),
    ],
)
def test_boundary_lengths_accepted(client, stub_success, body):
    """Exactly at the limit is valid; only over it is not."""
    assert client.post("/prep-report", json=body).status_code == 200


def test_surrounding_whitespace_is_trimmed(client, stub_success):
    """A padded but otherwise valid value is accepted, and echoed back clean."""
    response = client.post(
        "/prep-report", json={"company": "  Zoho  ", "role": "  Backend Engineer  "}
    )

    assert response.status_code == 200
    assert response.json()["company"] == "Zoho"
    assert response.json()["role"] == "Backend Engineer"


def test_invalid_request_never_reaches_the_pipeline(client, monkeypatch):
    """A rejected request must not call prepare() - that is what costs tokens."""
    calls = []

    def spy_prepare(company, role):  # pragma: no cover - must never run
        calls.append((company, role))
        raise AssertionError("prepare() was called for an invalid request")

    monkeypatch.setattr("api.prepare", spy_prepare)

    assert client.post("/prep-report", json={"company": "", "role": ""}).status_code == 422
    assert calls == []
