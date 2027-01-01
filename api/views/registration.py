from typing import Any

from dj_rest_auth.registration.views import RegisterView as _RegisterView
from dj_rest_auth.registration.views import (
    ResendEmailVerificationView as _ResendEmailVerificationView,
)
from dj_rest_auth.registration.views import VerifyEmailView as _VerifyEmailView
from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import permissions, serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from api import registration_challenge, throttling

sensitive_post_parameters_m = method_decorator(
    sensitive_post_parameters("password"),
)


class RegistrationChallengeView(APIView):
    permission_classes = (permissions.AllowAny,)
    # `AnonRateThrottle` lets every logged-in request through
    throttle_classes = (throttling.AnonRateThrottle, throttling.UserRateThrottle)

    @extend_schema(
        summary="Get a proof-of-work challenge for registration",
        description="""Get a proof-of-work challenge for registration

Solve it with an [ALTCHA](https://altcha.org/) client, and send the payload as `altcha` when registering. A
solution works once.

`challenge` is `null` if this server doesn't require one.""",
        auth=[],
        request=None,
        responses=inline_serializer(
            name="RegistrationChallenge",
            fields={"challenge": serializers.DictField(allow_null=True)},
        ),
    )
    def get(self, request: Request) -> Response:
        challenge = registration_challenge.create() if settings.ALTCHA_ENABLED else None
        return Response({"challenge": challenge}, headers={"Cache-Control": "no-store"})


class RegisterView(_RegisterView):
    throttle_classes = (
        throttling.UserRateThrottle,
        throttling.RegistrationRateThrottle,
    )

    @sensitive_post_parameters_m
    def dispatch(self, *args: Any, **kwargs: Any):
        return super().dispatch(*args, **kwargs)

    @extend_schema(
        summary="Register an account",
        description="Register an account",
        auth=[],
    )
    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().post(request, *args, **kwargs)


class VerifyEmailView(_VerifyEmailView):
    throttle_classes = (throttling.AnonRateThrottle,)

    @extend_schema(
        summary="Verify your account",
        description="""Verify your account

The link to access this URL most likely came through an email""",
        auth=[],
    )
    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().post(request, *args, **kwargs)


class ResendEmailVerificationView(_ResendEmailVerificationView):
    throttle_classes = (throttling.AnonRateThrottle,)

    @extend_schema(
        summary="Request the verification email be re-sent",
        description="Request the verification email be re-sent",
        auth=[],
    )
    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().post(request, *args, **kwargs)


__all__ = [
    "RegistrationChallengeView",
    "RegisterView",
    "VerifyEmailView",
    "ResendEmailVerificationView",
]
