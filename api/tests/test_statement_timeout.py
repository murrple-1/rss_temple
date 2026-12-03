import logging
from contextlib import contextmanager
from typing import ClassVar
from unittest import mock, skipIf, skipUnless

from django.db import OperationalError, connection
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from psycopg import errors as pg_errors
from rest_framework.test import APITestCase

from api.models import User
from api.statement_timeout import (
    QueryTimeout,
    is_statement_timeout_error,
    statement_timeout,
)
from api.tests.utils import disable_silk, disable_throttling


def _query_canceled_error() -> OperationalError:
    e = OperationalError("canceling statement due to statement timeout")
    e.__cause__ = pg_errors.QueryCanceled(
        "canceling statement due to statement timeout"
    )
    return e


class IsStatementTimeoutErrorTestCase(SimpleTestCase):
    def test_query_canceled(self):
        self.assertTrue(is_statement_timeout_error(_query_canceled_error()))

    def test_other_operational_error(self):
        e = OperationalError("connection refused")
        e.__cause__ = pg_errors.ConnectionException("connection refused")
        self.assertFalse(is_statement_timeout_error(e))
        self.assertFalse(is_statement_timeout_error(OperationalError("no cause")))

    def test_not_operational_error(self):
        self.assertFalse(is_statement_timeout_error(ValueError("nope")))


class StatementTimeoutMockedPostgresTestCase(TestCase):
    """Exercise the PostgreSQL branch on SQLite by faking the vendor and cursor."""

    @contextmanager
    def _fake_postgres(self):
        cursor = mock.MagicMock()
        with (
            mock.patch.object(connection, "vendor", "postgresql"),
            mock.patch.object(connection, "cursor", return_value=cursor),
        ):
            yield cursor.__enter__.return_value

    def test_sets_local_timeout(self):
        with self._fake_postgres() as cursor:
            with statement_timeout(1500):
                pass

        # the other calls are `transaction.atomic()`'s savepoint statements,
        # because the test itself runs inside a transaction
        cursor.execute.assert_any_call(
            "SELECT set_config('statement_timeout', %s, true)", ["1500ms"]
        )

    def test_disabled(self):
        for timeout_ms in (0, -1):
            with self.subTest(timeout_ms=timeout_ms):
                with self._fake_postgres() as cursor:
                    with statement_timeout(timeout_ms):
                        pass

                cursor.execute.assert_not_called()

    def test_query_canceled_becomes_query_timeout(self):
        with self._fake_postgres():
            with self.assertRaises(QueryTimeout) as cm:
                with statement_timeout(1000):
                    raise _query_canceled_error()

        self.assertEqual(cm.exception.status_code, 504)
        self.assertIsInstance(cm.exception.__cause__, OperationalError)

    def test_other_operational_error_propagates(self):
        with self._fake_postgres():
            with self.assertRaises(OperationalError) as cm:
                with statement_timeout(1000):
                    raise OperationalError("connection refused")

        self.assertNotIsInstance(cm.exception, QueryTimeout)


@skipIf(connection.vendor == "postgresql", "SQLite-only behaviour")
class StatementTimeoutNonPostgresTestCase(TestCase):
    def test_noop(self):
        with mock.patch.object(connection, "cursor") as cursor:
            with statement_timeout(1000):
                pass

        cursor.assert_not_called()


@skipUnless(connection.vendor == "postgresql", "needs PostgreSQL")
class StatementTimeoutPostgresTestCase(TransactionTestCase):  # pragma: no cover
    def _show_statement_timeout(self) -> str:
        with connection.cursor() as cursor:
            cursor.execute("SHOW statement_timeout")
            return cursor.fetchone()[0]

    def test_cancels_slow_statement(self):
        with self.assertRaises(QueryTimeout):
            with statement_timeout(100):
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_sleep(5)")

    def test_fast_statement_succeeds(self):
        with statement_timeout(5000):
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                self.assertEqual(cursor.fetchone()[0], 1)

    def test_does_not_leak_past_block(self):
        before = self._show_statement_timeout()

        with statement_timeout(1234):
            self.assertEqual(self._show_statement_timeout(), "1234ms")

        self.assertEqual(self._show_statement_timeout(), before)

        with self.assertRaises(QueryTimeout):
            with statement_timeout(100):
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_sleep(5)")

        self.assertEqual(self._show_statement_timeout(), before)


@disable_silk()
@disable_throttling()
class QueryEndpointsStatementTimeoutTestCase(APITestCase):
    user: ClassVar[User]

    _ENDPOINTS = (
        "/api/feeds/query",
        "/api/feedentries/query",
        "/api/feedentries/query/stable/create",
        "/api/feedentries/query/stable",
        "/api/usercategories/query",
    )

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.user = User.objects.create_user("test@test.com", None)

    def setUp(self):
        super().setUp()

        self.client.force_authenticate(user=QueryEndpointsStatementTimeoutTestCase.user)

    def test_returns_504_on_timeout(self):
        @contextmanager
        def timing_out(timeout_ms: int):
            raise QueryTimeout()
            yield  # pragma: no cover

        old_level = logging.getLogger("django").getEffectiveLevel()
        logging.getLogger("django").setLevel(logging.CRITICAL)
        try:
            with mock.patch(
                "api.statement_timeout.statement_timeout", side_effect=timing_out
            ):
                for url in self._ENDPOINTS:
                    with self.subTest(url=url):
                        response = self.client.post(url, {})
                        self.assertEqual(response.status_code, 504, response.content)
                        self.assertIn("took too long", response.json()["detail"])
        finally:
            logging.getLogger("django").setLevel(old_level)

    def test_uses_setting(self):
        with (
            self.settings(QUERY_STATEMENT_TIMEOUT_MS=4321),
            mock.patch(
                "api.statement_timeout.statement_timeout",
                wraps=statement_timeout,
            ) as wrapped,
        ):
            response = self.client.post("/api/usercategories/query", {})
            self.assertEqual(response.status_code, 200, response.content)

        wrapped.assert_called_once_with(4321)
