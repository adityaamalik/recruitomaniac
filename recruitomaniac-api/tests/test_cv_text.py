import pytest

from app.cv_text import CvTextError, extract_cv_text
from evaluations.pdf_fixture import make_pdf

# Paint a grayscale image on the page, as on a scan without a text layer.
IMAGE_ONLY = b"q 80 0 0 40 20 60 cm BI /W 2 /H 1 /BPC 8 /CS /G ID \x00\x80 EI Q"
NAME = b"BT /F1 14 Tf 20 120 Td (Ren\xe9 Example) Tj ET"
SKILLS = b"BT /F1 14 Tf 20 120 Td (Skills) Tj 0 -18 Td (Python and SQL) Tj ET"


def test_preserves_page_positions_accents_and_lines():
    pdf = make_pdf(NAME, IMAGE_ONLY, SKILLS)
    assert extract_cv_text(pdf) == ["René Example", "", "Skills\nPython and SQL"]


@pytest.mark.parametrize("commands", [IMAGE_ONLY, b"", b"BT /F1 14 Tf (   ) Tj ET"])
def test_pdf_without_readable_text(commands):
    with pytest.raises(CvTextError, match="no readable text"):
        extract_cv_text(make_pdf(commands))


def test_password_protected_pdf():
    with pytest.raises(CvTextError, match="requires a password"):
        extract_cv_text(make_pdf(NAME, password="fictional-password"))


def test_truncated_pdf():
    with pytest.raises(CvTextError, match="Could not read the PDF"):
        extract_cv_text(make_pdf(NAME)[:100])
