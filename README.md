# Internship Email Studio

[![CI](https://github.com/Mc5obiza/email-pew-pew/actions/workflows/ci.yml/badge.svg)](https://github.com/Mc5obiza/email-pew-pew/actions/workflows/ci.yml)

An AI agent that writes internship emails and **checks every claim against your resume**.
AI writers like to exaggerate: "took part in a project" becomes "led a project". This one
finds those sentences, rewrites them, and shows the resume line that proves each claim.

![Writing one email, checking its claims, then writing ten from a spreadsheet](docs/demo.gif)

*Recorded with the real model. Waiting time is cut.*

## Results

On a benchmark of 30 resume and job pairs, checking and rewriting reduced invented claims:

| | First draft | Final email |
|---|---|---|
| Invented claims | 16 of 89 (18%) | **4 of 83 (5%)** |
| Emails with an invented claim | 14 of 30 | **4 of 30** |

No email ended with more of them. The resumes are fictional, and an AI assistant labelled the sentences
without seeing which draft they came from. The [benchmark page](backend/evals/README.md)
covers the method, the borderline cases, and the checker's own error rate: it still misses
some subtle exaggerations, so read a draft before you send it.

## What it does

- **Proof for every claim.** Each sentence about you is shown with the resume lines behind
  it, or marked as not proven. If you edit the draft, the old check is marked as out of date.
- **A whole spreadsheet at once.** Emails are written three at a time and appear live. You
  can stop, retry failed rows, and select only the drafts whose claims are all proven.
- **Careful sending.** Emails go out from your own Gmail account, only after you confirm.
  The app blocks a second email to the same contact, even if the connection broke halfway.

<img src="docs/claim-check.png" width="480" alt="Four claims, each with the resume line that proves it">

## How it works

```mermaid
flowchart LR
    R[Resume] --> S[Summarize resume]
    J[Job posting] --> A[Analyze company]
    S --> M[Match]
    A --> M
    M --> D[Write draft]
    D --> C{Check every claim}
    C -- "problems found, up to 2 times" --> W[Rewrite]
    W --> C
    C -- "all proven, or out of tries" --> F[Best version]
```

The agent is a [LangGraph](https://github.com/langchain-ai/langgraph) graph behind a FastAPI
API, with a React frontend.

- **The checker does not trust the model alone.** The model must point to resume lines as
  proof. Plain code then confirms that those lines exist and that every number in the claim
  appears in the resume or the job posting. See [critic.py](backend/helper/critic.py).
- **A rewrite can be worse than the draft.** The agent keeps the version with the fewest
  problems, not the latest one. See [graph.py](backend/helper/graph.py).
- **An unclear send counts as sent.** If Gmail's answer is lost, the contact stays blocked
  until you decide, because a missing email is easier to fix than a duplicate. See
  [gmail.py](backend/helper/gmail.py).
- **Batches live in memory.** That keeps resumes off the disk and needs no queue server. In
  return, a restart clears running batches. See [jobs.py](backend/helper/jobs.py).

## Try it

You need a free API key from [build.nvidia.com](https://build.nvidia.com).

```sh
docker build -t email-studio .
docker run --rm -p 8000:8000 -e DEMO_MODE=true -e NVIDIA_API_KEY=your-key email-studio
```

Open http://localhost:8000 and choose **Use the example**.

### Development

This needs Python 3.13 and Node 22. Put `NVIDIA_API_KEY=your-key` in `backend/.env`, or
follow the [Gmail setup](backend/GMAIL_SETUP.md) if you also want to send emails.

```sh
# Terminal 1
cd backend
pip install -r requirements-test.txt
uvicorn main:app --port 8000

# Terminal 2
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. [TESTING.md](backend/TESTING.md) explains the tests.

### Public demo

[render.yaml](render.yaml) describes a demo server for [Render](https://render.com). Create a
Blueprint from this repository and enter the NVIDIA key when asked. In demo mode Gmail is
off and AI use is limited. One action is one written, revised, or checked email.

| Setting | Default | Meaning |
|---|---|---|
| `DEMO_MODE` | `false` | `true` turns on the demo rules |
| `DEMO_ACTIONS_PER_HOUR` | `30` | AI actions per visitor per hour |
| `DEMO_ACTIONS_PER_DAY` | `300` | AI actions for all visitors in 24 hours |
| `CLIENT_IP_HEADER` | not set | Header in which the host puts the visitor's address |

Behind a proxy, set `CLIENT_IP_HEADER` to a header that visitors cannot fake. Otherwise all
visitors share one hourly limit.
