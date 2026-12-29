import operator
from typing import Annotated, List, Literal, Optional, TypedDict

from pydantic import BaseModel, Field


MAX_DESCRIPTION = 20_000
MAX_BODY = 20_000


class EmailOutput(BaseModel):
    subject: str
    greeting: str
    body: str
    signature: str


class ResumeSummary(BaseModel):
    skills: List[str] = Field(default_factory=list)
    projects: List[str] = Field(default_factory=list)
    experiences: List[str] = Field(default_factory=list)
    highlights: List[str] = Field(default_factory=list)


class CompanySummary(BaseModel):
    focus: str
    technologies: List[str] = Field(default_factory=list)
    requirements: List[str] = Field(default_factory=list)
    tone: str = Field(
        default="formal",
        description="startup, corporate, ai, data, or formal if unclear",
    )


class MatchSummary(BaseModel):
    relevant_skills: List[str] = Field(default_factory=list)
    relevant_projects: List[str] = Field(default_factory=list)
    rationale: str


class GenerateEmailRequest(BaseModel):
    resume_text: str = Field(max_length=30_000)
    company_description: str = Field(max_length=MAX_DESCRIPTION)
    sender_name: Optional[str] = Field(default=None, max_length=200)
    sender_email: Optional[str] = Field(default=None, max_length=320)


class ReviseEmailRequest(BaseModel):
    action: Literal["improve", "concise", "tone"]
    subject: str = Field(default="", max_length=998)
    body: str = Field(min_length=1, max_length=MAX_BODY)
    tone: str = Field(default="Formal", max_length=50)


class RevisedEmail(BaseModel):
    subject: str
    body: str


class SentenceCheck(BaseModel):
    # The evidence fields come before the verdict so the model looks for proof first.
    sentence: int = Field(description="Number of the email sentence")
    candidate_claim: bool = Field(
        description="True if the sentence states a fact about the candidate"
    )
    resume_lines: List[int] = Field(description="Resume line numbers that prove the claim")
    problem: str = Field(description="The part the resume does not prove, or an empty string")
    supported: bool = Field(description="True only if the resume proves the whole claim")


class Critique(BaseModel):
    sentences: List[SentenceCheck]
    feedback: str = Field(description="The most useful improvement, or an empty string")
    score: int = Field(description="1 (generic) to 5 (specific and convincing)")


class ClaimEvidence(BaseModel):
    sentence: str
    status: Literal["supported", "unsupported", "no_claim", "unchecked"]
    evidence: List[str] = Field(default_factory=list)
    problem: str = ""


class EmailReview(BaseModel):
    claims: List[ClaimEvidence]
    score: int
    issues: List[str] = Field(default_factory=list)


class GeneratedEmail(EmailOutput):
    claims: List[ClaimEvidence] = Field(default_factory=list)
    score: int = 0
    rewrites: int = 0


class GraphState(TypedDict, total=False):
    resume_text: str
    company_description: str
    sender_name: Optional[str]
    sender_email: Optional[str]
    resume_summary: Optional[ResumeSummary]
    company_summary: CompanySummary
    match_summary: MatchSummary
    # Every draft and its review are kept so the best one can be chosen at the end.
    drafts: Annotated[List[EmailOutput], operator.add]
    reviews: Annotated[List[EmailReview], operator.add]
    email_final: GeneratedEmail
