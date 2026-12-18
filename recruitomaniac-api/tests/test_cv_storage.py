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


def test_sign_existing_private_object_for_five_minutes():
    path = "company/job/candidate.pdf"
    route = f"/object/sign/{BUCKET}/{path}"

    def handle(request):
        assert request.method == "POST"
        assert request.url.path == f"/storage/v1{route}"
        assert json.loads(request.content) == {"expiresIn": 300}
        return httpx.Response(200, json={"signedURL": f"{route}?token=test"})

    with httpx.Client(
        base_url="https://storage.test/storage/v1/",
        transport=httpx.MockTransport(handle),
    ) as client:
        assert (
            CvStorage(client).signed_cv_url(path)
            == f"https://storage.test/storage/v1{route}?token=test"
        )


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(400, json={"message": "Object not found"}),
        httpx.Response(200, json={"signedURL": "https://other.example/file"}),
    ],
)
def test_signing_failure_returns_a_safe_error(reply):
    with (
        httpx.Client(
            base_url="https://storage.test/storage/v1/",
            transport=httpx.MockTransport(lambda request: reply),
        ) as client,
        pytest.raises(HTTPException) as error,
    ):
        CvStorage(client).signed_cv_url("company/job/candidate.pdf")
    assert error.value.status_code == 503


def test_download_reads_private_object_up_to_upload_limit():
    path = "company/job/candidate.pdf"
    data = b"x" * MAX_PDF_BYTES

    def handle(request):
        assert request.method == "GET"
        assert request.url.path == f"/storage/v1/object/authenticated/{BUCKET}/{path}"
        assert request.headers["apikey"] == "test-key"
        return httpx.Response(200, content=data)

    with httpx.Client(
        base_url="https://storage.test/storage/v1/",
        headers={"apikey": "test-key"},
        transport=httpx.MockTransport(handle),
    ) as client:
        assert CvStorage(client).download(path) == data


def test_download_refuses_oversized_stream_without_content_length():
    def handle(request):
        return httpx.Response(200, content=iter([b"x" * MAX_PDF_BYTES, b"x"]))

    with (
        httpx.Client(
            base_url="https://storage.test", transport=httpx.MockTransport(handle)
        ) as client,
        pytest.raises(HTTPException) as error,
    ):
        CvStorage(client).download("cv.pdf")
    assert error.value.status_code == 413


@pytest.mark.parametrize("status", [404, 503])
def test_download_failure_hides_storage_details(status):
    def handle(request):
        return httpx.Response(status, text="private storage details")

    with (
        httpx.Client(
            base_url="https://storage.test", transport=httpx.MockTransport(handle)
        ) as client,
        pytest.raises(HTTPException) as error,
    ):
        CvStorage(client).download("cv.pdf")
    assert error.value.status_code == 503
    assert error.value.detail == "Could not download the stored CV. Please try again."
