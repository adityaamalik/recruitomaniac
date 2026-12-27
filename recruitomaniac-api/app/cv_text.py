"""Read the embedded text of a stored CV, one PDF page at a time."""

from contextlib import contextmanager
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError


class CvTextError(ValueError):
    """The PDF could not supply text for a candidate profile."""


@contextmanager
def open_cv_pdf(pdf: bytes):
    try:
        with PdfReader(
            BytesIO(pdf), strict=True, root_object_recovery_limit=0
        ) as reader:
            yield reader
    except CvTextError:
        raise
    except FileNotDecryptedError as error:
        raise CvTextError("The PDF requires a password.") from error
    except Exception as error:
        # Damaged PDFs can also trigger built-in exceptions inside the parser.
        raise CvTextError("Could not read the PDF.") from error


def page_text(reader: PdfReader) -> list[str]:
    pages = [page.extract_text().strip() for page in reader.pages]
    # Keep empty pages in mixed documents so page numbers still match the CV.
    if not any(pages):
        raise CvTextError("The PDF contains no readable text.")
    return pages


def extract_cv_text(pdf: bytes) -> list[str]:
    """Return one string per page, including empty strings for pages without text."""
    with open_cv_pdf(pdf) as reader:
        return page_text(reader)
