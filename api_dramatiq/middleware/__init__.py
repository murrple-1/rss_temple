from typing import Any

from dramatiq.broker import Broker
from dramatiq.message import Message
from dramatiq.middleware import Middleware


class DbConnectionsMiddleware(Middleware):
    """Close Django database connections around each message, as Django does around each request.

    Django keeps one connection per thread. Without this, every Dramatiq worker thread keeps its connection open
    after its first message, and a worker with many threads can use all of PostgreSQL's `max_connections`.

    `close_old_connections()` respects `CONN_MAX_AGE` and drops unusable connections. All hooks run in the worker
    thread that owns the connections.

    `django.db` is imported in each hook, not at module level, because this module is loaded before
    `django.setup()` runs.
    """

    def before_process_message(self, broker: Broker, message: Message) -> None:
        from django.db import close_old_connections

        close_old_connections()

    def after_process_message(
        self,
        broker: Broker,
        message: Message,
        *,
        result: Any = None,
        exception: BaseException | None = None,
    ) -> None:
        from django.db import close_old_connections

        close_old_connections()

    after_skip_message = after_process_message

    def before_worker_thread_shutdown(self, broker: Broker, thread: Any) -> None:
        from django.db import connections

        connections.close_all()
