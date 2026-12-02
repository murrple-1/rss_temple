from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase
from rest_framework import serializers
from rest_framework.test import APITestCase

from api import pg_ts_config
from api.models import User
from api.serializers import LocaleSerializer
from api.tests.utils import disable_silk, disable_throttling


class PgTsConfigTestCase(SimpleTestCase):
    def setUp(self):
        super().setUp()

        # the module caches what it loads, so restore it after each test
        self._old_loaded = pg_ts_config._loaded
        self._old_lang_to_ts_config = pg_ts_config._lang_to_ts_config

    def tearDown(self):
        super().tearDown()

        pg_ts_config._loaded = self._old_loaded
        pg_ts_config._lang_to_ts_config = self._old_lang_to_ts_config

    def _mock_postgres_connection(self, cfgnames: list[str]) -> MagicMock:
        connection = MagicMock()
        connection.vendor = "postgresql"
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.__iter__.return_value = iter([(cfgname,) for cfgname in cfgnames])
        return connection

    def test_non_postgres_is_always_english(self):
        pg_ts_config._loaded = False

        connection = MagicMock()
        connection.vendor = "sqlite"
        with patch("django.db.connection", connection):
            for locale in ("en-US", "fr", "xx-YY", "a-b-c"):
                with self.subTest(locale=locale):
                    self.assertEqual(
                        pg_ts_config.locale_to_ts_config(locale), "english"
                    )

        connection.cursor.assert_not_called()

    def test_postgres_loads_only_known_configs(self):
        pg_ts_config._loaded = False

        connection = self._mock_postgres_connection(
            ["simple", "english", "french", "german", "my_custom_config"]
        )
        with patch("django.db.connection", connection):
            self.assertEqual(pg_ts_config.locale_to_ts_config("en-US"), "english")

        self.assertEqual(
            pg_ts_config._lang_to_ts_config,
            {"en": "english", "fr": "french", "de": "german"},
        )

        # loaded once, then cached
        with patch("django.db.connection", connection):
            pg_ts_config.locale_to_ts_config("fr")
        connection.cursor.assert_called_once()

    def test_locale_parsing(self):
        pg_ts_config._loaded = True
        pg_ts_config._lang_to_ts_config = {"en": "english", "fr": "french"}

        for locale, expected in (
            ("en", "english"),
            ("en-US", "english"),
            ("EN-us", "english"),
            ("fr-CA", "french"),
        ):
            with self.subTest(locale=locale):
                self.assertEqual(pg_ts_config.locale_to_ts_config(locale), expected)

        with self.assertRaises(KeyError):
            pg_ts_config.locale_to_ts_config("de-DE")

        with self.assertRaises(ValueError):
            pg_ts_config.locale_to_ts_config("en-US-x")

    def test_locale_serializer(self):
        pg_ts_config._loaded = True
        pg_ts_config._lang_to_ts_config = {"en": "english", "fr": "french"}

        serializer = LocaleSerializer(data={})
        serializer.is_valid(raise_exception=True)
        self.assertEqual(serializer.get_ts_config(), "english")

        serializer = LocaleSerializer(data={"locale": "fr-FR"})
        serializer.is_valid(raise_exception=True)
        self.assertEqual(serializer.get_ts_config(), "french")

        serializer = LocaleSerializer(data={"locale": "de-DE"})
        serializer.is_valid(raise_exception=True)
        with self.assertRaisesRegex(serializers.ValidationError, "not available"):
            serializer.get_ts_config()

        serializer = LocaleSerializer(data={"locale": "en-US-x"})
        serializer.is_valid(raise_exception=True)
        with self.assertRaisesRegex(serializers.ValidationError, "malformed"):
            serializer.get_ts_config()


@disable_silk()
@disable_throttling()
class LocaleViewTestCase(APITestCase):
    def setUp(self):
        super().setUp()

        self._old_loaded = pg_ts_config._loaded
        self._old_lang_to_ts_config = pg_ts_config._lang_to_ts_config

        # as if on PostgreSQL
        pg_ts_config._loaded = True
        pg_ts_config._lang_to_ts_config = {"en": "english"}

        self.client.force_authenticate(
            user=User.objects.create_user("test@test.com", None)
        )

    def tearDown(self):
        super().tearDown()

        pg_ts_config._loaded = self._old_loaded
        pg_ts_config._lang_to_ts_config = self._old_lang_to_ts_config

    def test_bad_locale_is_client_error(self):
        for locale in ("de-DE", "en-US-x"):
            for url in ("/api/feeds/query", "/api/feedentries/query"):
                with self.subTest(locale=locale, url=url):
                    response = self.client.post(url, {"locale": locale})
                    self.assertEqual(response.status_code, 400, response.content)
