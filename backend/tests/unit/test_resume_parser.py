from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from docx import Document
from fastapi import HTTPException, UploadFile

from helper import uploads
from helper.resume_parser import extract_resume_text


pytestmark = pytest.mark.unit


def test_extracts_trimmed_text_resume() -> None:
    upload = UploadFile(
        filename="resume.txt",
        file=BytesIO(b"  Python developer\n  "),
    )

    assert extract_resume_text(upload) == "Python developer"


def test_rejects_empty_resume() -> None:
    upload = UploadFile(filename="resume.txt", file=BytesIO(b""))

    with pytest.raises(HTTPException) as error:
        extract_resume_text(upload)

    assert error.value.status_code == 400
    assert error.value.detail == "Empty resume file uploaded."


def test_extracts_docx_resume() -> None:
    document = Document()
    document.add_paragraph("Python developer")
    content = BytesIO()
    document.save(content)
    content.seek(0)

    text = extract_resume_text(UploadFile(filename="resume.docx", file=content))

    assert "Python developer" in text


def _extract(filename: str, content: bytes) -> str:
    return extract_resume_text(UploadFile(filename=filename, file=BytesIO(content)))


def test_docx_tables_and_header_keep_their_reading_order() -> None:
    document = Document()
    document.sections[0].header.paragraphs[0].text = "Lina Haddad"
    document.add_paragraph("Skills")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "Languages"
    table.cell(1, 0).text = "Python"
    table.cell(1, 1).text = "Java"
    document.add_paragraph("Projects")
    content = BytesIO()
    document.save(content)

    text = _extract("resume.docx", content.getvalue())

    assert text.splitlines() == [
        "Lina Haddad", "Skills", "Languages", "Python", "Java", "Projects"
    ]


@pytest.mark.parametrize(
    ("filename", "content", "status"),
    [
        ("resume.pdf", b"not a pdf", 422),
        ("resume.docx", b"not a document", 422),
        ("resume.txt", b"   ", 422),
        ("resume.txt", b"x" * 30_001, 422),
        ("resume.html", b"<p>hello</p>", 400),
    ],
)
def test_unreadable_resumes_get_a_clear_error(filename, content, status) -> None:
    with pytest.raises(HTTPException) as error:
        _extract(filename, content)

    assert error.value.status_code == status


def test_rejects_an_archive_that_unpacks_to_an_enormous_size(monkeypatch) -> None:
    monkeypatch.setattr(uploads, "MAX_UNPACKED_BYTES", 1_000)
    content = BytesIO()
    with ZipFile(content, "w", ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "0" * 1_001)

    with pytest.raises(HTTPException) as error:
        _extract("resume.docx", content.getvalue())

    assert error.value.status_code == 413
