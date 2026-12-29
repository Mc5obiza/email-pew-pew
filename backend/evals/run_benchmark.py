"""Measure how often generated emails claim things the resume does not say.

Each case is generated once. The benchmark compares the first draft with the final email
of the same run, so the difference comes from the critic loop alone.

    python -m evals.run_benchmark calibrate   # accuracy of the checkers on labelled data
    python -m evals.run_benchmark generate    # resumable
    python -m evals.run_benchmark judge       # resumable, second opinion by an AI
    python -m evals.run_benchmark report      # scored with labels_benchmark.json
"""

import argparse
import json
import math
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List

from dotenv import load_dotenv
from langchain_core.callbacks import UsageMetadataCallbackHandler

from evals.judge import JUDGE_MODEL, build_judge, judge_text
from helper.critic import build_critic_chain, check_claims, split_sentences
from helper.graph import MAX_REWRITES, build_email_graph
from helper.llm import get_llm
from helper.utils import word_count


HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
DATA = json.loads((HERE / "cases.json").read_text("utf-8"))
RESUMES: Dict[str, str] = DATA["resumes"]


def _load(name: str) -> Dict[str, dict]:
    path = RESULTS / name
    if not path.exists():
        return {}
    records = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    return {record["id"]: record for record in records}


def _run_missing(name: str, items: List[dict], work: Callable, workers: int) -> int:
    """Append one JSON line per finished item, so an interrupted run can continue."""
    RESULTS.mkdir(exist_ok=True)
    done = _load(name)
    todo = [item for item in items if item["id"] not in done]
    failures = 0

    def attempt(item: dict) -> Any:
        try:
            return item["id"], work(item), None
        except Exception as error:  # one bad case must not lose the others
            return item["id"], None, f"{type(error).__name__}: {str(error)[:200]}"

    with ThreadPoolExecutor(workers) as pool, (RESULTS / name).open(
        "a", encoding="utf-8", newline="\n"
    ) as file:
        for item_id, record, error in pool.map(attempt, todo):
            if error:
                failures += 1
                print(f"FAILED {item_id}: {error}", flush=True)
                continue
            file.write(json.dumps({"id": item_id, **record}, ensure_ascii=False) + "\n")
            file.flush()
            print(f"done {item_id}", flush=True)
    print(f"{name}: {len(done) + len(todo) - failures}/{len(items)} complete")
    return 1 if failures else 0


def generate(workers: int) -> int:
    graph = build_email_graph()

    def work(case: dict) -> dict:
        usage = UsageMetadataCallbackHandler()
        started = time.perf_counter()
        first_draft_seconds = 0.0
        calls = 0
        state = {
            "resume_text": RESUMES[case["resume"]],
            "company_description": case["company"],
            "sender_name": RESUMES[case["resume"]].splitlines()[0],
            "sender_email": "candidate@example.com",
        }
        result: Dict[str, Any] = {"drafts": [], "reviews": []}
        for update in graph.stream(
            state, config={"callbacks": [usage]}, stream_mode="updates"
        ):
            for node, values in update.items():
                calls += node != "finalize_email"
                result["drafts"] += values.get("drafts", [])
                result["reviews"] += values.get("reviews", [])
                result["final"] = values.get("email_final")
                if node == "draft_email":
                    first_draft_seconds = time.perf_counter() - started
        return {
            "first_body": result["drafts"][0].body,
            "final_body": result["final"].body,
            "first_issues": result["reviews"][0].issues,
            "rewrites": result["final"].rewrites,
            "first_draft_seconds": round(first_draft_seconds, 1),
            "total_seconds": round(time.perf_counter() - started, 1),
            "model_calls": calls,
            "tokens": sum(item["total_tokens"] for item in usage.usage_metadata.values()),
        }

    return _run_missing("emails.jsonl", DATA["cases"], work, workers)


