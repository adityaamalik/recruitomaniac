import json

import httpx
import pytest
from fastapi import HTTPException

from app.cv_storage import BUCKET, MAX_PDF_BYTES, CvStorage


def test_create_and_use_private_bucket():
    requests = []
    replies = [
        httpx.Response(404),
        httpx.Response(200),
        httpx.Response(200, json={"public": False}),
        httpx.Response(200),
        httpx.Response(200),
    ]

    def handle(request):
        requests.append(request)
        return replies.pop(0)

    with httpx.Client(
        base_url="https://storage.test/storage/v1/",
        transport=httpx.MockTransport(handle),
    ) as client:
        storage = CvStorage(client)
        storage.ensure_private_bucket()
        storage.upload("job/cv.pdf", b"sample")
        storage.remove(["job/cv.pdf"])

    assert json.loads(requests[1].content) == {
        "name": BUCKET,
        "public": False,
        "allowed_mime_types": ["application/pdf"],
        "file_size_limit": MAX_PDF_BYTES,
    }
    upload = requests[3]
    assert upload.method == "POST"
    assert upload.url.path == f"/storage/v1/object/{BUCKET}/job/cv.pdf"
    assert upload.headers["content-type"] == "application/pdf"
    assert upload.headers["x-upsert"] == "false"
    assert upload.content == b"sample"
    assert requests[4].method == "DELETE"
    assert json.loads(requests[4].content) == {"prefixes": ["job/cv.pdf"]}


def test_public_bucket_is_refused():
    def handle(request):
        assert request.method == "GET"
        return httpx.Response(200, json={"public": True})

    with (
        httpx.Client(
            base_url="https://storage.test", transport=httpx.MockTransport(handle)
        ) as client,
        pytest.raises(HTTPException, match="private bucket"),
    ):
        CvStorage(client).ensure_private_bucket()
