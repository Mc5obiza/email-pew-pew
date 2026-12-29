from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

import main
from helper import demo, uploads
from helper.models import GeneratedEmail, ResumeSummary


pytestmark = pytest.mark.integration

REQUEST = {"resume_text": "Python developer", "company_description": "An AI company"}


class FakeGraph:
    def invoke(self, _state):
        return {
            "email_final": GeneratedEmail(
                subject="Hi", greeting="Hello,", body="Body", signature="Me"
            )
        }


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "email_graph", FakeGraph())
    monkeypatch.setattr(main, "summarize_resume", lambda _text: ResumeSummary())
    monkeypatch.setattr(main, "quota", demo.AiQuota())
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("DEMO_ACTIONS_PER_HOUR", "2")
    monkeypatch.setenv("DEMO_ACTIONS_PER_DAY", "3")
    monkeypatch.setenv("CLIENT_IP_HEADER", "CF-Connecting-IP")
    with TestClient(main.app) as test_client:
        yield test_client


def _generate(client, address, **headers):
    return client.post(
        "/generate-email", json=REQUEST, headers={"CF-Connecting-IP": address, **headers}
    )


def _start_batch(client, rows):
    workbook = Workbook()
    workbook.active.append(["Company name", "Internship subject", "Contact email"])
    for number in range(rows):
        workbook.active.append([f"Company {number}", "Software", f"c{number}@example.com"])
    content = BytesIO()
    workbook.save(content)
    return client.post(
        "/bulk-jobs",
        files={
            "resume_file": ("resume.txt", b"Python developer"),
            "spreadsheet_file": ("rows.xlsx", content.getvalue()),
        },
    )


def test_demo_is_off_by_default(client, monkeypatch) -> None:
    monkeypatch.delenv("DEMO_MODE")

    assert client.get("/config").json() == {"demo": False, "max_bulk_rows": None}
    assert [_generate(client, "1.1.1.1").status_code for _ in range(5)] == [200] * 5


def test_demo_switches_gmail_off(client) -> None:
    assert client.get("/config").json()["demo"] is True
    message = {"recipient": "a@example.com", "subject": "Hi", "body": "Hello"}

    assert client.get("/auth/gmail/status").status_code == 403
    assert client.get("/auth/gmail/login").status_code == 403
    assert client.get("/auth/gmail/callback").status_code == 403
    assert client.post("/auth/gmail/send", json=message).status_code == 403
    assert client.delete("/auth/gmail/disconnect").status_code == 403


def test_each_visitor_has_an_hourly_limit(client) -> None:
    assert [_generate(client, "1.1.1.1").status_code for _ in range(3)] == [200, 200, 429]
    assert _generate(client, "2.2.2.2").status_code == 200


def test_a_forged_forwarded_address_does_not_reset_the_limit(client) -> None:
    codes = [
        _generate(client, "1.1.1.1", **{"X-Forwarded-For": f"9.9.9.{number}"}).status_code
        for number in range(3)
    ]

    assert codes == [200, 200, 429]


def test_all_visitors_share_a_daily_limit(client) -> None:
    codes = [_generate(client, f"1.1.1.{number}").status_code for number in range(4)]

    assert codes == [200, 200, 200, 429]


def test_used_actions_are_given_back_after_an_hour(client, monkeypatch) -> None:
    now = [1000.0]
    monkeypatch.setattr(demo.time, "monotonic", lambda: now[0])
    assert [_generate(client, "1.1.1.1").status_code for _ in range(3)] == [200, 200, 429]

    now[0] += demo.HOUR

    assert _generate(client, "1.1.1.1").status_code == 200


def test_a_batch_uses_one_action_per_row(client) -> None:
    assert _start_batch(client, 3).status_code == 429
    assert _start_batch(client, 2).status_code == 202
    assert _start_batch(client, 1).status_code == 429


def test_demo_batches_have_a_row_limit(client) -> None:
    response = _start_batch(client, demo.MAX_BULK_ROWS + 1)

    assert response.status_code == 422
    assert "Use the filter" in response.json()["detail"]


def test_large_uploads_are_refused(client) -> None:
    too_large = b"x" * (uploads.MAX_REQUEST_BYTES + 1)
    origin = {"Origin": "http://localhost:5173"}

    declared = client.post(
        "/check-email", files={"resume_file": ("resume.txt", too_large)}, headers=origin
    )
    # A generator is sent in chunks, without a declared size.
    chunked = client.post(
        "/generate-email",
        content=(too_large[start : start + 65536] for start in range(0, len(too_large), 65536)),
        headers={"Content-Type": "application/json", **origin},
    )

    assert declared.status_code == chunked.status_code == 413
    assert "too large" in declared.json()["detail"]
    # Without this header the browser hides the message from the page.
    assert "access-control-allow-origin" in declared.headers
    assert "access-control-allow-origin" in chunked.headers


def test_overlong_job_postings_are_refused(client) -> None:
    response = client.post(
        "/generate-email/from-file",
        files={"resume_file": ("resume.txt", b"Python developer")},
        data={"company_description": "x" * 20_001},
    )

    assert response.status_code == 422
