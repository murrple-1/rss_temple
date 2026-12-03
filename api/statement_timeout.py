"""Per-request SQL statement timeouts for expensive, user-shaped queries.

The `*/query` endpoints let clients build arbitrary search and sort
expressions, so some requests can produce SQL that runs for a very long time.
`statement_timeout` makes PostgreSQL cancel any single statement that runs
longer than the given limit, and turns the cancellation into an HTTP 504.

The limit is applied with `set_config(..., is_local => true)` (the function
form of `SET LOCAL`) inside a transaction, so it only lasts until that
transaction ends and never leaks onto a reused connection, the scheduler, the
Dramatiq worker or management commands.

On other databases (SQLite in tests and local dev) this is a no-op.
"""

import functools
from contextlib import contextmanager
from typing import Callable, Generator, ParamSpec, TypeVar

from django.conf import settings
from django.db import DEFAULT_DB_ALIAS, OperationalError, connections, transaction
from psycopg import errors as pg_errors

from api.exceptions import GatewayTimeout

_P = ParamSpec("_P")
_R = TypeVar("_R")


class QueryTimeout(GatewayTimeout):
    default_detail = "The query took too long to run. Try a narrower search."
    default_code = "query_timeout"


def is_statement_timeout_error(e: BaseException) -> bool:
    return isinstance(e, OperationalError) and isinstance(
        e.__cause__, pg_errors.QueryCanceled
    )


@contextmanager
def statement_timeout(
    timeout_ms: int, using: str = DEFAULT_DB_ALIAS
) -> Generator[None, None, None]:
    """Cancel any statement in the block that runs longer than `timeout_ms`.

    Raises `QueryTimeout` (HTTP 504) when PostgreSQL cancels a statement.
    `timeout_ms <= 0` disables the limit.
    """
    connection = connections[using]
    if timeout_ms <= 0 or connection.vendor != "postgresql":
        yield
        return

    try:
        with transaction.atomic(using=using):
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT set_config('statement_timeout', %s, true)",
                    [f"{int(timeout_ms)}ms"],
                )
            yield
    except OperationalError as e:
        if is_statement_timeout_error(e):
            raise QueryTimeout() from e
        raise


def query_statement_timeout(view_method: Callable[_P, _R]) -> Callable[_P, _R]:
    """Decorate a view method with `settings.QUERY_STATEMENT_TIMEOUT_MS`."""

    @functools.wraps(view_method)
    def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        with statement_timeout(settings.QUERY_STATEMENT_TIMEOUT_MS):
            return view_method(*args, **kwargs)

    return wrapper
