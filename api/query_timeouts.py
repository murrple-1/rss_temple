"""Per-request SQL time limits for expensive, user-shaped queries.

The `*/query` endpoints let clients build arbitrary search and sort
expressions, so some requests can produce SQL that runs for a very long time.
`query_timeouts` sets two PostgreSQL limits for the duration of a request:

- `statement_timeout` cancels any single statement that runs too long.
- `transaction_timeout` (PostgreSQL 17 and later) ends the transaction, and
  the connection with it, when the request's SQL as a whole runs too long. The
  timer starts when the limit is set, at the start of the block. It runs while
  the request does non-SQL work too, but that work is only interrupted at its
  next SQL statement.

Either one turns into an HTTP 504.

Both are set with `set_config(..., is_local => true)` (the function form of
`SET LOCAL`) inside a transaction, so they only last until that transaction
ends and never leak onto a reused connection, the scheduler, the Dramatiq
worker or management commands. If the block runs inside an outer transaction,
they last until the outer transaction ends.

On other databases (SQLite in tests and local dev) this is a no-op.
"""

import functools
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import ParamSpec, TypeVar

from django.conf import settings
from django.db import DEFAULT_DB_ALIAS, DatabaseError, connections, transaction
from psycopg import errors as pg_errors

from api.exceptions import GatewayTimeout

_P = ParamSpec("_P")
_R = TypeVar("_R")

# `transaction_timeout` was added in PostgreSQL 17
_TRANSACTION_TIMEOUT_MIN_PG_VERSION = 170000


class QueryTimeout(GatewayTimeout):
    default_detail = "The query took too long to run. Try a narrower search."
    default_code = "query_timeout"


def is_query_timeout_error(e: BaseException) -> bool:
    return isinstance(e, DatabaseError) and isinstance(
        e.__cause__, (pg_errors.QueryCanceled, pg_errors.TransactionTimeout)
    )


@contextmanager
def query_timeouts(
    statement_timeout_ms: int,
    transaction_timeout_ms: int = 0,
    using: str = DEFAULT_DB_ALIAS,
) -> Generator[None, None, None]:
    """Limit how long the SQL in the block may run.

    Raises `QueryTimeout` (HTTP 504) when PostgreSQL cancels a statement or
    ends the transaction. A limit `<= 0` is disabled.
    `transaction_timeout_ms` is ignored before PostgreSQL 17.
    """
    connection = connections[using]
    if connection.vendor != "postgresql":
        yield
        return

    limits: list[tuple[str, int]] = []
    if statement_timeout_ms > 0:
        limits.append(("statement_timeout", statement_timeout_ms))
    if (
        transaction_timeout_ms > 0
        and connection.pg_version >= _TRANSACTION_TIMEOUT_MIN_PG_VERSION
    ):
        limits.append(("transaction_timeout", transaction_timeout_ms))

    if not limits:
        yield
        return

    try:
        with transaction.atomic(using=using):
            with connection.cursor() as cursor:
                for name, timeout_ms in limits:
                    cursor.execute(
                        "SELECT set_config(%s, %s, true)",
                        [name, f"{int(timeout_ms)}ms"],
                    )
            yield
    except DatabaseError as e:
        if is_query_timeout_error(e):
            raise QueryTimeout() from e
        raise


def query_endpoint_timeouts(view_method: Callable[_P, _R]) -> Callable[_P, _R]:
    """Decorate a view method with the `QUERY_*_TIMEOUT_MS` settings."""

    @functools.wraps(view_method)
    def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        with query_timeouts(
            settings.QUERY_STATEMENT_TIMEOUT_MS,
            settings.QUERY_TRANSACTION_TIMEOUT_MS,
        ):
            return view_method(*args, **kwargs)

    return wrapper
