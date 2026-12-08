"""Bound multipart request bytes before the parser can spool an oversized request."""

from starlette.datastructures import Headers
from starlette.formparsers import MultiPartException
from starlette.responses import JSONResponse

from app.core.config import settings


class UploadBodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        multipart = path == "/api/files/upload" or (path.startswith("/api/files/") and path.endswith("/versions"))
        if scope["type"] != "http" or scope["method"] != "POST" or not multipart:
            return await self.app(scope, receive, send)

        limit = settings.max_file_size_bytes + 64 * 1024
        rejection = JSONResponse({"detail": "Upload exceeds the configured request size limit."}, status_code=413)
        length = Headers(scope=scope).get("content-length")
        if length and length.isdecimal() and int(length) > limit:
            return await rejection(scope, receive, send)
        received = 0
        rejected = False

        async def read():
            nonlocal received, rejected
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                rejected = True
                # Starlette closes all partially spooled form files on this exception.
                raise MultiPartException("Upload exceeds request size limit.")
            return message

        async def respond(message):
            if not rejected:
                await send(message)
            elif message["type"] == "http.response.start":
                await rejection(scope, receive, send)

        await self.app(scope, read, respond)
