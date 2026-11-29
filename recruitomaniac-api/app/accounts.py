"""Users and their companies, matched by the domain of their email.

Everyone with an email at the same domain belongs to the same company: the first
person from acme.de creates the company "Acme", and everyone after them joins it.
"""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Company, User

# Personal email providers. They don't belong to one company, so they can't be used.
# This list is short on purpose: it covers the most common ones, not all of them.
PERSONAL_EMAIL_DOMAINS = {
    "aol.com",
    "freenet.de",
    "gmail.com",
    "gmx.com",
    "gmx.de",
    "gmx.net",
    "googlemail.com",
    "hotmail.com",
    "hotmail.de",
    "icloud.com",
    "live.com",
    "live.de",
    "mail.com",
    "mail.de",
    "mailbox.org",
    "me.com",
    "msn.com",
    "outlook.com",
    "outlook.de",
    "posteo.de",
    "proton.me",
    "protonmail.com",
    "t-online.de",
    "web.de",
    "yahoo.com",
    "yahoo.de",
    "yandex.com",
    "zoho.com",
}


def email_domain(email: str) -> str:
    """The part after the "@": "jane@acme.de" -> "acme.de"."""
    return email.rsplit("@", 1)[1]


def clean_work_email(email: str) -> str:
    """Return the email in lowercase, or stop the request if it's a personal address."""
    email = email.strip().lower()
    if email_domain(email) in PERSONAL_EMAIL_DOMAINS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Please use your work email. Personal addresses, such as Gmail or "
                "Outlook, can't be used because your company comes from your email."
            ),
        )
    return email


def company_name_from_domain(domain: str) -> str:
    """Guess a company's name from its domain: "big-corp.co.uk" -> "Big Corp"."""
    first_part = domain.split(".")[0]
    return first_part.replace("-", " ").title()


def find_or_create_user(db: Session, email: str) -> User:
    """Return the user with this email, creating them and their company if needed.

    "ON CONFLICT DO NOTHING" means: insert the row, unless one with the same unique
    value (domain or email) already exists. That also covers two colleagues logging
    in for the first time at the same moment: the database keeps only one company.
    """
    domain = email_domain(email)

    db.execute(
        insert(Company)
        .values(name=company_name_from_domain(domain), domain=domain)
        .on_conflict_do_nothing(index_elements=["domain"])
    )
    company = db.scalars(select(Company).where(Company.domain == domain)).one()

    db.execute(
        insert(User)
        .values(email=email, company_id=company.id)
        .on_conflict_do_nothing(index_elements=["email"])
    )
    user = db.scalars(select(User).where(User.email == email)).one()

    db.commit()  # save the new rows
    return user
