from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from api_dramatiq.middleware import DbConnectionsMiddleware


class DbConnectionsMiddlewareTestCase(SimpleTestCase):
    def test_closes_old_connections_around_each_message(self):
        middleware = DbConnectionsMiddleware()
        broker = MagicMock()
        message = MagicMock()

        for hook in (
            lambda: middleware.before_process_message(broker, message),
            lambda: middleware.after_process_message(broker, message, result=None),
            lambda: middleware.after_process_message(
                broker, message, exception=RuntimeError()
            ),
            lambda: middleware.after_skip_message(broker, message),
        ):
            with (
                self.subTest(hook=hook),
                patch("django.db.close_old_connections") as close_old_connections,
            ):
                hook()
                close_old_connections.assert_called_once_with()

    def test_closes_all_connections_on_thread_shutdown(self):
        middleware = DbConnectionsMiddleware()

        with patch("django.db.connections") as connections:
            middleware.before_worker_thread_shutdown(MagicMock(), MagicMock())

        connections.close_all.assert_called_once_with()

    def test_broker_uses_middleware(self):
        from api_dramatiq.broker import broker

        self.assertTrue(
            any(isinstance(m, DbConnectionsMiddleware) for m in broker.middleware)
        )
