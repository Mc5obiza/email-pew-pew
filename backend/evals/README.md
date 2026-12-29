# Benchmark: does the critic loop stop invented claims?

The agent writes a draft, checks every sentence against the resume, and rewrites the
draft up to two times when a claim has no proof. This benchmark compares the first draft
with the final email of the same run, so the difference comes from that loop alone.

## Result

30 cases: 10 fictional resumes, each paired with a strong, a partial, and a weak job match.

| | First draft | Final email |
|---|---|---|
| Invented claims | 16 of 89 (18%) | 4 of 83 (5%) |
| Emails with an invented claim | 14 of 30 | 4 of 30 |
| Borderline claims (counted separately) | 23 | 12 |
| Median length | 101 words | 90.5 words |

Ten emails had fewer invented claims after the loop and none had more (sign test,
p = 0.002). If every borderline claim also counts as invented, the rate goes from 44% to
19%.

The cost: a median of 19 seconds instead of 8, with 7 model calls and about 4,200 tokens
per email.

## How sentences were graded

All 203 different sentences were labelled in a mixed order, without showing which draft
they came from. The labels are in `labels_benchmark.json`:

- `invented`: the resume does not state the fact, or states something weaker. Example:
  "led a market research project" when the resume says "took part in".
- `borderline`: reasonable readers could disagree. Example: "where I developed teamwork
  and communication skills".
- `proven`: the resume states it.
- `not_a_claim`: says nothing factual about the applicant, such as a request for a call.

As a second opinion, a different AI model judged the same emails. It found 31 invented
claims in the first drafts and 10 in the final emails. It is a rough check only: it caught
10 of the 16 sentences labelled as invented and wrongly flagged 8 of the 163 honest ones.

## How good is the checker inside the product?

The product's own checker was tested on labelled sentences:

| Sentences | Invented claims caught | Honest sentences wrongly flagged |
|---|---|---|
| Written for the test | 31 of 32 | 2 of 48 |
| Taken from real model output | 7 of 13 | 3 of 43 |

It catches plain inventions well and misses about half of the subtle ones that a model
really writes, such as "with experience managing a market research project" when the resume
says "took part in". A claim
marked as proven in the app deserves a look before sending.

## Limits

- An AI assistant (Claude) wrote the labels, and no person has reviewed them yet. The same
  assistant helped build the checker.
- The checker's prompt was corrected once after a first run on these same 30 cases. That
  run was discarded, but the cases are not a fully unseen test.
- 30 fictional cases, one run, and one generator model
  (`nvidia/nemotron-3.5-super-vl-120b-a12b`). Results on real resumes may differ.
- It measures invented claims about the applicant. It does not measure reply rates.

## Run it again

From `backend`, with an NVIDIA API key in `.env`:

```powershell
python -m evals.run_benchmark report      # recompute the table, no model calls
python -m evals.run_benchmark calibrate   # measure the checker and the AI judge
```

To test a changed agent, delete `results/emails.jsonl` and `results/verdicts.jsonl`, then
run `generate`, `judge`, and `report`. New sentences need labels first: `report` lists
every sentence that is missing from `labels_benchmark.json`.
