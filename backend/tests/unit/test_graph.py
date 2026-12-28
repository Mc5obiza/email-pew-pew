import pytest
from langchain_core.runnables import RunnableLambda

from helper.graph import build_email_graph
from helper.models import (
    CompanySummary,
    EmailOutput,
    MatchSummary,
    ResumeSummary,
)


pytestmark = pytest.mark.unit


class FakeLLM(RunnableLambda):
    def __init__(self) -> None:
        super().__init__(lambda value: value)
        self.structured_calls = []
        self.email = EmailOutput(
            subject="Internship application",
            greeting="Hello,",
            body="Relevant experience " * 75,
            signature="Best regards",
        )

    def with_structured_output(self, schema):
        def respond(_prompt):
            self.structured_calls.append(schema)
            if schema is ResumeSummary:
                return ResumeSummary(skills=["Python"], projects=["Email platform"])
            if schema is CompanySummary:
                return CompanySummary(focus="AI", technologies=["Python"])
            if schema is MatchSummary:
                return MatchSummary(
                    relevant_skills=["Python"],
                    relevant_projects=["Email platform"],
                    rationale="The project uses the company's core technology.",
                )
            return self.email

        return RunnableLambda(respond)


def _state(**overrides):
    return {
        "resume_text": "Python developer with an email automation project.",
        "company_description": "An AI company using Python.",
        "sender_name": "Applicant",
        "sender_email": "applicant@example.com",
        "resume_summary": None,
        "company_summary": None,
        "match_summary": None,
        "email_draft": None,
        "email_final": None,
        **overrides,
    }


def test_email_graph_runs_with_stubbed_structured_llm(monkeypatch) -> None:
    fake_llm = FakeLLM()
    monkeypatch.setattr("helper.graph.get_llm", lambda: fake_llm)
    graph = build_email_graph()

    result = graph.invoke(_state())

    assert result["email_final"] == fake_llm.email
    assert fake_llm.structured_calls == [
        ResumeSummary,
        CompanySummary,
        MatchSummary,
        EmailOutput,
        EmailOutput,
    ]


@pytest.mark.parametrize(
    ("word_total", "expected_email_calls"),
    [(79, 3), (80, 2), (180, 2), (181, 3)],
)
def test_email_is_fixed_only_when_length_is_out_of_range(
    monkeypatch, word_total, expected_email_calls
) -> None:
    fake_llm = FakeLLM()
    fake_llm.email.body = "word " * word_total
    monkeypatch.setattr("helper.graph.get_llm", lambda: fake_llm)

    build_email_graph().invoke(_state())

    assert fake_llm.structured_calls.count(EmailOutput) == expected_email_calls


def test_existing_resume_summary_is_reused(monkeypatch) -> None:
    fake_llm = FakeLLM()
    monkeypatch.setattr("helper.graph.get_llm", lambda: fake_llm)
    summary = ResumeSummary(skills=["Go"])

    result = build_email_graph().invoke(_state(resume_summary=summary))

    assert ResumeSummary not in fake_llm.structured_calls
    assert result["resume_summary"] == summary


def test_draft_prompt_contains_the_resume(monkeypatch) -> None:
    fake_llm = FakeLLM()
    prompts = []
    respond_with = fake_llm.with_structured_output

    def capture(schema):
        chain = respond_with(schema)
        return RunnableLambda(
            lambda prompt: (prompts.append((schema, prompt.to_string())), chain.invoke(prompt))[1]
        )

    monkeypatch.setattr(fake_llm, "with_structured_output", capture, raising=False)
    monkeypatch.setattr("helper.graph.get_llm", lambda: fake_llm)

    build_email_graph().invoke(_state())

    draft_prompt = next(text for schema, text in prompts if schema is EmailOutput)
    assert "Python developer with an email automation project." in draft_prompt


def test_signature_repeated_in_the_body_is_removed(monkeypatch) -> None:
    fake_llm = FakeLLM()
    body = ("word " * 150).strip()
    fake_llm.email.body = f"{body}\n\nBest regards\n"
    monkeypatch.setattr("helper.graph.get_llm", lambda: fake_llm)

    result = build_email_graph().invoke(_state())

    assert result["email_final"].body == body
