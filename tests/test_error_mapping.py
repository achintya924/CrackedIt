"""Error classification and its mapping to HTTP status codes.

Before Phase 7 every failure surfaced as a generic 502, so a caller could
not tell "retry in a minute" from "this is broken". These tests pin the
distinction down.
"""

import httpx
import pytest
from openai import APIStatusError, RateLimitError

from errors import (
    ConfigurationError,
    ConversionError,
    CrewExecutionError,
    PrepError,
    ProviderRateLimitError,
    classify,
    is_rate_limit,
)
from tests.conftest import VALID_BODY


def _rate_limit_error() -> RateLimitError:
    """A real openai.RateLimitError, as Groq's 429 arrives in practice."""
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return RateLimitError(
        "429 tokens per minute exceeded",
        response=httpx.Response(429, request=request),
        body=None,
    )


# --- status code mapping ------------------------------------------------


@pytest.mark.parametrize(
    ("exception", "expected_status"),
    [
        pytest.param(
            ProviderRateLimitError("crew", "rate limited"), 429, id="rate-limit-crew"
        ),
        pytest.param(
            ProviderRateLimitError("structuring:CompanyResearch", "rate limited"),
            429,
            id="rate-limit-structuring",
        ),
        pytest.param(
            ConversionError("structuring:CompanyResearch", "bad json"),
            502,
            id="conversion-error",
        ),
        pytest.param(CrewExecutionError("crew", "tavily died"), 502, id="crew-error"),
        pytest.param(
            ConfigurationError("structuring", "no client"), 500, id="configuration-error"
        ),
        pytest.param(ValueError("something unforeseen"), 502, id="unexpected-error"),
    ],
)
def test_exception_maps_to_status(client, stub_failure, exception, expected_status):
    stub_failure(exception)

    response = client.post("/prep-report", json=VALID_BODY)

    assert response.status_code == expected_status
    assert "detail" in response.json()


def test_rate_limit_is_not_reported_as_a_server_fault(client, stub_failure):
    """429 rather than 502: retrying later genuinely may succeed."""
    stub_failure(ProviderRateLimitError("crew", "rate limited"))

    response = client.post("/prep-report", json=VALID_BODY)

    assert response.status_code == 429
    assert "rate limit" in response.json()["detail"].lower()


def test_retry_after_header_is_passed_through(client, stub_failure):
    """When the provider says how long to wait, the caller is told."""
    stub_failure(ProviderRateLimitError("crew", "rate limited", None, 42))

    response = client.post("/prep-report", json=VALID_BODY)

    assert response.status_code == 429
    assert response.headers["retry-after"] == "42"


def test_retry_after_absent_when_provider_gave_none(client, stub_failure):
    stub_failure(ProviderRateLimitError("crew", "rate limited"))

    response = client.post("/prep-report", json=VALID_BODY)

    assert "retry-after" not in response.headers


def test_failure_detail_names_the_stage(client, stub_failure):
    """The stage is the useful part of the message for whoever is debugging."""
    stub_failure(ConversionError("structuring:ResumeSuggestionSet", "bad json"))

    detail = client.post("/prep-report", json=VALID_BODY).json()["detail"]

    assert "structuring:ResumeSuggestionSet" in detail


def test_unexpected_error_does_not_leak_internals(client, stub_failure):
    """An unforeseen failure reports its type, not its message or traceback."""
    stub_failure(ValueError("secret internal detail: /home/user/key.pem"))

    detail = client.post("/prep-report", json=VALID_BODY).json()["detail"]

    assert "ValueError" in detail
    assert "key.pem" not in detail


# --- classifier ---------------------------------------------------------


def test_openai_rate_limit_is_detected():
    assert is_rate_limit(_rate_limit_error()) is True


def test_api_status_error_429_is_detected():
    request = httpx.Request("POST", "https://api.groq.com/")
    exc = APIStatusError(
        "too many requests", response=httpx.Response(429, request=request), body=None
    )
    assert is_rate_limit(exc) is True


def test_ordinary_exception_is_not_a_rate_limit():
    assert is_rate_limit(ValueError("nope")) is False


def test_classify_wraps_rate_limit_as_provider_error():
    wrapped = classify("crew", _rate_limit_error())

    assert isinstance(wrapped, ProviderRateLimitError)
    assert wrapped.stage == "crew"
    assert isinstance(wrapped.cause, RateLimitError)


def test_classify_wraps_other_errors_as_crew_execution_error():
    original = ValueError("boom")
    wrapped = classify("crew", original)

    assert isinstance(wrapped, CrewExecutionError)
    assert not isinstance(wrapped, ProviderRateLimitError)
    assert wrapped.cause is original


def test_prep_errors_carry_stage_and_cause():
    """The API and the logs both depend on these attributes existing."""
    cause = ValueError("underlying")
    error = ConversionError("structuring:CompanyResearch", "could not parse", cause)

    assert isinstance(error, PrepError)
    assert error.stage == "structuring:CompanyResearch"
    assert error.cause is cause
    assert "structuring:CompanyResearch" in str(error)