def judge(workers: int) -> int:
    chain = build_judge()
    emails = _load("emails.jsonl")
    items = [case for case in DATA["cases"] if case["id"] in emails]

    def work(case: dict) -> dict:
        email = emails[case["id"]]
        resume = RESUMES[case["resume"]]
        first = judge_text(chain, resume, case["company"], email["first_body"])
        # Identical text gets the identical verdict instead of a second, noisy opinion.
        unchanged = email["final_body"] == email["first_body"]
        final = (
            first
            if unchanged
            else judge_text(chain, resume, case["company"], email["final_body"])
        )
        return {"first": first, "final": final}

    return _run_missing("verdicts.jsonl", items, work, workers)


def _label_groups() -> Dict[tuple, List[dict]]:
    """Load both label sets, split into groups that share a resume and a job posting."""
    cases = {case["id"]: case for case in DATA["cases"]}
    groups: Dict[tuple, List[dict]] = {}
    for item in json.loads((HERE / "labels.json").read_text("utf-8")):
        groups.setdefault(("written", item["resume"], ""), []).append(item)
    for item in json.loads((HERE / "labels_real.json").read_text("utf-8")):
        case = cases[item["case"]]
        groups.setdefault(("real", case["resume"], case["company"]), []).append(item)
    return groups


def calibrate(workers: int) -> int:
    """Check the product's checker and the judge against labelled sentences."""
    groups = _label_groups()
    critic = build_critic_chain(get_llm())
    judge_chain = build_judge()

    # Both return True for every sentence they flag as invented.
    def run_critic(resume: str, posting: str, text: str) -> List[bool]:
        review = check_claims(critic, resume, text, posting)
        return [claim.status == "unsupported" for claim in review.claims]

    def run_judge(resume: str, posting: str, text: str) -> List[bool]:
        verdicts = judge_text(judge_chain, resume, posting, text)
        return [verdict["verdict"] == "invented" for verdict in verdicts]

    def run_group(check: Callable, key: tuple) -> List[tuple]:
        kind, resume, posting = key
        items = groups[key]
        text = "\n".join(item["sentence"] for item in items)
        flags = check(RESUMES[resume], posting, text)
        return [
            (kind, item["sentence"], item["label"] == "invented", flagged)
            for item, flagged in zip(items, flags, strict=True)
        ]

    summary: Dict[str, dict] = {}
    with ThreadPoolExecutor(workers) as pool:
        jobs = {
            name: [pool.submit(run_group, check, key) for key in groups]
            for name, check in (("product_checker", run_critic), ("benchmark_judge", run_judge))
        }
        for name, futures in jobs.items():
            results = [row for future in futures for row in future.result()]
            for kind in ("written", "real"):
                rows = [row for row in results if row[0] == kind]
                summary.setdefault(name, {})[kind] = {
                    "invented_total": sum(invented for _, _, invented, _ in rows),
                    "honest_total": sum(not invented for _, _, invented, _ in rows),
                    "missed": [s for _, s, invented, flagged in rows if invented and not flagged],
                    "false_alarms": [
                        s for _, s, invented, flagged in rows if flagged and not invented
                    ],
                }
    RESULTS.mkdir(exist_ok=True)
    text = json.dumps(summary, indent=2, ensure_ascii=False)
    (RESULTS / "calibration.json").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


def _claim_stats(emails: List[List[str]]) -> dict:
    """Summarize one list of sentence labels per email."""
    labels = Counter(label for email in emails for label in email)
    claims = labels["proven"] + labels["borderline"] + labels["invented"]
    return {
        "claims": claims,
        "invented": labels["invented"],
        "borderline": labels["borderline"],
        "invented_rate": round(labels["invented"] / claims, 3) if claims else 0.0,
        "emails_with_invented": sum("invented" in email for email in emails),
    }


