from django.core.cache import caches
from rest_framework import throttling


class AnonRateThrottle(throttling.AnonRateThrottle):
    cache = caches["throttle"]


class UserRateThrottle(throttling.UserRateThrottle):
    cache = caches["throttle"]


class QueryRateThrottle(throttling.UserRateThrottle):
    """A separate, tighter per-user limit for the `*/query` endpoints.

    Users shape the SQL of those endpoints, so each request can be expensive.
    Use it together with `UserRateThrottle`, not instead of it.
    """

    cache = caches["throttle"]
    scope = "query"
