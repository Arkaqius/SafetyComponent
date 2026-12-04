"""Run application-only migrations through an explicit supplied connection."""

import os

from alembic import context
from sqlalchemy.engine import Connection

from workflow_platform.persistence.models import metadata
from workflow_platform.persistence.session import create_engine


def _migrate(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise ValueError("Application migrations require PostgreSQL")
    context.configure(connection=connection, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations() -> None:
    """Reuse a caller transaction or open the explicitly configured application DB.

    @relation(F005-SW-020, scope=function, role=Implementation)
    """
    supplied = context.config.attributes.get("connection")
    if supplied is not None:
        if not isinstance(supplied, Connection):
            raise ValueError("Migration connection is invalid")
        _migrate(supplied)
        return
    # A CLI process receives the same operator environment as application startup.
    url = os.environ.get("ORCHESTRATOR_DATABASE_URL")
    if not url:
        raise ValueError("ORCHESTRATOR_DATABASE_URL is required for migrations")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            _migrate(connection)
    finally:
        engine.dispose()


run_migrations()
