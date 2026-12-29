import re
from typing import Any, Dict, cast

from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import END, START, StateGraph

from .critic import build_critic_chain, review_email, review_rank
from .llm import get_llm
from .models import (
    CompanySummary,
    EmailOutput,
    GeneratedEmail,
    GraphState,
    MatchSummary,
    ResumeSummary,
)
from .prompts import REWRITE_PROMPT, SYSTEM_PROMPT


MAX_REWRITES = 2
_SIGN_OFF = re.compile(
    r"\n\s*(?:(?:best|kind|warm) regards|regards|sincerely|best)\s*,?\s*$", re.IGNORECASE
)


def summarize_resume(resume_text: str) -> ResumeSummary:
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "You are an expert resume analyst. Extract only relevant skills, projects, "
                "experiences, and highlights for an internship application.",
            ),
            ("human", "Resume text:\n{resume_text}"),
        ]
    )
    chain = prompt | get_llm().with_structured_output(ResumeSummary)
    return cast(ResumeSummary, chain.invoke({"resume_text": resume_text}))


def _without_repeated_signature(email: EmailOutput) -> EmailOutput:
    """Some models repeat the sign-off or signature at the end of the body."""
    body = email.body.strip()
    signature = email.signature.strip()
    if signature and body.endswith(signature):
        body = body.removesuffix(signature).rstrip()
    body = _SIGN_OFF.sub("", body).rstrip()
    return email.model_copy(update={"body": body})


def build_email_graph() -> Any:
    llm = get_llm()

    company_prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "You analyze company or internship descriptions. Identify focus, tech, "
                "requirements, and tone (startup, corporate, ai, data, formal).",
            ),
            ("human", "Company description:\n{company_description}"),
        ]
    )
    company_chain = company_prompt | llm.with_structured_output(CompanySummary)

    match_prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "Match resume strengths to company needs. Provide concise rationale.",
            ),
            (
                "human",
                "Resume summary: {resume_summary}\n\nCompany summary: {company_summary}",
            ),
        ]
    )
    match_chain = match_prompt | llm.with_structured_output(MatchSummary)

    draft_prompt = ChatPromptTemplate.from_messages(
        [
            ("system", SYSTEM_PROMPT),
            (
                "human",
                "Resume:\n{resume_text}\n\n"
                "Resume summary: {resume_summary}\n"
                "Company summary: {company_summary}\n"
                "Match summary: {match_summary}\n"
                "Sender name: {sender_name}\n"
                "Sender email: {sender_email}\n"
                "Write the email.",
            ),
        ]
    )
    draft_chain = draft_prompt | llm.with_structured_output(EmailOutput)

    rewrite_prompt = ChatPromptTemplate.from_messages(
        [
            ("system", REWRITE_PROMPT),
            (
                "human",
                "Resume:\n{resume_text}\n\n"
                "Company summary: {company_summary}\n\n"
                "Subject: {subject}\nGreeting: {greeting}\nBody:\n{body}\n\n"
                "Signature: {signature}\n\n"
                "Problems to solve:\n{issues}",
            ),
        ]
    )
    rewrite_chain = rewrite_prompt | llm.with_structured_output(EmailOutput)
    critic_chain = build_critic_chain(llm)

    def parse_resume(state: GraphState) -> Dict[str, Any]:
        # Bulk generation passes the summary in so one resume is analyzed only once.
        summary = state.get("resume_summary") or summarize_resume(state["resume_text"])
        return {"resume_summary": summary}

    def analyze_company(state: GraphState) -> Dict[str, Any]:
        result = company_chain.invoke(
            {"company_description": state["company_description"]}
        )
        return {"company_summary": result}

    def match_relevance(state: GraphState) -> Dict[str, Any]:
        result = match_chain.invoke(
            {
                "resume_summary": state["resume_summary"],
                "company_summary": state["company_summary"],
            }
        )
        return {"match_summary": result}

    def draft_email(state: GraphState) -> Dict[str, Any]:
        email = draft_chain.invoke(
            {
                "resume_text": state["resume_text"],
                "resume_summary": state["resume_summary"],
                "company_summary": state["company_summary"],
                "match_summary": state["match_summary"],
                "sender_name": state.get("sender_name") or "",
                "sender_email": state.get("sender_email") or "",
            }
        )
        return {"drafts": [_without_repeated_signature(cast(EmailOutput, email))]}

    def critique_email(state: GraphState) -> Dict[str, Any]:
        review = review_email(
            critic_chain,
            state["resume_text"],
            state["company_description"],
            state["drafts"][-1],
        )
        return {"reviews": [review]}

    def needs_rewrite(state: GraphState) -> str:
        if state["reviews"][-1].issues and len(state["drafts"]) <= MAX_REWRITES:
            return "rewrite_email"
        return "finalize_email"

    def rewrite_email(state: GraphState) -> Dict[str, Any]:
        draft = state["drafts"][-1]
        email = rewrite_chain.invoke(
            {
                "resume_text": state["resume_text"],
                "company_summary": state["company_summary"],
                "issues": "\n".join(f"- {issue}" for issue in state["reviews"][-1].issues),
                **draft.model_dump(),
            }
        )
        return {"drafts": [_without_repeated_signature(cast(EmailOutput, email))]}

    def finalize_email(state: GraphState) -> Dict[str, Any]:
        # A rewrite can be worse than the draft it replaces, so keep the best one.
        email, review = min(
            zip(state["drafts"], state["reviews"], strict=True),
            key=lambda pair: review_rank(pair[1]),
        )
        return {
            "email_final": GeneratedEmail(
                **email.model_dump(),
                claims=review.claims,
                score=review.score,
                rewrites=len(state["drafts"]) - 1,
            )
        }

    graph = StateGraph(GraphState)
    graph.add_node("parse_resume", parse_resume)
    graph.add_node("analyze_company", analyze_company)
    graph.add_node("match_relevance", match_relevance)
    graph.add_node("draft_email", draft_email)
    graph.add_node("critique_email", critique_email)
    graph.add_node("rewrite_email", rewrite_email)
    graph.add_node("finalize_email", finalize_email)

    graph.add_edge(START, "parse_resume")
    graph.add_edge(START, "analyze_company")
    graph.add_edge(["parse_resume", "analyze_company"], "match_relevance")
    graph.add_edge("match_relevance", "draft_email")
    graph.add_edge("draft_email", "critique_email")
    graph.add_conditional_edges(
        "critique_email", needs_rewrite, ["rewrite_email", "finalize_email"]
    )
    graph.add_edge("rewrite_email", "critique_email")
    graph.add_edge("finalize_email", END)

    return graph.compile()
