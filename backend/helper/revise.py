from typing import cast

from langchain_core.prompts import ChatPromptTemplate

from .llm import get_llm
from .models import RevisedEmail, ReviseEmailRequest
from .prompts import REVISE_PROMPT


INSTRUCTIONS = {
    "improve": "Improve the wording so it reads clearly and naturally, at a similar length.",
    "concise": "Make it noticeably shorter while keeping the strongest points and the request.",
    "tone": "Rewrite it in a tone suited to this type of company: {tone}.",
}


def revise_email(payload: ReviseEmailRequest) -> RevisedEmail:
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", REVISE_PROMPT),
            ("human", "Subject: {subject}\n\nEmail:\n{body}"),
        ]
    )
    chain = prompt | get_llm().with_structured_output(RevisedEmail)
    revised = chain.invoke(
        {
            "instruction": INSTRUCTIONS[payload.action].format(tone=payload.tone),
            "subject": payload.subject,
            "body": payload.body,
        }
    )
    return cast(RevisedEmail, revised)
