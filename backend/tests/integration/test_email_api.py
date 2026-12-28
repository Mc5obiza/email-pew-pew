from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableLambda
from openpyxl import Workbook

import main
from helper.models import EmailOutput, ResumeSummary


pytestmark = pytest.mark.integration


class FakeEmailGraph:
    def __init__(self) -> None:
        self.states = []
        self.email = EmailOutput(
            subject="Internship application",
            greeting="Hello,",
            body="I am interested in the internship.",
            signature="Best regards",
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
        "/generate-bulk-emails/from-files",
        files={
            "resume_file": ("resume.txt", b"Python developer", "text/plain"),
            "spreadsheet_file": ("rows.xlsx", _workbook(row_count), "application/octet-stream"),
        },
    )


class FailingGraph(FakeEmailGraph):
    def __init__(self, failing_companies) -> None:
        super().__init__()
        self.failing_companies = failing_companies

    def invoke(self, state):
        result = super().invoke(state)
        company = state["company_description"].splitlines()[0].removeprefix("Company: ")
        if company in self.failing_companies:
            raise RuntimeError("provider error with internal details")
        return {**result, "resume_summary": ResumeSummary(skills=["Python"])}


def test_bulk_keeps_other_drafts_when_one_row_fails(monkeypatch) -> None:
    graph = FailingGraph({"Company 2"})
    monkeypatch.setattr(main, "email_graph", graph)

    with TestClient(main.app) as client:
        response = _post_bulk(client, 3)

    assert response.status_code == 200
    result = response.json()
    assert [draft["company"] for draft in result["drafts"]] == ["Company 1", "Company 3"]
    assert [row["company"] for row in result["failed"]] == ["Company 2"]
    assert "internal details" not in response.text


def test_bulk_analyzes_the_resume_once(monkeypatch) -> None:
    graph = FailingGraph({"Company 2"})
    monkeypatch.setattr(main, "email_graph", graph)

    with TestClient(main.app) as client:
        _post_bulk(client, 4)

    summaries = [state["resume_summary"] for state in graph.states]
    assert summaries == [None] + [ResumeSummary(skills=["Python"])] * 3


def test_bulk_stops_calling_the_model_after_repeated_failures(monkeypatch) -> None:
    graph = FailingGraph({f"Company {number}" for number in range(2, 7)})
    monkeypatch.setattr(main, "email_graph", graph)

    with TestClient(main.app) as client:
        response = _post_bulk(client, 6)

    assert len(graph.states) == 4
    assert len(response.json()["drafts"]) == 1
    assert len(response.json()["failed"]) == 5


def test_bulk_reports_an_error_when_every_row_fails(monkeypatch) -> None:
    monkeypatch.setattr(main, "email_graph", FailingGraph({"Company 1"}))

    with TestClient(main.app) as client:
        response = _post_bulk(client, 1)

    assert response.status_code == 502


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
