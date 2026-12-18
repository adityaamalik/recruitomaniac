"""Server-side access to the private Supabase bucket used for CVs."""

from contextlib import contextmanager

import httpx
from fastapi import HTTPException

from app.config import settings
from app.cv_text import extract_cv_text

BUCKET = "recruitomaniac-cvs"
MAX_PDF_BYTES = 5 * 1024 * 1024


class CvStorage:
    def __init__(self, client: httpx.Client):
        self.client = client

    def ensure_private_bucket(self) -> None:
        bucket = self.client.get(f"bucket/{BUCKET}")
        # Some Storage API versions return HTTP 400 with a nested 404.
        missing = bucket.status_code == 404 or (
            bucket.status_code == 400
            and bucket.json().get("message") == "Bucket not found"
        )
        if missing:
            created = self.client.post(
                "bucket",
                json={
                    "name": BUCKET,
                    "public": False,
                    "allowed_mime_types": ["application/pdf"],
                    "file_size_limit": MAX_PDF_BYTES,
                },
            )
            # Another request may have created the bucket concurrently. Read back
            # its visibility before sending any bytes, even in that case.
            if created.is_error and created.status_code not in (400, 409):
                created.raise_for_status()
            bucket = self.client.get(f"bucket/{BUCKET}")
        bucket.raise_for_status()
        if bucket.json().get("public") is not False:
            raise HTTPException(503, "CV storage must use a private bucket.")

    def upload(self, path: str, data: bytes) -> None:
        self.client.post(
            f"object/{BUCKET}/{path}",
            content=data,
            headers={"Content-Type": "application/pdf", "x-upsert": "false"},
        ).raise_for_status()

    def remove(self, paths: list[str]) -> None:
        self.client.request(
            "DELETE", f"object/{BUCKET}", json={"prefixes": paths}
        ).raise_for_status()

    def download(self, path: str) -> bytes:
        try:
            with self.client.stream(
                "GET", f"object/authenticated/{BUCKET}/{path}"
            ) as response:
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_bytes(chunk_size=64 * 1024):
                    # Check actual bytes even when Storage omits Content-Length.
                    if len(data) + len(chunk) > MAX_PDF_BYTES:
                        raise HTTPException(413, "The stored CV exceeds 5 MB.")
                    data.extend(chunk)
                return bytes(data)
        except httpx.HTTPError:
            raise HTTPException(
                503, "Could not download the stored CV. Please try again."
            ) from None

    def signed_cv_url(self, path: str) -> str:
        object_url = f"object/sign/{BUCKET}/{path}"
        try:
            response = self.client.post(object_url, json={"expiresIn": 300})
            response.raise_for_status()
            signed = response.json()["signedURL"]
            # Supabase returns a path relative to its /storage/v1 endpoint.
            if not isinstance(signed, str) or not signed.startswith(
                f"/{object_url}?token="
            ):
                raise ValueError("Unexpected signed object path")
            return str(self.client.base_url.join(signed[1:]))
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise HTTPException(
                503, "Could not open the stored CV. Please try again."
            ) from None


@contextmanager
def open_cv_storage():
    if not settings.supabase_url or not settings.supabase_secret_key:
        raise HTTPException(503, "CV storage is not configured.")
    with httpx.Client(
        base_url=f"{settings.supabase_url.rstrip('/')}/storage/v1/",
        headers={"apikey": settings.supabase_secret_key.get_secret_value()},
        timeout=30,
    ) as client:
        yield CvStorage(client)


def read_stored_pages(path: str) -> list[str]:
    with open_cv_storage() as storage:
        pdf = storage.download(path)
    return extract_cv_text(pdf)
