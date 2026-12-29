import re
from typing import Any, List

from langchain_core.prompts import ChatPromptTemplate

from .models import ClaimEvidence, Critique, EmailOutput, EmailReview
from .prompts import CRITIC_PROMPT, MAX_BODY_WORDS, MIN_BODY_WORDS
from .utils import word_count


MIN_SCORE = 2
BANNED_PHRASES = [
    "I am writing this email to",
    "Please find attached",
    "I would like to express my interest",
]
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[^\Wa-z_]|[\"\u201c])")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def split_sentences(text: str) -> List[str]:
    return [
        sentence.strip()
        for line in text.splitlines()
        for sentence in _SENTENCE_BREAK.split(line)
        if sentence.strip()
    ]


def _numbered(items: List[str]) -> str:
    return "\n".join(f"{number}. {item}" for number, item in enumerate(items, start=1))


def _numbers(text: str) -> set[str]:
    return set(_NUMBER.findall(text))


def build_critic_chain(llm: Any) -> Any:
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", CRITIC_PROMPT),
            (
                "human",
                "Company:\n{company}\n\nResume lines:\n{resume}\n\nEmail sentences:\n{email}",
            ),
        ]
    )
    return prompt | llm.with_structured_output(Critique)


def check_claims(
    critic_chain: Any, resume_text: str, text: str, company: str = ""
) -> EmailReview:
    """Link every sentence about the candidate to the resume lines that prove it.

    The model proposes a verdict, but it cannot approve a claim on its own: the lines it
    cites must exist, and every number in the claim must appear in the source text.
    """
    resume_lines = split_sentences(resume_text)
    sentences = split_sentences(text)
    critique = critic_chain.invoke(
        {
            "company": company or "Not provided",
            "resume": _numbered(resume_lines),
            "email": _numbered(sentences),
        }
    )
    checks = {check.sentence: check for check in critique.sentences}
    known_numbers = _numbers(resume_text) | _numbers(company)

    claims = []
    for number, sentence in enumerate(sentences, start=1):
        check = checks.get(number)
        if check is None:
            claims.append(ClaimEvidence(sentence=sentence, status="unchecked"))
            continue
        if not check.candidate_claim:
            claims.append(ClaimEvidence(sentence=sentence, status="no_claim"))
            continue

        evidence = [
            resume_lines[line - 1]
            for line in dict.fromkeys(check.resume_lines)
            if 1 <= line <= len(resume_lines)
        ]
        unknown_numbers = sorted(_numbers(sentence) - known_numbers)
        problem = ""
        if unknown_numbers:
            problem = f"Not in the resume: {', '.join(unknown_numbers)}"
        elif not check.supported:
            problem = check.problem or "The resume does not prove this."
        elif not evidence:
            problem = "No resume line proves this."
        claims.append(
            ClaimEvidence(
                sentence=sentence,
                status="unsupported" if problem else "supported",
                evidence=evidence,
                problem=problem,
            )
        )

    score = min(max(critique.score, 1), 5)
    issues = [
        f'Unproven claim: "{claim.sentence}" ({claim.problem})'
        for claim in claims
        if claim.status == "unsupported"
    ]
    if score < MIN_SCORE:
        issues.append(critique.feedback or "Too generic. Refer to something specific.")
    return EmailReview(claims=claims, score=score, issues=issues)


def review_email(
    critic_chain: Any, resume_text: str, company: str, email: EmailOutput
) -> EmailReview:
    review = check_claims(critic_chain, resume_text, email.body, company)
    words = word_count(email.body)
    if not MIN_BODY_WORDS <= words <= MAX_BODY_WORDS:
        review.issues.append(
            f"The body has {words} words; it must have {MIN_BODY_WORDS} to {MAX_BODY_WORDS}."
        )
    for phrase in BANNED_PHRASES:
        if phrase.lower() in email.body.lower():
            review.issues.append(f'Remove the phrase "{phrase}".')
    return review


def review_rank(review: EmailReview) -> tuple[int, int, int]:
    """Lower is better: unproven claims first, then other issues, then the score."""
    unproven = sum(claim.status in ("unsupported", "unchecked") for claim in review.claims)
    return unproven, len(review.issues), -review.score
