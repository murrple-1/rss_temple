import base64
import datetime
import json
import logging
import re
from typing import ClassVar
from unittest.mock import patch

import altcha
from allauth.account.models import EmailAddress, EmailConfirmationHMAC
from django.conf import settings
from django.core import mail
from django.core.cache import caches
from django.test import override_settings
from rest_framework.test import APITestCase

from api.models import User
from api.tests.utils import (
    FAST_ALTCHA_SETTINGS,
    debug_print_last_email,
    disable_silk,
    disable_throttling,
    solved_altcha,
)

from api.throttling import RegistrationRateThrottle, UserRateThrottle


@disable_silk()
@disable_throttling()
@override_settings(**FAST_ALTCHA_SETTINGS)
class RegistrationTestCase(APITestCase):
    old_django_logger_level: ClassVar[int]

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.old_django_logger_level = logging.getLogger("django").getEffectiveLevel()

        logging.getLogger("django").setLevel(logging.CRITICAL)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()

        logging.getLogger("django").setLevel(cls.old_django_logger_level)

    def test_RegisterView_post(self):
        initial_outbox_count = len(getattr(mail, "outbox", []))

        response = self.client.post(
            "/api/registration",
            {
                "email": "test@test.com",
                "password": "aC0mplic?tedTestPassword",
                "altcha": solved_altcha(),
            },
        )
        self.assertEqual(response.status_code, 201, response.content)

        json_ = response.json()

        self.assertIs(type(json_), dict)
        self.assertIn("detail", json_)
        self.assertIsInstance(json_["detail"], str)

        self.assertGreater(len(getattr(mail, "outbox")), initial_outbox_count)
        debug_print_last_email()

    def test_RegisterView_post_weak_password(self):
        response = self.client.post(
            "/api/registration",
            {
                "email": "test@test.com",
                "password": "password",
                "altcha": solved_altcha(),
            },
        )
        self.assertEqual(response.status_code, 422, response.content)

        json_ = response.json()
        self.assertIs(type(json_), dict)
        self.assertIs(type(json_["password"]), list)
        self.assertGreater(len(json_["password"]), 1)
        for message in json_["password"]:
            self.assertIs(type(message), str)

    def _post_rejected_password(self, email: str, password: str) -> list[str]:
        response = self.client.post(
            "/api/registration",
            {
                "email": email,
                "password": password,
                "altcha": solved_altcha(),
            },
        )
        self.assertEqual(response.status_code, 422, response.content)
        self.assertFalse(User.objects.filter(email=email).exists())

        return response.json()["password"]

    def test_RegisterView_post_common_password(self):
        # fails only the common-password rule
        self.assertEqual(
            self._post_rejected_password("test@test.com", "Password1!"),
            ["This password is too common."],
        )

    def test_RegisterView_post_password_similar_to_email(self):
        # fails only the email-similarity rule
        self.assertEqual(
            self._post_rejected_password("johnsmith1@test.com", "Johnsmith1@test.com"),
            ["The password is too similar to the email."],
        )

    def test_RegisterView_post_password_no_special_character(self):
        self.assertEqual(
            self._post_rejected_password("test@test.com", "aC0mplicatedTestPassword"),
            ["This password must contain at least 1 special character (!@#$%^&?)."],
        )

    def _post(self, altcha_: str | None, email: str = "test@test.com"):
        data = {"email": email, "password": "aC0mplic?tedTestPassword"}
        if altcha_ is not None:
            data["altcha"] = altcha_
        return self.client.post("/api/registration", data)

    def _assert_altcha_rejected(self, response):
        self.assertEqual(response.status_code, 422, response.content)
        self.assertEqual(response.json(), {"altcha": "invalid"})
        self.assertFalse(User.objects.filter(email="test@test.com").exists())

    def test_RegistrationChallengeView_get(self):
        response = self.client.get("/api/registration/challenge")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

        challenge = altcha.Challenge.from_dict(response.json()["challenge"])
        solution = altcha.solve_challenge(challenge)
        assert solution is not None

        response = self._post(altcha.Payload(challenge, solution).to_base64())
        self.assertEqual(response.status_code, 201, response.content)

    def test_RegistrationChallengeView_get_disabled(self):
        with self.settings(ALTCHA_ENABLED=False):
            response = self.client.get("/api/registration/challenge")
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json(), {"challenge": None})

            response = self._post(None)
            self.assertEqual(response.status_code, 201, response.content)

    def test_RegisterView_post_malformed_altcha(self):
        def _encode(obj: object) -> str:
            return base64.b64encode(json.dumps(obj).encode()).decode()

        payload = json.loads(base64.b64decode(solved_altcha()))

        for altcha_ in (
            None,
            "",
            "not base64!",
            _encode([]),
            _encode({}),
            _encode({"challenge": "a", "solution": "b"}),
            _encode({**payload, "challenge": {"parameters": []}}),
            _encode({**payload, "solution": {"counter": "1", "derivedKey": 1}}),
            _encode({**payload, "padding": "a" * 5000}),
        ):
            with self.subTest(altcha=altcha_):
                self._assert_altcha_rejected(self._post(altcha_))

    def test_RegisterView_post_wrong_altcha(self):
        payload = altcha.Payload.from_base64(solved_altcha())
        payload.solution.counter += 1
        self._assert_altcha_rejected(self._post(payload.to_base64()))

    def test_RegisterView_post_tampered_altcha(self):
        # an easier challenge than the one the server signed
        payload = altcha.Payload.from_base64(solved_altcha())
        payload.challenge.parameters.key_prefix = ""
        self._assert_altcha_rejected(self._post(payload.to_base64()))

        # signed by someone else
        challenge = altcha.create_challenge(
            "PBKDF2/SHA-256", 1, counter=1, hmac_secret="other"
        )
        solution = altcha.solve_challenge(challenge)
        assert solution is not None
        self._assert_altcha_rejected(
            self._post(altcha.Payload(challenge, solution).to_base64())
        )

    def test_RegisterView_post_float_parameter_altcha(self):
        # `5000` and `5000.0` are signed alike, so the signature still matches,
        # but the key derivation only takes an `int`
        for key in ("cost", "keyLength"):
            with self.subTest(key=key):
                payload = json.loads(base64.b64decode(solved_altcha()))
                parameters = payload["challenge"]["parameters"]
                parameters[key] = float(parameters[key])
                self._assert_altcha_rejected(
                    self._post(base64.b64encode(json.dumps(payload).encode()).decode())
                )

    def test_RegisterView_post_expired_altcha(self):
        with self.settings(ALTCHA_EXPIRY_INTERVAL=datetime.timedelta(seconds=-10)):
            altcha_ = solved_altcha()
        self._assert_altcha_rejected(self._post(altcha_))

    def test_RegisterView_post_reused_altcha(self):
        altcha_ = solved_altcha()
        response = self._post(altcha_, email="other@test.com")
        self.assertEqual(response.status_code, 201, response.content)

        self._assert_altcha_rejected(self._post(altcha_))

    def test_RegisterView_post_email_taken(self):
        user = User.objects.create_user("taken@test.com", None)
        EmailAddress.objects.create(
            user=user, email="taken@test.com", primary=True, verified=True
        )

        # without a solution, a taken address answers the same as a free one
        self._assert_altcha_rejected(self._post(None, email="taken@test.com"))

        altcha_ = solved_altcha()
        response = self._post(altcha_, email="taken@test.com")
        self.assertEqual(response.status_code, 409, response.content)

        # one solution can't check a second address
        self._assert_altcha_rejected(self._post(altcha_))

    def test_VerifyEmailView_post(self):
        user = User.objects.create_user("test@test.com", None)

        email_address = EmailAddress.objects.create(
            user=user, email="test@test.com", primary=True, verified=False
        )

        email_confirmation_hmac = EmailConfirmationHMAC(email_address)

        response = self.client.post(
            "/api/registration/verifyemail",
            {
                "key": email_confirmation_hmac.key,
            },
        )
        self.assertEqual(response.status_code, 200, response.content)

        json_ = response.json()

        self.assertIs(type(json_), dict)
        self.assertIn("detail", json_)
        self.assertIsInstance(json_["detail"], str)

    def test_ResendEmailVerificationView_post(self):
        initial_outbox_count = len(getattr(mail, "outbox", []))

        user = User.objects.create_user("test@test.com", None)

        EmailAddress.objects.create(
            user=user, email="test@test.com", primary=True, verified=False
        )

        response = self.client.post(
            "/api/registration/resendemail",
            {
                "email": "test@test.com",
            },
        )
        self.assertEqual(response.status_code, 200, response.content)

        json_ = response.json()

        self.assertIs(type(json_), dict)
        self.assertIn("detail", json_)
        self.assertIsInstance(json_["detail"], str)

        self.assertGreater(len(getattr(mail, "outbox")), initial_outbox_count)
        debug_print_last_email()

    def test_ResendEmailVerificationView_post_ignores_host_header(self):
        user = User.objects.create_user("test@test.com", None)

        EmailAddress.objects.create(
            user=user, email="test@test.com", primary=True, verified=False
        )

        response = self.client.post(
            "/api/registration/resendemail",
            {
                "email": "test@test.com",
            },
            HTTP_HOST="evil.example.org",
        )
        self.assertEqual(response.status_code, 200, response.content)

        body = getattr(mail, "outbox")[-1].body
        self.assertNotIn("evil.example.org", body)

        # the link goes straight to the frontend, and its key verifies the email
        match = re.search(
            re.escape(settings.ACCOUNT_CONFIRM_EMAIL_URL).replace(
                re.escape("%(key)s"), r"(?P<key>[-:\w]+)"
            ),
            body,
        )
        assert match is not None, body

        response = self.client.post(
            "/api/registration/verifyemail",
            {
                "key": match["key"],
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(
            EmailAddress.objects.get(user=user, email="test@test.com").verified
        )


@disable_silk()
class RegistrationThrottleTestCase(APITestCase):
    def test_RegisterView_post_throttled(self):
        cache = caches["throttle"]
        cache.clear()
        self.addCleanup(cache.clear)

        logger = logging.getLogger("django")
        self.addCleanup(logger.setLevel, logger.getEffectiveLevel())
        logger.setLevel(logging.CRITICAL)

        with patch.object(RegistrationRateThrottle, "get_rate", return_value="2/hour"):
            statuses = [
                self.client.post("/api/registration", {}).status_code for _ in range(3)
            ]

        self.assertEqual(statuses, [422, 422, 429])

    def test_RegistrationChallengeView_get_throttled_when_authenticated(self):
        cache = caches["throttle"]
        cache.clear()
        self.addCleanup(cache.clear)

        self.client.force_authenticate(User.objects.create_user("in@test.com", None))

        with (
            override_settings(**FAST_ALTCHA_SETTINGS),
            patch.object(UserRateThrottle, "get_rate", return_value="2/hour"),
        ):
            statuses = [
                self.client.get("/api/registration/challenge").status_code
                for _ in range(3)
            ]

        self.assertEqual(statuses, [200, 200, 429])
