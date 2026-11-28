"""Alembic runs this file for every migration command, such as `alembic upgrade head`.

It connects to the same database as the API (DATABASE_URL) and tells Alembic
which tables our models describe, so `--autogenerate` can compare the two.
"""

from logging.config import fileConfig

from alembic import context

from app.database import engine
from app.models import Base

# Set up logging from alembic.ini, so you see what Alembic is doing.
# disable_existing_loggers=False keeps other loggers (for example the tests') working.
if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

# The tables our models describe.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: print the SQL instead of running it."""
    context.configure(
        url=engine.url,
        target_metadata=target_metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to the database and run the migrations."""
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
