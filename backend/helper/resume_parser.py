import logging
from io import BytesIO
from typing import Any, Iterator

import pdfplumber
from docx import Document
from docx.table import Table
from fastapi import HTTPException, UploadFile

from .uploads import require_reasonable_archive


logger = logging.getLogger(__name__)

MAX_PDF_PAGES = 10
MAX_RESUME_CHARACTERS = 30_000


def _pdf_text(content: bytes) -> str:
    with pdfplumber.open(BytesIO(content)) as pdf:
        if len(pdf.pages) > MAX_PDF_PAGES:
            raise HTTPException(
                status_code=422,
                detail=f"This PDF has more than {MAX_PDF_PAGES} pages. Upload a shorter resume.",
            )
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def _docx_lines(container: Any) -> Iterator[str]:
    """Yield text in reading order, including tables, which many resume templates use."""
    for block in container.iter_inner_content():
        if not isinstance(block, Table):
            yield block.text
            continue
        seen = set()
        for row in block.rows:
            for cell in row.cells:
                if cell._tc not in seen:  # Merged cells are listed once per column.
                    seen.add(cell._tc)
                    yield from _docx_lines(cell)


def _docx_text(content: bytes) -> str:
    require_reasonable_archive(content)
    document = Document(BytesIO(content))
    lines = [
        line
        for section in document.sections
        if not section.header.is_linked_to_previous
        for line in _docx_lines(section.header)
    ]
    lines.extend(_docx_lines(document))
    return "\n".join(line for line in lines if line.strip())


def extract_resume_text(upload: UploadFile) -> str:
    content = upload.file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty resume file uploaded.")

    filename = (upload.filename or "").lower()
    try:
        if filename.endswith(".pdf"):
            text = _pdf_text(content)
        elif filename.endswith(".docx"):
            text = _docx_text(content)
        elif filename.endswith(".txt"):
            text = content.decode("utf-8", errors="ignore")
        else:
            raise HTTPException(
                status_code=400,
                detail="Unsupported file type. Use PDF, DOCX, or TXT.",
            )
    except HTTPException:
        raise
    except Exception as error:  # The parsers raise many types for damaged files.
        logger.warning("Could not read a resume: %s", type(error).__name__)
        raise HTTPException(
            status_code=422,
            detail="Could not read this resume. The file may be damaged or protected.",
        ) from error

    text = text.strip()
    if not text:
        raise HTTPException(
            status_code=422,
            detail="No text found in this resume. A scanned PDF needs a text version.",
        )
    if len(text) > MAX_RESUME_CHARACTERS:
        raise HTTPException(status_code=422, detail="This resume is too long. Shorten it.")
    return text
