"""Proof-of-work challenge that guards registration (https://altcha.org/).

The server signs a challenge, the browser spends some CPU time to solve it, and
the server checks the solution. Nothing is stored until a solution is used: then
its nonce is remembered until the challenge expires, so it only works once.

That holds only when all workers share the "altcha" cache, as they do with
`APP_IN_DOCKER=true`. Otherwise the cache is per process (see `CACHES`).
"""

import secrets
import time

import altcha
from django.conf import settings
from django.core.cache import caches
from django.utils.crypto import salted_hmac

_ALGORITHM = "PBKDF2/SHA-256"
# far above the size of a real payload (about 600 bytes)
_PAYLOAD_MAX_LENGTH = 4096


def _hmac_secret() -> str:
    # derived from `SECRET_KEY`, so there isn't another secret to configure
    return salted_hmac(
        "api.registration_challenge", "hmac_secret", algorithm="sha256"
    ).hexdigest()


def create() -> dict[str, object]:
    # The client counts up from 0 until it finds this counter. Picking it here,
    # instead of asking for any key with a given prefix, bounds the solving time
    counter = settings.ALTCHA_COUNTER_MIN + secrets.randbelow(
        settings.ALTCHA_COUNTER_MAX - settings.ALTCHA_COUNTER_MIN + 1
    )

    return altcha.create_challenge(
        _ALGORITHM,
        settings.ALTCHA_COST,
        counter=counter,
        expires_at=int(time.time() + settings.ALTCHA_EXPIRY_INTERVAL.total_seconds()),
        hmac_secret=_hmac_secret(),
    ).to_dict()


def consume(payload_str: str) -> bool:
    """Return whether the payload solves a challenge that wasn't used before.

    A solution is used up by the first call that accepts it.
    """
    if len(payload_str) > _PAYLOAD_MAX_LENGTH:
        return False

    try:
        payload = altcha.Payload.from_base64(payload_str)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return False

    # A float parameter (`5000.0` for `5000`) is signed like the `int` the server
    # sent, so it gets past the signature check, and then the key derivation
    # raises instead of rejecting it
    try:
        verified = altcha.verify_solution(payload, _hmac_secret()).verified
    except (ValueError, TypeError, OverflowError):
        return False

    if not verified:
        return False

    # `add()` is atomic, so of several concurrent requests only one gets `True`.
    # The nonce is covered by the signature, so it can't be altered to look new
    return caches["altcha"].add(
        f"altcha_used_{payload.challenge.parameters.nonce}",
        True,
        timeout=settings.ALTCHA_EXPIRY_INTERVAL.total_seconds(),
    )
