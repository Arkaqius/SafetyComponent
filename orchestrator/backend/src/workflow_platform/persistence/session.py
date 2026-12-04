"""Open explicit PostgreSQL application connections and atomic transaction scopes."""

from collections.abc import Iterator
from contextlib import contextmanager

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine, make_url


def create_engine(database_url: str) -> Engine:
    """Use psycopg for PostgreSQL, without implicit fallback or SQL parameter logging.

    @relation(F005-SW-020, scope=function, role=Implementation)
    """
    try:
        url = make_url(database_url)
        if url.drivername not in {"postgresql", "postgresql+psycopg"}:
            raise ValueError("PostgreSQL application URL required")
    except Exception:
        raise ValueError("Invalid PostgreSQL application configuration") from None
    return sa.create_engine(
        url.set(drivername="postgresql+psycopg"), echo=False,
        hide_parameters=True, pool_pre_ping=True,
        connect_args={"connect_timeout": 10},
    )


@contextmanager
def transaction(engine: Engine) -> Iterator[Connection]:
    """Commit all changes together, rolling back every mutation on failure.

    @relation(F005-SW-011, scope=function, role=Implementation)
    @relation(F005-SW-013, scope=function, role=Implementation)
    """
    if engine.dialect.name != "postgresql":
        raise ValueError("Application persistence requires PostgreSQL")
    with engine.begin() as connection:
        yield connection
