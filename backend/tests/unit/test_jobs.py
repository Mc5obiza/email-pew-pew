import threading
import time

import pytest

from helper import jobs
from helper.models import GeneratedEmail, ResumeSummary


pytestmark = pytest.mark.unit


def _rows(count):
    return [
        {
            "worksheet": "Sheet",
            "row_number": number,
            "company": f"Company {number}",
            "internship_subject": "Software",
            "recipient": f"contact{number}@example.com",
        }
        for number in range(1, count + 1)
    ]


def _email(row, _summary):
    return GeneratedEmail(subject=row["company"], greeting="Hi", body="Body", signature="Me")


def _wait(job):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        _, finished, rows = job.changes_since(-1)
        if finished:
            return rows
        time.sleep(0.01)
    raise AssertionError("The job did not finish.")


def test_rows_run_in_parallel_and_resume_is_summarized_once() -> None:
    summaries = []
    both_running = threading.Barrier(2, timeout=3)

    def generate(row, summary):
        both_running.wait()  # Fails unless two rows run at the same time.
        return _email(row, summary)

    def summarize():
        summaries.append(1)
        return ResumeSummary()

    rows = _wait(jobs.create_job(_rows(2), summarize, generate))

    assert [row["status"] for row in rows] == ["done", "done"]
    assert rows[1]["email"]["subject"] == "Company 2"
    assert len(summaries) == 1


def test_one_failed_row_can_be_retried_without_repeating_the_others() -> None:
    attempts = []

    def generate(row, summary):
        attempts.append(row["company"])
        if row["company"] == "Company 2" and attempts.count("Company 2") == 1:
            raise RuntimeError("secret provider detail")
        return _email(row, summary)

    job = jobs.create_job(_rows(3), ResumeSummary, generate)
    rows = _wait(job)
    assert [row["status"] for row in rows] == ["done", "failed", "done"]
    assert "secret" not in rows[1]["error"]

    assert job.retry_failed(0) == 0  # A finished row is left alone.
    assert job.retry_failed(1) == 1

    assert [row["status"] for row in _wait(job)] == ["done"] * 3
    assert attempts.count("Company 1") == attempts.count("Company 3") == 1


def test_repeated_failures_stop_the_job_and_retry_all_resumes_it() -> None:
    attempts = []
    broken = True

    def generate(row, summary):
        attempts.append(row["company"])
        if broken:
            raise RuntimeError("provider down")
        return _email(row, summary)

    job = jobs.create_job(_rows(20), ResumeSummary, generate)
    rows = _wait(job)

    # Rows already running when the limit is reached may still finish.
    assert len(attempts) < 10
    assert all(row["status"] == "failed" for row in rows)
    assert rows[-1]["error"] == jobs.NOT_ATTEMPTED_MESSAGE

    broken = False
    assert job.retry_failed() == 20
    assert all(row["status"] == "done" for row in _wait(job))


def test_stop_cancels_waiting_rows_but_keeps_running_ones() -> None:
    release = threading.Event()
    started = threading.Event()
    running = []  # Any worker can start first, so row 0 is not always among these.

    def generate(row, summary):
        running.append(row["row_number"] - 1)
        started.set()
        release.wait(3)
        return _email(row, summary)

    job = jobs.create_job(_rows(12), ResumeSummary, generate)
    assert started.wait(3)
    job.stop()
    release.set()
    rows = _wait(job)

    assert all(rows[index]["status"] == "done" for index in running)
    assert rows[-1]["error"] == jobs.STOPPED_MESSAGE


def test_only_changed_rows_are_returned() -> None:
    job = jobs.create_job(_rows(2), ResumeSummary, _email)
    _wait(job)
    version, _, _ = job.changes_since(-1)

    assert job.changes_since(version)[2] == []


def test_finished_jobs_expire(monkeypatch) -> None:
    job = jobs.create_job(_rows(1), ResumeSummary, _email)
    _wait(job)
    monkeypatch.setattr(jobs, "FINISHED_JOB_TTL_SECONDS", -1)

    jobs.create_job(_rows(1), ResumeSummary, _email)

    assert jobs.get_job(job.id) is None
