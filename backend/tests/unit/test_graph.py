import pytest
from langchain_core.runnables import RunnableLambda

from helper.graph import MAX_REWRITES, build_email_graph
from helper.models import (
    CompanySummary,
    Critique,
    EmailOutput,
    MatchSummary,
    ResumeSummary,
    SentenceCheck,
)


pytestmark = pytest.mark.unit

RESUME = "Python developer with an email automation project."
FILLER = " and I care about useful software" * 15


def _email(claim: str, signature: str = "Best regards") -> EmailOutput:
    return EmailOutput(
        subject="Internship application",
        greeting="Hello,",
        body=f"{claim}{FILLER}.",
        signature=signature,
    )


class FakeLLM:
    """Returns the given drafts in order. Drafts containing "invented" fail the check."""

    def __init__(self, *drafts: EmailOutput) -> None:
        self.drafts = list(drafts)
        self.calls = []
        self.prompts = []

    def with_structured_output(self, schema):
        def respond(prompt):
            text = prompt.to_string()
            self.calls.append(schema)
            self.prompts.append((schema, text))
            if schema is ResumeSummary:
                return ResumeSummary(skills=["Python"])
            if schema is CompanySummary:
                return CompanySummary(focus="AI")
            if schema is MatchSummary:
                return MatchSummary(rationale="Python fits.")
            if schema is Critique:
                invented = "invented" in text.split("Email sentences:")[1]
                check = SentenceCheck(
                    sentence=1,
                    candidate_claim=True,
                    resume_lines=[1],
                    problem="not in resume" if invented else "",
                    supported=not invented,
                )
                return Critique(sentences=[check], feedback="", score=4)
            return self.drafts.pop(0)

        return RunnableLambda(respond)


@pytest.fixture
def run(monkeypatch):
    def _run(llm: FakeLLM, **state):
        monkeypatch.setattr("helper.graph.get_llm", lambda: llm)
        return build_email_graph().invoke(
            {
                "resume_text": RESUME,
                "company_description": "An AI company using Python.",
                "sender_name": "Applicant",
                "sender_email": "applicant@example.com",
                **state,
            }
        )

    return _run


def test_good_draft_is_not_rewritten(run) -> None:
    llm = FakeLLM(_email("I write Python"))

    email = run(llm)["email_final"]

    assert email.rewrites == 0
    assert email.claims[0].evidence == [RESUME]
    assert llm.calls.count(EmailOutput) == 1


def test_unproven_claim_is_rewritten_with_the_problem_named(run) -> None:
    llm = FakeLLM(_email("My invented award"), _email("I write Python"))

    email = run(llm)["email_final"]

    assert email.rewrites == 1
    assert email.body.startswith("I write Python")
    rewrite_prompt = [text for schema, text in llm.prompts if schema is EmailOutput][1]
    assert "Unproven claim" in rewrite_prompt
    assert "not in resume" in rewrite_prompt
    assert RESUME in rewrite_prompt


def test_rewrites_stop_at_the_limit_and_keep_the_problem_visible(run) -> None:
    llm = FakeLLM(*[_email(f"My invented award {letter}") for letter in "abcdef"])

    email = run(llm)["email_final"]

    assert llm.calls.count(EmailOutput) == 1 + MAX_REWRITES
    assert email.rewrites == MAX_REWRITES
    assert email.claims[0].status == "unsupported"


def test_best_draft_wins_when_a_rewrite_is_worse(run) -> None:
    too_long = _email("I write Python" + FILLER * 3)
    llm = FakeLLM(too_long, _email("My invented award"), _email("My invented prize"))

    email = run(llm)["email_final"]

    assert email.body == too_long.body
    assert email.claims[0].status == "supported"


def test_existing_resume_summary_is_reused(run) -> None:
    llm = FakeLLM(_email("I write Python"))
    summary = ResumeSummary(skills=["Go"])

    result = run(llm, resume_summary=summary)

    assert ResumeSummary not in llm.calls
    assert result["resume_summary"] == summary


@pytest.mark.parametrize(
    "ending",
    ["\n\nAlex Morgan\n", "\n\nBest regards,\nAlex Morgan", "\n\nBest regards,"],
)
def test_repeated_sign_off_is_removed_from_the_body(run, ending) -> None:
    draft = _email("I write Python", signature="Alex Morgan")
    clean_body = draft.body
    draft.body += ending

    assert run(FakeLLM(draft))["email_final"].body == clean_body
