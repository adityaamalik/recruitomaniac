import uuid
from contextlib import nullcontext
from io import BytesIO

import httpx
import pytest
from pypdf import PdfWriter
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import cv_uploads
from app.cv_storage import MAX_PDF_BYTES
from app.database import engine
from app.models import Candidate, User
from tests.helpers import client, log_in
from tests.test_jobs import save_job


def pdf(size=None):
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    stream = BytesIO()
    writer.write(stream)
    data = stream.getvalue()
    if size:
        # A comment after the cross-reference table keeps every object offset valid.
        data = data.replace(
            b"startxref", b"%" * (size - len(data) - 1) + b"\nstartxref"
        )
    return data


class FakeStorage:
    def __init__(self):
        self.objects = {}

    def ensure_private_bucket(self):
        pass

    def upload(self, path, data):
        self.objects[path] = data

    def download(self, path):
        return self.objects[path]

    def remove(self, paths):
        for path in paths:
            self.objects.pop(path, None)


@pytest.fixture
def storage(monkeypatch):
    store = FakeStorage()
    monkeypatch.setattr(cv_uploads, "open_cv_storage", lambda: nullcontext(store))
    return store


@pytest.fixture
def job(empty_tables):
    headers = log_in("jane@acme.de")
    job_id = save_job(headers).json()["id"]
    return f"/recruiter/jobs/{job_id}/candidates", headers


def upload(job, *documents):
    url, headers = job
    return client.post(
        url,
        headers=headers,
        files=[("files", ("CV.pdf", data, "application/pdf")) for data in documents],
    )


def test_save_two_pdfs_with_the_same_name(job, storage):
    first, second = pdf(MAX_PDF_BYTES), pdf()
    colleague = log_in("max@acme.de")
    response = upload((job[0], colleague), first, second)
    assert response.status_code == 201
    results = response.json()
    assert len(results) == 2
    with Session(engine) as db:
        uploader = db.scalars(select(User).where(User.email == "max@acme.de")).one()
        for result, data in zip(results, (first, second), strict=True):
            candidate = db.get(Candidate, uuid.UUID(result["id"]))
            assert candidate.uploaded_by_id == uploader.id
            assert candidate.company_id == uploader.company_id
            assert f"/{candidate.job_id}/" in job[0]
            assert (
                candidate.original_filename == result["original_filename"] == "CV.pdf"
            )
            assert result["status"] == "new"
            assert "storage_path" not in result
            assert storage.objects[candidate.storage_path] == data
    assert len(storage.objects) == 2


@pytest.mark.parametrize(
    ("invalid", "status"),
    [
        (b"plain text", 422),
        (b"%PDF-1.7\ntruncated", 422),
        (b"x" * (MAX_PDF_BYTES + 1), 413),
    ],
    ids=["renamed-text", "broken-pdf", "over-limit"],
)
def test_invalid_second_file_refuses_whole_batch(job, storage, invalid, status):
    assert upload(job, pdf(), invalid).status_code == status
    assert storage.objects == {}
    with Session(engine) as db:
        assert db.scalars(select(Candidate)).all() == []


def test_upload_requires_login_and_company_job(job, storage):
    assert upload((job[0], {}), pdf()).status_code == 401
    assert upload((job[0], log_in("john@other.de")), pdf()).status_code == 404
    assert client.post(job[0], headers=job[1]).status_code == 422
    assert storage.objects == {}


@pytest.mark.parametrize("failure", ["second-upload", "commit"])
def test_failed_batch_cleans_up_rows_and_objects(job, storage, monkeypatch, failure):
    if failure == "second-upload":

        def upload_then_timeout(path, data):
            storage.objects[path] = data
            if len(storage.objects) == 2:
                raise httpx.ReadTimeout("Lost the storage response")

        monkeypatch.setattr(storage, "upload", upload_then_timeout)
    else:

        def fail_commit(self):
            raise SQLAlchemyError("Commit failed")

        monkeypatch.setattr(Session, "commit", fail_commit)

    assert upload(job, pdf(), pdf()).status_code == 503
    assert storage.objects == {}
    with Session(engine) as db:
        assert db.scalars(select(Candidate)).all() == []


def test_list_uploads_by_job_newest_first(job, storage):
    url, headers = job
    colleague = log_in("max@acme.de")
    assert client.get(url, headers=colleague).json() == []
    first = upload(job, pdf()).json()[0]
    second = upload((url, colleague), pdf()).json()[0]
    other_job = save_job(headers).json()["id"]
    assert (
        upload((f"/recruiter/jobs/{other_job}/candidates", headers), pdf()).status_code
        == 201
    )
    assert client.get(url, headers=colleague).json() == [second, first]
    assert client.get(url).status_code == 401
    foreign = client.get(url, headers=log_in("sam@other.de"))
    missing = client.get(f"/recruiter/jobs/{uuid.uuid4()}/candidates", headers=headers)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
