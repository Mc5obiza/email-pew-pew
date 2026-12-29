import pytest
from langchain_core.runnables import RunnableLambda

from helper.critic import check_claims, review_email, review_rank, split_sentences
from helper.models import Critique, EmailOutput, EmailReview, SentenceCheck


pytestmark = pytest.mark.unit

RESUME = "Lina Haddad\nBuilt a REST API in Python\nTutored 12 students"


def _check(sentence, *, claim=True, lines=(2,), problem="", supported=True):
    return SentenceCheck(
        sentence=sentence,
        candidate_claim=claim,
        resume_lines=list(lines),
        problem=problem,
        supported=supported,
    )


def _critic(*checks, score=4, feedback=""):
    return RunnableLambda(
        lambda _: Critique(sentences=list(checks), feedback=feedback, score=score)
    )


def test_splits_lines_and_sentences_without_breaking_names_or_numbers() -> None:
    text = "I use Node.js and v2.5 tools. Ready to talk?\n\nÉcole project. it works"

    assert split_sentences(text) == [
        "I use Node.js and v2.5 tools.",
        "Ready to talk?",
        "École project. it works",
    ]


def test_supported_claim_is_linked_to_its_resume_line() -> None:
    review = check_claims(_critic(_check(1)), RESUME, "I built a REST API in Python.")

    assert review.claims[0].status == "supported"
    assert review.claims[0].evidence == ["Built a REST API in Python"]
    assert review.issues == []


@pytest.mark.parametrize(
    ("check", "sentence", "problem"),
    [
        (_check(1, lines=()), "I built an API.", "No resume line proves this."),
        (_check(1, lines=(9, 0)), "I built an API.", "No resume line proves this."),
        (_check(1), "I built an API for 500 users.", "Not in the resume: 500"),
        (_check(1, supported=False, problem="led"), "I led an API project.", "led"),
    ],
)
def test_claim_is_rejected_without_real_proof(check, sentence, problem) -> None:
    review = check_claims(_critic(check), RESUME, sentence)

    assert review.claims[0].status == "unsupported"
    assert review.claims[0].problem == problem
    assert len(review.issues) == 1


def test_numbers_from_the_resume_and_company_are_allowed() -> None:
    review = check_claims(
        _critic(_check(1, lines=(3,))),
        RESUME,
        "I tutored 12 students and would join for 6 months.",
        company="A 6-month internship",
    )

    assert review.claims[0].status == "supported"


def test_sentence_the_model_skipped_is_not_reported_as_checked() -> None:
    review = check_claims(_critic(_check(1)), RESUME, "I built an API. I know Go.")

    assert [claim.status for claim in review.claims] == ["supported", "unchecked"]


def test_low_score_length_and_banned_phrases_become_issues() -> None:
    email = EmailOutput(
        subject="S", greeting="Hi", body="Please find attached my work.", signature="L"
    )

    review = review_email(
        _critic(_check(1, claim=False), score=1, feedback="Name the product."),
        RESUME,
        "Acme",
        email,
    )

    assert review.issues[0] == "Name the product."
    assert "5 words" in review.issues[1]
    assert "Please find attached" in review.issues[2]


def test_unproven_claims_outweigh_a_better_score() -> None:
    honest = check_claims(_critic(_check(1), score=2), RESUME, "I built an API.")
    invented = check_claims(_critic(_check(1, lines=()), score=5), RESUME, "I built an API.")

    assert min([invented, honest], key=review_rank) is honest
    assert isinstance(honest, EmailReview)
