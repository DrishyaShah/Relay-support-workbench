"""Atomic fixed-window limits shared by Relay API processes."""

from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import math
import os
from time import time

from sqlalchemy import and_, case, delete, or_
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.model_requests import ModelRequestError
from src.relay.storage import rate_limits

MINUTE = 60
DAY = 86400
_budget = ContextVar('relay_provider_budget', default=None)


class RateLimited(ModelRequestError):
    def __init__(self, code, message, retry_after):
        super().__init__(code, f'{message} Try again in {retry_after} seconds.', 0, http_status=429)
        self.retry_after = retry_after


def configured_limit(name, default):
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(f'{name} must be a positive integer')
    return value


def reserve(engine, buckets, code, message):
    """Claim all buckets in one transaction or leave all their counts unchanged."""
    stamp = time()
    insert = sqlite_insert if engine.dialect.name == 'sqlite' else postgres_insert
    with engine.begin() as db:
        for key, size, limit in buckets:
            window = int(stamp) // size * size
            if limit == 0:
                raise RateLimited(code, message, max(1, math.ceil(window + size - stamp)))
            old = rate_limits.c.window_start < window
            available = and_(rate_limits.c.window_start == window, rate_limits.c.used < limit)
            admitted = db.execute(insert(rate_limits).values(key=key, window_start=window, used=1)
                .on_conflict_do_update(
                    index_elements=[rate_limits.c.key],
                    set_={'window_start': window, 'used': case((old, 1), else_=rate_limits.c.used + 1)},
                    where=or_(old, available),
                )).rowcount
            if not admitted:
                retry_after = max(1, math.ceil(window + size - stamp))
                raise RateLimited(code, message, retry_after)


def limit_visitor(engine, request, visitor_id=None):
    # Use the ASGI peer after the deployment's trusted proxy handling, never a raw header.
    host = request.client.host if request.client else 'unknown'
    source = hashlib.sha256(host.encode()).hexdigest()
    buckets = [('client:' + source, MINUTE, configured_limit('RELAY_CLIENT_TURNS_PER_MINUTE', 20))]
    if visitor_id:
        buckets.append(('visitor:' + visitor_id, MINUTE, configured_limit('RELAY_VISITOR_TURNS_PER_MINUTE', 6)))
    reserve(engine, buckets, 'visitor_rate_limited', 'Too many requests to Ask Relay.')


@contextmanager
def provider_budget(engine, *, evaluation=False):
    token = _budget.set((engine, evaluation))
    try:
        yield
    finally:
        _budget.reset(token)


def claim_provider_attempt():
    scope = _budget.get()
    if scope is None:
        return
    engine, evaluation = scope
    daily = configured_limit('RELAY_PROVIDER_ATTEMPTS_PER_DAY', 300)
    minute = configured_limit('RELAY_PROVIDER_ATTEMPTS_PER_MINUTE', 20)
    buckets = [
        ('provider:day', DAY, daily),
        ('provider:minute', MINUTE, minute),
    ]
    if evaluation:
        buckets.extend([
            ('evaluation:day', DAY, min(daily - 1, configured_limit('RELAY_EVAL_ATTEMPTS_PER_DAY', 60))),
            ('evaluation:minute', MINUTE, min(minute - 1, configured_limit('RELAY_EVAL_ATTEMPTS_PER_MINUTE', 12))),
        ])
    reserve(engine, buckets, 'provider_budget_exhausted', 'Relay’s AI capacity is temporarily full.')


def prune_rate_limits(engine):
    cutoff = int(time()) - DAY
    with engine.begin() as db:
        return db.execute(delete(rate_limits).where(rate_limits.c.window_start < cutoff)).rowcount
