"""Limit work admitted by the anonymous CV preview before FastAPI parses the form."""

from collections import deque
from threading import BoundedSemaphore, Lock
from time import monotonic

from fastapi import HTTPException, Request
from fastapi.routing import APIRoute

from app.cv_storage import MAX_PDF_BYTES

# The exact per-file limit is checked separately. Allow room for multipart headers.
MAX_BODY = MAX_PDF_BYTES + 16 * 1024
PREVIEWS_PER_MINUTE = 30


class PreviewRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()
        starts = deque()
        lock = Lock()
        slots = BoundedSemaphore(2)

        async def limited(request: Request):
            # A shared per-process budget avoids collecting IPs and applies behind proxies.
            with lock:
                now = monotonic()
                while starts and now - starts[0] >= 60:
                    starts.popleft()
                if len(starts) >= PREVIEWS_PER_MINUTE or not slots.acquire(
                    blocking=False
                ):
                    raise HTTPException(
                        429,
                        "CV preview is busy. Enter your details manually.",
                        headers={"Retry-After": "60"},
                    )
                starts.append(now)
            try:
                return await handle(request)
            finally:
                slots.release()

        return limited
