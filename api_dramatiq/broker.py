import os
import ssl

import redis
from dramatiq.broker import Broker
from dramatiq.middleware import (
    AgeLimit,
    Callbacks,
    Middleware,
    Pipelines,
    Retries,
    ShutdownNotifications,
    TimeLimit,
)
from dramatiq.results import Results
from dramatiq.results.backends import RedisBackend

from api_dramatiq.middleware import DbConnectionsMiddleware

_REDIS_URL = os.getenv("APP_REDIS_URL", "redis://valkey:6379")
_BROKER_URL = f"{_REDIS_URL}/5"
_RESULTS_URL = f"{_REDIS_URL}/6"

# redis-py 8 gives every connection a 5-second socket timeout by default.
# Waiting for a result blocks inside Valkey (`BRPOPLPUSH`) for as long as the
# caller's timeout, so a wait longer than 5 seconds would fail with redis-py's
# `TimeoutError` (a 500) before Dramatiq's own `ResultTimeout` (a 504 in the
# feed views). Keep this above the longest result wait, the feed views'
# `FEED_GET_REQUESTS_DRAMATIQ_*_LOOKUP_TIMEOUT_SECONDS` (10 seconds by default)
_RESULTS_SOCKET_TIMEOUT_SECONDS = 30.0

results_backend = RedisBackend(
    client=redis.Redis.from_url(
        _RESULTS_URL, socket_timeout=_RESULTS_SOCKET_TIMEOUT_SECONDS
    )
)

_middleware: list[Middleware] = [
    AgeLimit(),
    TimeLimit(),
    ShutdownNotifications(),
    Callbacks(),
    Pipelines(),
    Retries(),
    Results(backend=results_backend),
    DbConnectionsMiddleware(),
]

broker: Broker

if _BROKER_URL.startswith("amqp"):
    from dramatiq.brokers.rabbitmq import RabbitmqBroker

    broker = RabbitmqBroker(
        url=_BROKER_URL,
        middleware=_middleware,
    )
else:
    from dramatiq.brokers.redis import RedisBroker

    broker = RedisBroker(
        url=_BROKER_URL,
        middleware=_middleware,
        ssl_cert_reqs=ssl.CERT_REQUIRED if _BROKER_URL.startswith("rediss") else None,
    )
