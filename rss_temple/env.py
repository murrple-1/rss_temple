"""Reading settings from environment variables."""

import os

from django.core.exceptions import ImproperlyConfigured


def env_bool(name: str, default: bool) -> bool:
    """Read a `true`/`false` environment variable (in any case).

    Any other value is an error. Reading it as `False` would let a typo (`1`,
    `yes`) silently turn off whatever the setting protects.
    """
    value = os.getenv(name)
    if value is None:
        return default

    match value.strip().lower():
        case "true":
            return True
        case "false":
            return False
        case _:
            raise ImproperlyConfigured(
                f"{name} must be 'true' or 'false', not {value!r}"
            )
