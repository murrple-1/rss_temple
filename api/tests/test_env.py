import os
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from rss_temple.env import env_bool

_NAME = "APP_TEST_ENV_BOOL"


class EnvBoolTestCase(SimpleTestCase):
    def test_unset(self):
        with patch.dict(os.environ):
            os.environ.pop(_NAME, None)
            self.assertIs(env_bool(_NAME, True), True)
            self.assertIs(env_bool(_NAME, False), False)

    def test_valid(self):
        for value, expected in (
            ("true", True),
            ("True", True),
            ("TRUE", True),
            (" true ", True),
            ("false", False),
            ("False", False),
            ("false\n", False),
        ):
            with self.subTest(value=value), patch.dict(os.environ, {_NAME: value}):
                self.assertIs(env_bool(_NAME, not expected), expected)

    def test_invalid(self):
        for value in ("", "1", "0", "yes", "no", "on", "off", "ture", "truefalse"):
            with self.subTest(value=value), patch.dict(os.environ, {_NAME: value}):
                for default in (True, False):
                    with self.assertRaisesMessage(ImproperlyConfigured, _NAME):
                        env_bool(_NAME, default)
