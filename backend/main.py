import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any, AsyncIterator, Dict, Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles


load_dotenv(Path(__file__).with_name(".env"))
os.environ.pop("OAUTHLIB_INSECURE_TRANSPORT", None)

from helper.critic import build_critic_chain, check_claims
from helper.demo import MAX_BULK_ROWS, is_demo, quota, require_gmail_enabled
from helper.gmail import (
    SendEmailRequest,
    disconnect_gmail,
    gmail_callback,
    gmail_login,
    gmail_status,
    send_gmail,
)
from helper.graph import build_email_graph, summarize_resume
from helper.jobs import BulkJob, create_job, get_job
from helper.llm import get_llm
from helper.models import (
    MAX_BODY,
    MAX_DESCRIPTION,
    EmailReview,
    GeneratedEmail,
    GenerateEmailRequest,
    GraphState,
    ResumeSummary,
    RevisedEmail,
    ReviseEmailRequest,
)
from helper.resume_parser import extract_resume_text
from helper.revise import revise_email
from helper.spreadsheet import read_internship_rows
from helper.uploads import RequestSizeLimit


logger = logging.getLogger(__name__)

STREAM_INTERVAL_SECONDS = 0.4
STREAM_KEEPALIVE_SECONDS = 15
MAX_ROW_DETAILS = 5_000

