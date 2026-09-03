"""Pipeline failure types.

Each carries the stage that failed, so a caller can map a failure to a
sensible response instead of guessing from a generic error. Before this,
prepare() swallowed everything and returned None, which meant the API could
not tell a rate limit from a search failure from a bad schema conversion.
"""

from openai import APIStatusError, RateLimitError

# Tavily's own errors, so a search-side rate limit is classified as one too.
try:  # pragma: no cover - tavily is a hard dependency, this is belt and braces
    from tavily.errors import UsageLimitExceededError
except ImportError:  # pragma: no cover
    UsageLimitExceededError = ()


class PrepError(Exception):
    """Base class for a failure somewhere in the prep pipeline."""

    def __init__(self, stage: str, message: str, cause: Exception | None = None):
        self.stage = stage
        self.message = message
        self.cause = cause
        super().__init__(f"[{stage}] {message}")


class CrewExecutionError(PrepError):
    """The agent crew itself failed - a tool, an agent, or CrewAI."""


class ConversionError(PrepError):
    """An agent produced prose, but it could not be coerced to its schema."""


class ProviderRateLimitError(PrepError):
    """An upstream provider rate-limited us. Retrying later may succeed."""

    def __init__(
        self,
        stage: str,
        message: str,
        cause: Exception | None = None,
        retry_after: float | None = None,
    ):
        super().__init__(stage, message, cause)
        self.retry_after = retry_after


class ConfigurationError(PrepError):
    """The pipeline is misconfigured - an unusable model or missing key."""


def is_rate_limit(exc: Exception) -> bool:
    """Is this exception an upstream rate limit rather than a real fault?

    Groq returns HTTP 429 for both per-minute and per-day token caps, which
    the OpenAI SDK raises as RateLimitError. Some providers surface it as a
    plain APIStatusError, so the status code is checked too.
    """
    if isinstance(exc, RateLimitError):
        return True
    if UsageLimitExceededError and isinstance(exc, UsageLimitExceededError):
        return True
    if isinstance(exc, APIStatusError) and exc.status_code == 429:
        return True
    return "rate_limit" in str(exc).lower() or "429" in str(exc)


def classify(stage: str, exc: Exception) -> PrepError:
    """Wrap a raw exception in the most specific PrepError that fits."""
    if is_rate_limit(exc):
        return ProviderRateLimitError(
            stage,
            f"Upstream provider rate limit hit during {stage}.",
            cause=exc,
        )
    return CrewExecutionError(
        stage, f"{type(exc).__name__} during {stage}: {exc}", cause=exc
    )
