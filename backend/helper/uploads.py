"""Size limits for uploaded files."""

from io import BytesIO
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


MAX_REQUEST_BYTES = 10_000_000
MAX_UNPACKED_BYTES = 100_000_000
TOO_LARGE = "This upload is too large. Files can be up to 10 MB in total."


class RequestSizeLimit:
    """Refuse large requests before they are read into memory or onto the disk."""

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_REQUEST_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await JSONResponse({"detail": TOO_LARGE}, status_code=413)(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            # A chunked request does not declare its size, so count what arrives.
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                raise HTTPException(status_code=413, detail=TOO_LARGE)
            return message

        await self.app(scope, limited_receive, send)


def require_reasonable_archive(content: bytes) -> None:
    """Reject .docx and .xlsx files that unpack to an enormous size (zip bombs)."""
    try:
        with ZipFile(BytesIO(content)) as archive:
            unpacked = sum(item.file_size for item in archive.infolist())
    except BadZipFile:
        return  # The parser reports damaged files with its own message.
    if unpacked > MAX_UNPACKED_BYTES:
        raise HTTPException(status_code=413, detail=TOO_LARGE)
