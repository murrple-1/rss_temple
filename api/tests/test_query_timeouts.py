import logging
import time
from contextlib import contextmanager
from typing import ClassVar
from unittest import mock, skipIf, skipUnless

from django.core.cache import caches
from django.db import InternalError, OperationalError, connection
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from psycopg import errors as pg_errors
from rest_framework.test import APITestCase

from api.models import User
from api.query_timeouts import QueryTimeout, is_query_timeout_error, query_timeouts
from api.tests.utils import disable_silk, disable_throttling
from api.throttling import QueryRateThrottle


def _query_canceled_error() -> OperationalError:
    e = OperationalError("canceling statement due to statement timeout")
    e.__cause__ = pg_errors.QueryCanceled(
        "canceling statement due to statement timeout"
    )
    return e


def _transaction_timeout_error() -> InternalError:
    e = InternalError("terminating connection due to transaction timeout")
    e.__cause__ = pg_errors.TransactionTimeout(
        "terminating connection due to transaction timeout"
    )
    return e


def _set_config_calls(cursor: mock.MagicMock) -> list[tuple[str, str]]:
    # `transaction.atomic()` also runs savepoint statements on the mocked
    # cursor, because the test itself runs inside a transaction
    return [
        tuple(c.args[1])
        for c in cursor.execute.call_args_list
        if c.args[0] == "SELECT set_config(%s, %s, true)"
    ]


class IsQueryTimeoutErrorTestCase(SimpleTestCase):
    def test_query_canceled(self):
        self.assertTrue(is_query_timeout_error(_query_canceled_error()))

    def test_transaction_timeout(self):
        self.assertTrue(is_query_timeout_error(_transaction_timeout_error()))

    def test_other_database_error(self):
        e = OperationalError("connection refused")
        e.__cause__ = pg_errors.ConnectionException("connection refused")
        self.assertFalse(is_query_timeout_error(e))
        self.assertFalse(is_query_timeout_error(OperationalError("no cause")))

    def test_not_database_error(self):
        self.assertFalse(is_query_timeout_error(ValueError("nope")))


class QueryTimeoutsMockedPostgresTestCase(TestCase):
    """Exercise the PostgreSQL branch on SQLite by faking the vendor and cursor."""

    @contextmanager
    def _fake_postgres(self, pg_version: int = 180000):
        cursor = mock.MagicMock()
        with (
            mock.patch.object(connection, "vendor", "postgresql"),
            mock.patch.object(connection, "pg_version", pg_version, create=True),
            mock.patch.object(connection, "cursor", return_value=cursor),
        ):
            yield cursor.__enter__.return_value

    def test_sets_both_limits(self):
        with self._fake_postgres() as cursor:
            with query_timeouts(1500, 4000):
                pass

        self.assertEqual(
            _set_config_calls(cursor),
            [("statement_timeout", "1500ms"), ("transaction_timeout", "4000ms")],
        )

    def test_no_transaction_timeout_before_postgres_17(self):
        with self._fake_postgres(pg_version=160004) as cursor:
            with query_timeouts(1500, 4000):
                pass

        self.assertEqual(_set_config_calls(cursor), [("statement_timeout", "1500ms")])

    def test_each_limit_can_be_disabled(self):
        for statement_ms, transaction_ms, expected in (
            (0, 4000, [("transaction_timeout", "4000ms")]),
            (1500, 0, [("statement_timeout", "1500ms")]),
            (-1, -1, []),
        ):
            with self.subTest(statement_ms=statement_ms, transaction_ms=transaction_ms):
                with self._fake_postgres() as cursor:
                    with query_timeouts(statement_ms, transaction_ms):
                        pass

                self.assertEqual(_set_config_calls(cursor), expected)
                if not expected:
                    cursor.execute.assert_not_called()

    def test_timeouts_become_query_timeout(self):
        for error_fn in (_query_canceled_error, _transaction_timeout_error):
            with self.subTest(error=error_fn.__name__):
                with self._fake_postgres():
                    with self.assertRaises(QueryTimeout) as cm:
                        with query_timeouts(1000, 2000):
                            raise error_fn()

                self.assertEqual(cm.exception.status_code, 504)

    def test_other_database_error_propagates(self):
        with self._fake_postgres():
            with self.assertRaises(OperationalError) as cm:
                with query_timeouts(1000, 2000):
                    raise OperationalError("connection refused")

        self.assertNotIsInstance(cm.exception, QueryTimeout)


@skipIf(connection.vendor == "postgresql", "SQLite-only behaviour")
class QueryTimeoutsNonPostgresTestCase(TestCase):
    def test_noop(self):
        with mock.patch.object(connection, "cursor") as cursor:
            with query_timeouts(1000, 2000):
                pass

        cursor.assert_not_called()


