"""The connection to PostgreSQL.

Routes ask for a database session like this:

    from app.database import DbSession

    @router.get("/companies")
    def list_companies(db: DbSession):
        return db.scalars(select(Company)).all()
"""

from typing import Annotated

from fastapi import Depends
from sqlalchemy import URL, create_engine, make_url
from sqlalchemy.orm import Session

from app.config import settings


def make_database_url(url: str) -> URL:
    """Turn DATABASE_URL into a URL that uses psycopg, the driver we installed.

    Supabase gives addresses starting with "postgresql://". On its own, that makes
    SQLAlchemy look for an older driver (psycopg2), which isn't installed.
    """
    return make_url(url).set(drivername="postgresql+psycopg")


# The engine manages connections to the database. Creating it doesn't connect yet:
# it connects the first time a query runs.
engine = create_engine(
    make_database_url(settings.database_url),
    # Check that a saved connection still works before using it. Hosted databases
    # close connections that sit unused for a while.
    pool_pre_ping=True,
)


def get_db():
    """Give a route its own database session, and close it when the request ends.

    `yield` hands the session to the route. After the route finishes, the code
    continues and the `with` block closes the session. Changes are only saved
    if the route calls `db.commit()`.
    """
    with Session(engine) as session:
        yield session


# Use this as a route parameter's type to get a session: `db: DbSession`.
DbSession = Annotated[Session, Depends(get_db)]
