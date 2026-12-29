"""In-memory bulk generation jobs.

Jobs live in this process only: resumes and drafts are never written to disk, and a
restart clears them. This matches the single backend instance the Gmail storage expects.
"""

import logging
import os
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional

from .models import GeneratedEmail, ResumeSummary


logger = logging.getLogger(__name__)

# Repeated failures mean the model provider is down or misconfigured, so stop
# instead of failing hundreds of rows one by one.
MAX_CONSECUTIVE_FAILURES = 3
FINISHED_JOB_TTL_SECONDS = 60 * 60
FAILED_MESSAGE = "The AI model could not generate this email. Retry in a moment."
NOT_ATTEMPTED_MESSAGE = "Not attempted after repeated failures."
STOPPED_MESSAGE = "Stopped before this email was generated."

_executor = ThreadPoolExecutor(
    max_workers=int(os.getenv("BULK_CONCURRENCY", "3")), thread_name_prefix="bulk"
)
_jobs: Dict[str, "BulkJob"] = {}
_jobs_lock = threading.Lock()


class BulkJob:
    def __init__(
        self,
        rows: List[Dict[str, Any]],
        summarize: Callable[[], ResumeSummary],
        generate: Callable[[Dict[str, Any], ResumeSummary], GeneratedEmail],
    ) -> None:
        self.id = secrets.token_urlsafe(24)
        self._sources = rows
        self._summarize = summarize
        self._generate = generate
        self._summary: Optional[ResumeSummary] = None
        self._summary_lock = threading.Lock()
        self._lock = threading.Lock()
        self._version = 0
        self._consecutive_failures = 0
        self._stop_reason = ""
        self._finished_at: Optional[float] = None
        self._rows = [
            {
                "index": index,
                "worksheet": row["worksheet"],
                "row_number": row["row_number"],
                "company": row["company"],
                "internship_subject": row["internship_subject"],
                "recipient": row["recipient"],
                "status": "queued",
                "email": None,
                "error": "",
                "version": 0,
            }
            for index, row in enumerate(rows)
        ]

    def start(self) -> None:
        for index in range(len(self._rows)):
            _executor.submit(self._run, index)

    def _update(self, index: int, **values: Any) -> None:
        """Change a row. The caller must hold the lock."""
        self._version += 1
        self._rows[index].update(values, version=self._version)
        finished = all(row["status"] in ("done", "failed") for row in self._rows)
        self._finished_at = time.monotonic() if finished else None

    def _resume_summary(self) -> ResumeSummary:
        with self._summary_lock:
            if self._summary is None:
                self._summary = self._summarize()
            return self._summary

    def _run(self, index: int) -> None:
        with self._lock:
            if self._rows[index]["status"] != "queued":
                return
            if self._stop_reason:
                self._update(index, status="failed", error=self._stop_reason)
                return
            self._update(index, status="running")
        try:
            email = self._generate(self._sources[index], self._resume_summary())
        except Exception:
            logger.exception("Bulk email generation failed.")
            with self._lock:
                self._consecutive_failures += 1
                if self._consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    self._stop_reason = self._stop_reason or NOT_ATTEMPTED_MESSAGE
                self._update(index, status="failed", error=FAILED_MESSAGE)
            return
        with self._lock:
            self._consecutive_failures = 0
            self._update(index, status="done", email=email.model_dump(), error="")

    def stop(self) -> None:
        with self._lock:
            self._stop_reason = STOPPED_MESSAGE
            for row in self._rows:
                if row["status"] == "queued":
                    self._update(row["index"], status="failed", error=STOPPED_MESSAGE)

    def count_failed(self, index: Optional[int] = None) -> int:
        with self._lock:
            return sum(
                row["status"] == "failed" and index in (None, row["index"])
                for row in self._rows
            )

    def retry_failed(self, index: Optional[int] = None) -> int:
        """Queue one failed row again, or all of them. Returns how many were queued."""
        with self._lock:
            indexes = [
                row["index"]
                for row in self._rows
                if row["status"] == "failed" and index in (None, row["index"])
            ]
            if indexes:
                self._stop_reason = ""
                self._consecutive_failures = 0
            for failed_index in indexes:
                self._update(failed_index, status="queued", error="")
        for failed_index in indexes:
            _executor.submit(self._run, failed_index)
        return len(indexes)

    def changes_since(self, version: int) -> tuple[int, bool, List[Dict[str, Any]]]:
        """Return the current version, whether the job is finished, and the changed rows."""
        with self._lock:
            rows = [
                {key: value for key, value in row.items() if key != "version"}
                for row in self._rows
                if row["version"] > version or version < 0
            ]
            return self._version, self._finished_at is not None, rows

    def is_expired(self) -> bool:
        with self._lock:
            return (
                self._finished_at is not None
                and time.monotonic() - self._finished_at > FINISHED_JOB_TTL_SECONDS
            )


def create_job(
    rows: List[Dict[str, Any]],
    summarize: Callable[[], ResumeSummary],
    generate: Callable[[Dict[str, Any], ResumeSummary], GeneratedEmail],
) -> BulkJob:
    job = BulkJob(rows, summarize, generate)
    with _jobs_lock:
        for job_id in [key for key, value in _jobs.items() if value.is_expired()]:
            del _jobs[job_id]
        _jobs[job.id] = job
    job.start()
    return job


def get_job(job_id: str) -> Optional[BulkJob]:
    with _jobs_lock:
        return _jobs.get(job_id)
