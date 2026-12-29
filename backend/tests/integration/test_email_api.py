import json
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableLambda
from openpyxl import Workbook

import main
from helper.models import (
    ClaimEvidence,
    Critique,
    GeneratedEmail,
    ResumeSummary,
    SentenceCheck,
)


pytestmark = pytest.mark.integration


class FakeEmailGraph:
    def __init__(self) -> None:
        self.states = []
        self.email = GeneratedEmail(
            subject="Internship application",
            greeting="Hello,",
            body="I am interested in the internship.",
            signature="Best regards",
            claims=[
                ClaimEvidence(
                    sentence="I know Python.", status="supported", evidence=["Python developer"]
                )
            ],
        )

    def invoke(self, state):
        self.states.append(state)
        return {"email_final": self.email}


def test_generate_email_route_uses_graph_and_returns_structured_email(monkeypatch) -> None:
    graph = FakeEmailGraph()
    monkeypatch.setattr(main, "email_graph", graph)

    with TestClient(main.app) as client:
        response = client.post(
            "/generate-email",
            json={
                "resume_text": "Python developer",
                "company_description": "An AI research company",
                "sender_name": "Applicant",
                "sender_email": "applicant@example.com",
            },
        )

    assert response.status_code == 200
    assert response.json() == graph.email.model_dump()
    assert graph.states[0]["resume_text"] == "Python developer"
    assert graph.states[0]["sender_name"] == "Applicant"


def test_generate_email_route_rejects_missing_required_fields(monkeypatch) -> None:
    graph = FakeEmailGraph()
    monkeypatch.setattr(main, "email_graph", graph)

    with TestClient(main.app) as client:
        response = client.post("/generate-email", json={"resume_text": "Python"})

    assert response.status_code == 422
    assert graph.states == []


def test_health_route_reports_application_status() -> None:
    with TestClient(main.app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def _workbook(row_count: int) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Internship subject", "Company name", "Contact email"])
    for number in range(1, row_count + 1):
        sheet.append(["Software", f"Company {number}", f"contact{number}@example.com"])
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def _post_bulk(client: TestClient, row_count: int):
    return client.post(
        "/bulk-jobs",
        files={
            "resume_file": ("resume.txt", b"Python developer", "text/plain"),
            "spreadsheet_file": ("rows.xlsx", _workbook(row_count), "application/octet-stream"),
        },
    )


def _stream_rows(client: TestClient, job_id: str) -> list:
    """Read the event stream to its end and return the last state of every row."""
    text = client.get(f"/bulk-jobs/{job_id}/events").text
    assert text.rstrip().endswith("event: finished\ndata: {}")
    rows = {}
    for line in text.splitlines():
        if line.startswith("data: ") and "rows" in line:
            rows.update({row["index"]: row for row in json.loads(line[6:])["rows"]})
    return [rows[index] for index in sorted(rows)]


class FlakyGraph(FakeEmailGraph):
    def invoke(self, state):
        if "Company: Company 2\n" in state["company_description"] and self.broken:
            raise RuntimeError("provider error with internal details")
        return super().invoke(state)

    broken = True


def test_bulk_job_streams_results_and_retries_a_failed_row(monkeypatch) -> None:
    graph = FlakyGraph()
    monkeypatch.setattr(main, "email_graph", graph)
    monkeypatch.setattr(main, "summarize_resume", lambda text: ResumeSummary(skills=[text]))

    with TestClient(main.app) as client:
        response = _post_bulk(client, 3)
        assert response.status_code == 202
        assert response.json()["total"] == 3
        job_id = response.json()["job_id"]

        rows = _stream_rows(client, job_id)
        assert [row["status"] for row in rows] == ["done", "failed", "done"]
        assert "internal details" not in rows[1]["error"]
        assert rows[0]["email"]["claims"][0]["evidence"] == ["Python developer"]

        graph.broken = False
        assert client.post(f"/bulk-jobs/{job_id}/retry?index=1").json() == {"queued": 1}
        assert [row["status"] for row in _stream_rows(client, job_id)] == ["done"] * 3

    assert graph.states[0]["resume_summary"] == ResumeSummary(skills=["Python developer"])


@pytest.mark.parametrize(
    ("method", "path"), [("GET", "events"), ("POST", "retry"), ("POST", "stop")]
)
def test_unknown_bulk_job_returns_not_found(method, path) -> None:
    with TestClient(main.app) as client:
        assert client.request(method, f"/bulk-jobs/unknown/{path}").status_code == 404


def test_check_email_links_an_edited_draft_to_the_resume(monkeypatch) -> None:
    critique = Critique(
        sentences=[
            SentenceCheck(
                sentence=1, candidate_claim=True, resume_lines=[1], problem="", supported=True
            )
        ],
        feedback="",
        score=3,
    )
    monkeypatch.setattr(main, "get_llm", lambda: None)
    monkeypatch.setattr(
        main, "build_critic_chain", lambda llm: RunnableLambda(lambda _: critique)
    )

    with TestClient(main.app) as client:
        response = client.post(
            "/check-email",
            files={"resume_file": ("resume.txt", b"Python developer", "text/plain")},
            data={"body": "I am a Python developer."},
        )

    assert response.status_code == 200
    assert response.json()["claims"][0]["evidence"] == ["Python developer"]


def test_generation_failure_hides_provider_details(monkeypatch) -> None:
    monkeypatch.setattr(main, "email_graph", FlakyGraph())

    with TestClient(main.app) as client:
        response = client.post(
            "/generate-email",
            json={"resume_text": "Python", "company_description": "Company: Company 2\n"},
        )

    assert response.status_code == 502
    assert "internal details" not in response.text


def test_missing_api_key_is_reported_clearly(monkeypatch) -> None:
    monkeypatch.setattr(main, "email_graph", None)
    for name in ("NVIDIA_API_KEY", "NVIDIA_API", "OPENROUTER_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    with TestClient(main.app) as client:
        response = _post_bulk(client, 1)

    assert response.status_code == 503
    assert "NVIDIA_API_KEY" in response.json()["detail"]


@pytest.mark.parametrize(
    ("action", "expected"),
    [("improve", "Improve the wording"), ("concise", "shorter"), ("tone", "company: Startup.")],
)
def test_revise_route_sends_the_requested_instruction(monkeypatch, action, expected) -> None:
    prompts = []

    class FakeLLM:
        def with_structured_output(self, schema):
            def respond(prompt):
                prompts.append(prompt.to_string())
                return schema(subject="New subject", body="New body")

            return RunnableLambda(respond)

    monkeypatch.setattr("helper.revise.get_llm", FakeLLM)

    with TestClient(main.app) as client:
        response = client.post(
            "/revise-email",
            json={"action": action, "subject": "Old", "body": "Old {body}", "tone": "Startup"},
        )

    assert response.json() == {"subject": "New subject", "body": "New body"}
    assert expected in prompts[0]
    assert "Old {body}" in prompts[0]


def test_revise_route_reports_model_failure(monkeypatch) -> None:
    def broken_llm():
        raise RuntimeError("internal details")

    monkeypatch.setattr("helper.revise.get_llm", broken_llm)

    with TestClient(main.app) as client:
        response = client.post("/revise-email", json={"action": "improve", "body": "Text"})

    assert response.status_code == 502
    assert "internal details" not in response.text
