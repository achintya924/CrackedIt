"""Single-flight concurrency control on POST /prep-report.

One report at a time: a full run makes six LLM calls and Groq's free tier
caps at 8000 tokens per minute, so two concurrent runs fail together. The
second caller is rejected rather than queued, and the rejection must happen
before the pipeline is entered so it costs nothing upstream.
"""

import threading

import api
from tests.conftest import VALID_BODY, make_report


def test_second_request_is_rejected_while_first_runs(client, monkeypatch):
    """A concurrent caller gets 429, and does not wait for the first."""
    entered = threading.Event()
    release = threading.Event()

    def blocking_prepare(company, role):
        entered.set()
        release.wait(timeout=10)
        return make_report(company, role)

    monkeypatch.setattr(api, "prepare", blocking_prepare)
    try:
        first_result = {}

        def run_first():
            first_result["response"] = client.post("/prep-report", json=VALID_BODY)

        worker = threading.Thread(target=run_first)
        worker.start()
        assert entered.wait(timeout=10), "first request never entered the pipeline"

        second = client.post("/prep-report", json=VALID_BODY)

        release.set()
        worker.join(timeout=15)

        assert second.status_code == 429
        assert "already processing" in second.json()["detail"]
        assert first_result["response"].status_code == 200
    finally:
        release.set()


def test_rejected_request_never_enters_the_pipeline(client, monkeypatch):
    """The 429 must be issued before prepare() runs, or it would cost tokens."""
    entered = threading.Event()
    release = threading.Event()
    call_count = []

    def counting_prepare(company, role):
        call_count.append((company, role))
        entered.set()
        release.wait(timeout=10)
        return make_report(company, role)

    monkeypatch.setattr(api, "prepare", counting_prepare)
    try:
        worker = threading.Thread(
            target=lambda: client.post("/prep-report", json=VALID_BODY)
        )
        worker.start()
        assert entered.wait(timeout=10)

        client.post("/prep-report", json=VALID_BODY)
        client.post("/prep-report", json=VALID_BODY)

        release.set()
        worker.join(timeout=15)

        # Three requests were made; only the first should have run the pipeline.
        assert len(call_count) == 1
    finally:
        release.set()


def test_lock_is_released_after_success(client, stub_success):
    """Back-to-back sequential requests both succeed."""
    assert client.post("/prep-report", json=VALID_BODY).status_code == 200
    assert not api._pipeline_lock.locked()
    assert client.post("/prep-report", json=VALID_BODY).status_code == 200


def test_lock_is_released_after_failure(client, stub_failure):
    """A failed request must not wedge the service for everyone after it."""
    stub_failure(RuntimeError("pipeline exploded"))

    assert client.post("/prep-report", json=VALID_BODY).status_code == 502
    assert not api._pipeline_lock.locked(), "lock held after a failure"


def test_lock_is_reacquirable_after_failure(client, stub_failure, monkeypatch):
    """After a failure, the next caller can still get a report."""
    stub_failure(RuntimeError("transient blowup"))
    assert client.post("/prep-report", json=VALID_BODY).status_code == 502

    # Reinstate a working pipeline for the follow-up request.
    monkeypatch.setattr(api, "prepare", lambda company, role: make_report(company, role))
    assert client.post("/prep-report", json=VALID_BODY).status_code == 200
