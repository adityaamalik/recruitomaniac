"""Suggest editable application values using only the submitted CV."""

import re
from itertools import islice
from urllib.parse import unquote

import httpx
import phonenumbers
import pycountry

from app.cv_links import page_uris
from app.cv_text import CvTextError, open_cv_pdf
from app.public_links import is_web_url

PREVIEW_PAGES = 5
EMAIL = re.compile(r"[\w.!#$%&'*+/=?^_\x60{|}~-]+@[\w-]+(?:\.[\w-]+)+")
NAME_WORD = r"[^\W\d_]+(?:[’'.-][^\W\d_]+)*\.?"
ROLE_OR_HEADING = re.compile(
    r"\b(cv|curriculum|resume|résumé|engineer|analyst|developer|scientist|manager|designer|director|consultant|student|experience|summary|portfolio|skills|profile|contact|education|references)\b",
    re.IGNORECASE,
)
QUESTION_LABELS = {
    "expected_salary": r"expected salary|salary expectation[s]?",
    "notice_period": r"notice period",
    "willing_to_relocate": r"willing to relocate|open to relocation",
    "portfolio": r"portfolio(?: (?:url|website|link))?",
}


def labeled(lines, label):
    pattern = re.compile(rf"^(?:{label})\s*[:：]\s*(.+)$", re.IGNORECASE)
    for line in lines:
        if match := pattern.match(line):
            return match[1].strip()
    return ""


def country_code(value):
    aliases = {"uk": "GB", "u.k.": "GB", "u.s.": "US", "u.s.a.": "US"}
    try:
        return pycountry.countries.lookup(aliases.get(value.casefold(), value)).alpha_2
    except LookupError:
        return None


def location(header):
    city = labeled(header, r"(?:current )?city")
    country = labeled(header, r"(?:current )?country")
    for line in header:
        place = line.rsplit("|", 1)[-1].strip()
        place = re.sub(
            r"^(?:(?:current )?location|address)\s*:\s*", "", place, flags=re.IGNORECASE
        )
        parts = [part.strip() for part in place.split(",")]
        if (
            len(parts) >= 2
            and country_code(parts[-1])
            and re.fullmatch(r"[\w .’'-]+", parts[0])
        ):
            return city or parts[0], country or parts[-1]
    return city, country


def web_url(value):
    if not value or any(char.isspace() for char in value):
        return ""
    try:
        url = httpx.URL(value if "://" in value else "https://" + value)
        if is_web_url(url) and "." in url.host:
            return str(url)
    except (ValueError, httpx.InvalidURL):
        pass
    return ""


def application_suggestions(pdf: bytes, questions: list[str]) -> dict[str, str]:
    with open_cv_pdf(pdf) as reader:
        # Preview is optional. Only screening after submission needs the entire CV.
        preview_pages = list(islice(reader.pages, PREVIEW_PAGES))
        pages = [page.extract_text().strip() for page in preview_pages]
        if not any(pages):
            raise CvTextError("The preview has no readable text.")
        annotations = [uri for page in preview_pages for uri in page_uris(page)]
    lines = [
        line.strip() for page in pages for line in page.splitlines() if line.strip()
    ]
    # Restrict unlabeled contact guesses to the heading, before employers and references.
    header = []
    for line in lines[:20]:
        if re.fullmatch(
            r"(?:work |professional |employment )?(?:experience|history)|education|references|projects|skills",
            line.strip(": "),
            re.IGNORECASE,
        ):
            break
        header.append(line)
    name = labeled(lines, r"(?:full )?name")
    if not name and header:
        first = header[0].split("|")[0].strip()
        if re.fullmatch(
            rf"{NAME_WORD}(?: +{NAME_WORD}){{1,4}}", first
        ) and not ROLE_OR_HEADING.search(first):
            name = first
    email = EMAIL.search(labeled(lines, r"(?:contact )?e-?mail") or "\n".join(header))
    if not email:
        targets = {
            unquote(uri[7:].split("?")[0])
            for uri in annotations
            if uri.lower().startswith("mailto:")
        }
        if len(targets) == 1:
            email = EMAIL.fullmatch(targets.pop())

    city, country = location(header)
    phone_text = labeled(lines, r"(?:mobile|phone|telephone|tel)(?: number)?")
    tel_links = {
        unquote(uri[4:]) for uri in annotations if uri.lower().startswith("tel:")
    }
    if not phone_text and len(tel_links) == 1:
        phone_text = tel_links.pop()
    # Explicit numbers can be national-format even when the CV omits its country.
    # Unlabeled numbers need validation so dates and postal codes stay out of the form.
    if (
        re.fullmatch(r"\+?[0-9() .-]+", phone_text)
        and len(re.sub(r"\D", "", phone_text)) >= 7
    ):
        phone = phone_text
    else:
        matches = phonenumbers.PhoneNumberMatcher(
            phone_text or "\n".join(header),
            country_code(country),
            leniency=phonenumbers.Leniency.VALID,
        )
        phone = next(
            (
                p.raw_string
                for p in matches
                if len(re.sub(r"\D", "", p.raw_string)) >= 7
            ),
            "",
        )
    values = {
        "name": name,
        "email": email[0] if email else "",
        "phone": phone,
        "city": city,
        "country": country,
    }
    for key in questions:
        value = labeled(lines, QUESTION_LABELS[key])
        if key == "portfolio":
            value = web_url(value)
            if not value and any(
                re.fullmatch(rf"{QUESTION_LABELS[key]}\s*:?", line, re.IGNORECASE)
                for line in lines
            ):
                targets = {
                    web_url(uri)
                    for uri in annotations
                    if uri.lower().startswith(("https://", "http://"))
                } - {""}
                if len(targets) == 1:
                    value = targets.pop()
        elif key == "willing_to_relocate":
            value = value.capitalize() if value.casefold() in ("yes", "no") else ""
        values[key] = value
    # Offer values the final application can accept (40 characters for phone, 200 for text).
    return {
        key: value
        for key, value in values.items()
        if value and len(value) <= (40 if key == "phone" else 200)
    }