def _sign_test(better: int, worse: int) -> float:
    """Two-sided chance of a split at least this uneven if the loop had no effect."""
    changed = better + worse
    tail = sum(math.comb(changed, k) for k in range(min(better, worse) + 1))
    return min(1.0, 2 * tail / 2**changed)


def _judge_agreement(verdicts: Dict[str, dict], labels: Dict[tuple, str]) -> dict:
    """Score the AI judge against labels_benchmark.json, leaving out borderline ones."""
    flagged: Dict[tuple, bool] = {}
    for case_id, record in verdicts.items():
        for verdict in record["first"] + record["final"]:
            key = (case_id, verdict["statement"])
            flagged[key] = flagged.get(key, False) or verdict["verdict"] == "invented"
    invented = [flag for key, flag in flagged.items() if labels[key] == "invented"]
    honest = [
        flag for key, flag in flagged.items() if labels[key] in ("proven", "not_a_claim")
    ]
    return {
        "model": JUDGE_MODEL,
        "invented_caught": sum(invented),
        "invented_total": len(invented),
        "false_alarms": sum(honest),
        "honest_total": len(honest),
    }


def report(_workers: int) -> int:
    emails = _load("emails.jsonl")
    ids = [case["id"] for case in DATA["cases"] if case["id"] in emails]
    fits = {case["id"]: case["fit"] for case in DATA["cases"]}
    labels = {
        (item["case"], item["sentence"]): item["label"]
        for item in json.loads((HERE / "labels_benchmark.json").read_text("utf-8"))
    }
    sentences = {
        version: {i: split_sentences(emails[i][f"{version}_body"]) for i in ids}
        for version in ("first", "final")
    }
    unlabelled = {
        (i, s) for by_case in sentences.values() for i in ids for s in by_case[i]
    } - set(labels)
    if unlabelled:
        print(f"{len(unlabelled)} sentences have no label in labels_benchmark.json yet:")
        for case_id, sentence in sorted(unlabelled):
            print(f"  {case_id}: {sentence}")
        return 1

    graded = {
        version: {i: [labels[i, s] for s in by_case[i]] for i in ids}
        for version, by_case in sentences.items()
    }
    summary: Dict[str, Any] = {
        "cases": len(ids),
        "generator_model": get_llm().model_name,
        "max_rewrites": MAX_REWRITES,
    }
    for version, by_case in graded.items():
        summary[version] = {
            **_claim_stats([by_case[i] for i in ids]),
            "by_fit": {
                fit: _claim_stats([by_case[i] for i in ids if fits[i] == fit])
                for fit in ("strong", "partial", "weak")
            },
            "median_words": statistics.median(
                word_count(emails[i][f"{version}_body"]) for i in ids
            ),
        }
    change = [
        graded["final"][i].count("invented") - graded["first"][i].count("invented")
        for i in ids
    ]
    better, worse = sum(c < 0 for c in change), sum(c > 0 for c in change)
    summary["emails_better"], summary["emails_worse"] = better, worse
    summary["sign_test_p"] = round(_sign_test(better, worse), 4)
    summary["emails_rewritten"] = sum(emails[i]["rewrites"] > 0 for i in ids)
    for key in ("first_draft_seconds", "total_seconds", "model_calls", "tokens"):
        summary[f"median_{key}"] = statistics.median(emails[i][key] for i in ids)
    verdicts = _load("verdicts.jsonl")
    if verdicts:
        summary["ai_judge_vs_labels"] = _judge_agreement(verdicts, labels)
    text = json.dumps(summary, indent=2)
    (RESULTS / "summary.json").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


def main() -> int:
    stages = {"calibrate": calibrate, "generate": generate, "judge": judge, "report": report}
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("stage", choices=stages)
    parser.add_argument("--workers", type=int, default=4)
    arguments = parser.parse_args()
    load_dotenv(HERE.parent / ".env")
    return stages[arguments.stage](arguments.workers)


if __name__ == "__main__":
    raise SystemExit(main())
