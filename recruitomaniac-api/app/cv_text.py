"""Read the embedded text of a stored CV, one PDF page at a time."""

from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError


class CvTextError(ValueError):
    """The PDF could not supply text for a candidate profile."""


def extract_cv_text(pdf: bytes) -> list[str]:
    """Return one string per page, including empty strings for pages without text."""
    try:
        with PdfReader(
            BytesIO(pdf), strict=True, root_object_recovery_limit=0
        ) as reader:
            pages = [page.extract_text().strip() for page in reader.pages]
    except FileNotDecryptedError as error:
        raise CvTextError("The PDF requires a password.") from error
    except Exception as error:
        # Damaged PDFs can also trigger built-in exceptions inside the parser.
        raise CvTextError("Could not read the PDF.") from error

    # Keep empty pages in mixed documents so page numbers still match the CV.
    if not any(pages):
        raise CvTextError("The PDF contains no readable text.")
    return pages