app = FastAPI(title="AI Internship Email Generator")
frontend_origins = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(RequestSizeLimit)
# Added last, so it runs first and its headers are on every answer, including refusals.
app.add_middleware(
    CORSMiddleware,
    allow_origins=frontend_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

email_graph: Optional[Any] = None


def _get_email_graph() -> Any:
    global email_graph
    if email_graph is None:
        try:
            email_graph = build_email_graph()
        except ValueError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
    return email_graph


def _run_email_graph(
    resume_text: str,
    company_description: str,
    sender_name: Optional[str],
    sender_email: Optional[str],
    resume_summary: Optional[ResumeSummary] = None,
) -> GeneratedEmail:
    state: GraphState = {
        "resume_text": resume_text,
        "company_description": company_description,
        "sender_name": sender_name,
        "sender_email": sender_email,
        "resume_summary": resume_summary,
    }
    return _get_email_graph().invoke(state)["email_final"]


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/config")
def get_config() -> Dict[str, object]:
    """Tell the frontend whether this is the public demo."""
    demo = is_demo()
    return {"demo": demo, "max_bulk_rows": MAX_BULK_ROWS if demo else None}


gmail_only = [Depends(require_gmail_enabled)]


@app.get("/auth/gmail/status", dependencies=gmail_only)
def get_gmail_status(request: Request, response: Response) -> Dict[str, object]:
    return gmail_status(request, response)


@app.get("/auth/gmail/login", dependencies=gmail_only)
def start_gmail_login(request: Request, response: Response) -> Dict[str, str]:
    return gmail_login(request, response)


@app.get("/auth/gmail/callback", name="gmail_callback", dependencies=gmail_only)
def complete_gmail_login(
    request: Request,
    error: Optional[str] = None,
    state: Optional[str] = None,
) -> Response:
    return gmail_callback(request, error, state)


@app.post("/auth/gmail/send", dependencies=gmail_only)
def send_email_with_gmail(request: Request, payload: SendEmailRequest) -> Dict[str, object]:
    return send_gmail(request, payload)


@app.delete("/auth/gmail/disconnect", dependencies=gmail_only)
def disconnect_gmail_account(request: Request, response: Response) -> Dict[str, bool]:
    return disconnect_gmail(request, response)


@app.post("/generate-email", response_model=GeneratedEmail)
def generate_email(request: Request, payload: GenerateEmailRequest) -> GeneratedEmail:
    _get_email_graph()  # Report a missing API key as 503, not as a model failure.
    quota.charge(request)
    try:
        return _run_email_graph(
            payload.resume_text,
            payload.company_description,
            payload.sender_name,
            payload.sender_email,
        )
    except Exception as error:
        logger.exception("Email generation failed.")
        raise HTTPException(
            status_code=502,
            detail="The AI model could not generate this email. Try again in a moment.",
        ) from error


@app.post("/check-email", response_model=EmailReview)
def check_email(
    request: Request,
    resume_file: UploadFile = File(...),
    body: str = Form(..., max_length=MAX_BODY),
) -> EmailReview:
    """Check an edited draft against the resume again."""
    resume_text = extract_resume_text(resume_file)
    quota.charge(request)
    try:
        return check_claims(build_critic_chain(get_llm()), resume_text, body)
    except Exception as error:
        logger.exception("Claim check failed.")
        raise HTTPException(
            status_code=502,
            detail="The AI model could not check this email. Your draft is unchanged.",
        ) from error


@app.post("/revise-email", response_model=RevisedEmail)
def revise_email_draft(request: Request, payload: ReviseEmailRequest) -> RevisedEmail:
    quota.charge(request)
    try:
        return revise_email(payload)
    except Exception as error:
        logger.exception("Email revision failed.")
        raise HTTPException(
            status_code=502,
            detail="The AI model could not revise this email. Your draft is unchanged.",
        ) from error


@app.post("/generate-email/from-file", response_model=GeneratedEmail)
def generate_email_from_file(
    request: Request,
    resume_file: UploadFile = File(...),
    company_description: str = Form(..., max_length=MAX_DESCRIPTION),
    sender_name: Optional[str] = Form(None, max_length=200),
    sender_email: Optional[str] = Form(None, max_length=320),
) -> GeneratedEmail:
    resume_text = extract_resume_text(resume_file)
    payload = GenerateEmailRequest(
        resume_text=resume_text,
        company_description=company_description,
        sender_name=sender_name,
        sender_email=sender_email,
    )
    return generate_email(request, payload)


@app.post("/bulk-jobs", status_code=202)
def start_bulk_job(
    request: Request,
    resume_file: UploadFile = File(...),
    spreadsheet_file: UploadFile = File(...),
    filter_text: str = Form(""),
    sender_name: Optional[str] = Form(None, max_length=200),
    sender_email: Optional[str] = Form(None, max_length=320),
) -> Dict[str, object]:
    if not (spreadsheet_file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Upload an Excel .xlsx workbook.")

    try:
        rows, skipped = read_internship_rows(spreadsheet_file.file.read(), filter_text)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    if not rows and not skipped:
        raise HTTPException(
            status_code=422,
            detail="No internship rows matched the filter. Check the filter or workbook headers.",
        )
    if is_demo() and len(rows) > MAX_BULK_ROWS:
        raise HTTPException(
            status_code=422,
            detail=f"The demo writes up to {MAX_BULK_ROWS} emails at once. Use the filter.",
        )

    resume_text = extract_resume_text(resume_file)
    _get_email_graph()  # Report a missing API key once instead of once per row.

    def generate(row: Dict[str, Any], resume_summary: ResumeSummary) -> GeneratedEmail:
        return _run_email_graph(
            resume_text,
            (
                f"Company: {row['company']}\n"
                f"Internship subject: {row['internship_subject']}\n"
                f"Specialty: {row['specialty']}\n"
                f"Country: {row['country']}\n\n"
                f"Spreadsheet details:\n{row['company_description'][:MAX_ROW_DETAILS]}"
            ),
            sender_name,
            sender_email,
            resume_summary,
        )

    if not rows:
        return {"job_id": None, "total": 0, "skipped": skipped}
    quota.charge(request, len(rows))
    job = create_job(rows, lambda: summarize_resume(resume_text), generate)
    return {"job_id": job.id, "total": len(rows), "skipped": skipped}


def _require_job(job_id: str) -> BulkJob:
    job = get_job(job_id)
    if job is None:
        raise HTTPException(
            status_code=404, detail="This batch has expired. Generate it again."
        )
    return job


@app.get("/bulk-jobs/{job_id}/events")
def stream_bulk_job(job_id: str) -> StreamingResponse:
    """Stream row changes as server-sent events until the job is finished."""
    job = _require_job(job_id)

    async def events() -> AsyncIterator[str]:
        version = -1
        idle_seconds = 0.0
        while True:
            next_version, finished, rows = job.changes_since(version)
            if rows:
                yield f"data: {json.dumps({'rows': rows})}\n\n"
                idle_seconds = 0.0
            version = next_version
            if finished:
                yield "event: finished\ndata: {}\n\n"
                return
            await asyncio.sleep(STREAM_INTERVAL_SECONDS)
            idle_seconds += STREAM_INTERVAL_SECONDS
            if idle_seconds >= STREAM_KEEPALIVE_SECONDS:
                yield ": keep-alive\n\n"
                idle_seconds = 0.0

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/bulk-jobs/{job_id}/retry")
def retry_bulk_job(
    request: Request, job_id: str, index: Optional[int] = None
) -> Dict[str, int]:
    job = _require_job(job_id)
    quota.charge(request, job.count_failed(index))
    return {"queued": job.retry_failed(index)}


@app.post("/bulk-jobs/{job_id}/stop")
def stop_bulk_job(job_id: str) -> Dict[str, bool]:
    _require_job(job_id).stop()
    return {"stopped": True}


# In Docker the backend also serves the built frontend. Mounted last, so routes win.
if os.getenv("FRONTEND_DIST"):
    app.mount("/", StaticFiles(directory=os.environ["FRONTEND_DIST"], html=True))
