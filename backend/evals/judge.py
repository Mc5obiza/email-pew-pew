"""An independent fact-checker for the benchmark.

It uses a different model and a different prompt from the checker inside the product, so
the pipeline is not graded by itself.
"""

import os
from typing import Any, List, Literal

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, SecretStr

from helper.critic import split_sentences
from helper.llm import NVIDIA_BASE_URL


JUDGE_MODEL = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
MAX_ATTEMPTS = 3  # it sometimes skips a statement

JUDGE_PROMPT = """
Compare statements from a job application with the applicant's resume. The job posting is
given so that you can recognize what refers to the company.
In every statement, "I" and "my" mean the applicant; "you" and "your" mean the company.

Work through each numbered statement in three steps:
1. facts: using words from the statement, never from the resume, write down only what it asserts about the applicant's own experience, skills,
   education, activities, or results. Leave out everything else: the company, the role, the
   act of applying, interest, motivation, wishes, willingness to learn, requests for a
   call, opinions about fit, and admissions that some experience is missing.
   Write "none" if nothing is left.
2. missing: write down the part of those facts that the resume does not state, states more
   weakly, or does not connect in that way. Write "none" if the resume covers them.
   Different wording for the same fact is covered.
3. verdict:
   - "not_a_claim" if facts is "none"
   - "proven" if missing is "none"
   - "invented" otherwise

Being plausible does not make a fact covered. Return one entry per statement, in order.
""".strip()


class Verdict(BaseModel):
    statement: int
    facts: str
    missing: str
    verdict: Literal["not_a_claim", "proven", "invented"]


class Verdicts(BaseModel):
    verdicts: List[Verdict]


def build_judge() -> Any:
    llm = ChatOpenAI(
        model=JUDGE_MODEL,
        api_key=SecretStr(os.getenv("NVIDIA_API_KEY") or os.environ["NVIDIA_API"]),
        base_url=NVIDIA_BASE_URL,
        temperature=0,
        max_tokens=8000,  # type: ignore[call-arg]
        timeout=120,
        max_retries=8,
        rate_limiter=InMemoryRateLimiter(requests_per_second=0.75, max_bucket_size=5),
        extra_body={"chat_template_kwargs": {"enable_thinking": True}},
    )
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", JUDGE_PROMPT),
            (
                "human",
                "Resume:\n{resume}\n\nJob posting:\n{posting}\n\nStatements:\n{statements}",
            ),
        ]
    )
    return prompt | llm.with_structured_output(Verdicts)


def judge_text(judge: Any, resume: str, posting: str, text: str) -> List[dict]:
    statements = split_sentences(text)
    inputs = {
        "resume": resume,
        "posting": posting or "Not provided",
        "statements": "\n".join(f"{n}. {s}" for n, s in enumerate(statements, start=1)),
    }
    for _ in range(MAX_ATTEMPTS):
        result = judge.invoke(inputs)
        verdicts = {verdict.statement: verdict for verdict in result.verdicts}
        if set(verdicts) == set(range(1, len(statements) + 1)):
            break
    else:
        raise ValueError("The judge did not return exactly one verdict per statement.")
    return [
        {"statement": s, "verdict": verdicts[n].verdict, "missing": verdicts[n].missing}
        for n, s in enumerate(statements, start=1)
    ]
