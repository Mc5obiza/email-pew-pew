import json
import sys
from pathlib import Path

from dotenv import load_dotenv


def main() -> int:
    backend_dir = Path(__file__).resolve().parent
    load_dotenv(backend_dir / ".env")

    from helper.llm import get_llm

    try:
        get_llm()
    except ValueError as error:
        print(f"{error} Use the environment or backend/.env.", file=sys.stderr)
        return 2

    from fastapi.testclient import TestClient

    from main import app

    workbook_path = backend_dir / "samples" / "mock_internships.xlsx"
    resume = (
        "Alex Morgan is a computer science student with experience building "
        "Python applications, REST APIs, data pipelines, and machine learning "
        "prototypes. Alex has collaborated on small software teams and is "
        "seeking an internship focused on practical engineering and learning."
    )
    with TestClient(app) as client, workbook_path.open("rb") as workbook:
        response = client.post(
            "/bulk-jobs",
            files={
                "resume_file": ("mock_resume.txt", resume.encode("utf-8"), "text/plain"),
                "spreadsheet_file": (
                    workbook_path.name,
                    workbook,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            data={
                "sender_name": "Alex Morgan",
                "sender_email": "alex@example.com",
            },
        )
        if response.status_code != 202:
            print(
                f"Pipeline request failed ({response.status_code}): {response.text}",
                file=sys.stderr,
            )
            return 1

        job = response.json()
        rows = {}
        events = client.get(f"/bulk-jobs/{job['job_id']}/events").text
        for line in events.splitlines():
            if line.startswith("data: "):
                rows.update({row["index"]: row for row in json.loads(line[6:]).get("rows", [])})

    skipped = job["skipped"]
    drafts = [row for row in rows.values() if row["status"] == "done"]
    failed = [row for row in rows.values() if row["status"] == "failed"]
    print(f"Generated drafts: {len(drafts)}")
    print(f"Skipped rows: {len(skipped)}")
    print(f"Failed rows: {len(failed)}")
    for draft in drafts:
        email = draft["email"]
        unproven = sum(claim["status"] == "unsupported" for claim in email["claims"])
        print(
            f"- {draft['company']}: {email['subject']} "
            f"(rewrites: {email['rewrites']}, unproven claims: {unproven})"
        )

    if len(drafts) != 10 or skipped or failed:
        print("Expected 10 generated drafts and no skipped or failed rows.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
