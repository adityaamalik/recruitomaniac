from app.application_autofill import application_suggestions
from evaluations.cv_dataset import GOLD, fixture
from evaluations.pdf_fixture import make_pdf


def test_years_and_role_dates_are_not_a_phone_number():
    pdf, _ = fixture(GOLD[0], "one-column")
    result = application_suggestions(pdf, [])
    assert result["name"] == GOLD[0]["name"]
    assert "phone" not in result


def test_explicit_contact_details_and_selected_answers():
    pdf = make_pdf(b"""BT /F1 10 Tf 10 150 Td (Name: Alex Example) Tj
    0 -12 Td (City: London) Tj 0 -12 Td (Country: UK) Tj
    0 -12 Td (Phone: 020 7946 0958) Tj 0 -12 Td (Willing to relocate: Yes) Tj
    0 -12 Td (Expected salary: GBP 60k annually) Tj ET""")
    assert application_suggestions(pdf, ["willing_to_relocate", "expected_salary"]) == {
        "name": "Alex Example",
        "city": "London",
        "country": "UK",
        "phone": "020 7946 0958",
        "willing_to_relocate": "Yes",
        "expected_salary": "GBP 60k annually",
    }


def test_skills_only_provide_no_suggestions():
    pdf = make_pdf(b"BT /F1 12 Tf (Skills) Tj 0 -12 Td (SQL and Python) Tj ET")
    assert application_suggestions(pdf, ["portfolio", "willing_to_relocate"]) == {}


def test_labeled_national_phone_without_location():
    pdf = make_pdf(b"BT /F1 10 Tf (Phone: 020 7946 0958) Tj ET")
    assert application_suggestions(pdf, []) == {"phone": "020 7946 0958"}


def test_preview_only_suggests_from_first_five_pages():
    first = b"BT /F1 10 Tf (Name: Alex Example) Tj ET"
    late = b"BT /F1 10 Tf (Expected salary: 120000) Tj ET"
    result = application_suggestions(
        make_pdf(first, first, first, first, first, late), ["expected_salary"]
    )
    assert result == {"name": "Alex Example"}