@skipUnless(connection.vendor == "postgresql", "needs PostgreSQL")
class QueryTimeoutsPostgresTestCase(TransactionTestCase):  # pragma: no cover
    def _show(self, name: str) -> str:
        with connection.cursor() as cursor:
            cursor.execute(f"SHOW {name}")
            return cursor.fetchone()[0]

    def _select_one(self) -> int:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone()[0]

    def test_statement_timeout_cancels_slow_statement(self):
        with self.assertRaises(QueryTimeout):
            with query_timeouts(100):
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_sleep(5)")

        # the connection is still usable
        self.assertEqual(self._select_one(), 1)

    @skipUnless(
        connection.vendor == "postgresql" and connection.pg_version >= 170000,
        "needs PostgreSQL 17",
    )
    def test_transaction_timeout_caps_several_fast_statements(self):
        # each statement is well under the statement limit, but together they
        # run past the transaction limit
        with self.assertRaises(QueryTimeout):
            with query_timeouts(1000, 500):
                with connection.cursor() as cursor:
                    for _ in range(10):
                        cursor.execute("SELECT pg_sleep(0.2)")

        # PostgreSQL closed the connection; Django opens a new one
        self.assertEqual(self._select_one(), 1)

    @skipUnless(
        connection.vendor == "postgresql" and connection.pg_version >= 170000,
        "needs PostgreSQL 17",
    )
    def test_transaction_timeout_after_non_sql_work(self):
        with self.assertRaises(QueryTimeout):
            with query_timeouts(1000, 300):
                time.sleep(0.6)
                self._select_one()

        self.assertEqual(self._select_one(), 1)

    def test_fast_statements_succeed(self):
        with query_timeouts(5000, 5000):
            self.assertEqual(self._select_one(), 1)

    def test_does_not_leak_past_block(self):
        before = self._show("statement_timeout")

        with query_timeouts(1234):
            self.assertEqual(self._show("statement_timeout"), "1234ms")

        self.assertEqual(self._show("statement_timeout"), before)

        with self.assertRaises(QueryTimeout):
            with query_timeouts(100):
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_sleep(5)")

        self.assertEqual(self._show("statement_timeout"), before)

    @skipUnless(
        connection.vendor == "postgresql" and connection.pg_version >= 170000,
        "needs PostgreSQL 17",
    )
    def test_transaction_timeout_does_not_leak_past_block(self):
        before = self._show("transaction_timeout")

        with query_timeouts(0, 4321):
            self.assertEqual(self._show("transaction_timeout"), "4321ms")

        self.assertEqual(self._show("transaction_timeout"), before)


class _QueryEndpointsTestCase(APITestCase):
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

        self.client.force_authenticate(user=self.user)

    @contextmanager
    def _quiet_django_logger(self):
        old_level = logging.getLogger("django").getEffectiveLevel()
        logging.getLogger("django").setLevel(logging.CRITICAL)
        try:
            yield
        finally:
            logging.getLogger("django").setLevel(old_level)


@disable_silk()
@disable_throttling()
class QueryEndpointsTimeoutTestCase(_QueryEndpointsTestCase):
    def test_returns_504_on_timeout(self):
        @contextmanager
        def timing_out(*args, **kwargs):
            raise QueryTimeout()
            yield  # pragma: no cover

        with (
            self._quiet_django_logger(),
            mock.patch("api.query_timeouts.query_timeouts", side_effect=timing_out),
        ):
            for url in self._ENDPOINTS:
                with self.subTest(url=url):
                    response = self.client.post(url, {})
                    self.assertEqual(response.status_code, 504, response.content)
                    self.assertIn("took too long", response.json()["detail"])

    def test_uses_settings(self):
        with (
            self.settings(
                QUERY_STATEMENT_TIMEOUT_MS=4321, QUERY_TRANSACTION_TIMEOUT_MS=8765
            ),
            mock.patch(
                "api.query_timeouts.query_timeouts", wraps=query_timeouts
            ) as wrapped,
        ):
            response = self.client.post("/api/usercategories/query", {})
            self.assertEqual(response.status_code, 200, response.content)

        wrapped.assert_called_once_with(4321, 8765)


@disable_silk()
class QueryEndpointsThrottleTestCase(_QueryEndpointsTestCase):
    def setUp(self):
        super().setUp()

        caches["throttle"].clear()

    def tearDown(self):
        super().tearDown()

        caches["throttle"].clear()

    def test_query_endpoints_share_query_rate(self):
        throttled = (
            "/api/feeds/query",
            "/api/feedentries/query",
            "/api/feedentries/query/stable/create",
            "/api/usercategories/query",
        )
        with (
            self._quiet_django_logger(),
            mock.patch.object(
                QueryRateThrottle,
                "THROTTLE_RATES",
                {"query": f"{len(throttled)}/minute", "user": "1000/minute"},
            ),
        ):
            for url in throttled:
                with self.subTest(url=url):
                    response = self.client.post(url, {})
                    self.assertNotEqual(response.status_code, 429, response.content)

            # the limit is shared across the endpoints, so all of them are now
            # throttled
            for url in throttled:
                with self.subTest(url=url, throttled=True):
                    response = self.client.post(url, {})
                    self.assertEqual(response.status_code, 429, response.content)

            # the stable-query paging endpoint is cheap, and the web app calls
            # it while scrolling, so it is not in the "query" scope
            response = self.client.post(
                "/api/feedentries/query/stable", {"token": "feedentry-0"}
            )
            self.assertNotEqual(response.status_code, 429, response.content)
