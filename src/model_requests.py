"""One retry layer for side-effect-free model requests. No retries for quota/auth failures."""
import logging
import random
import time

logger = logging.getLogger(__name__)
TRANSIENT_STATUSES = {408, 500, 502, 503, 504}


class ModelRequestError(RuntimeError):
    def __init__(self, code, user_message, attempts, *, http_status=None, elapsed_seconds=None):
        super().__init__(user_message)
        self.code = code
        self.attempts = attempts
        self.http_status = http_status
        self.elapsed_seconds = elapsed_seconds


def provider_status(error):
    current, statuses, visited = error, [], set()
    while current is not None and id(current) not in visited:
        visited.add(id(current))
        for name in ('code', 'status_code'):
            status = getattr(current, name, None)
            if isinstance(status, int) and 400 <= status <= 599:
                statuses.append(status)
        current = current.__cause__ or current.__context__
    for status in (429, 401, 403):
        if status in statuses:
            return status
    return statuses[0] if statuses else None


def failure_kind(error):
    """Read status codes from the provider exception or its wrapped cause."""
    from httpx import TimeoutException
    current, visited = error, set()
    statuses, timed_out = [], False
    while current is not None and id(current) not in visited:
        visited.add(id(current))
        for name in ('code', 'status_code'):
            status = getattr(current, name, None)
            if isinstance(status, int):
                statuses.append(status)
        timed_out |= isinstance(current, (TimeoutError, TimeoutException))
        current = current.__cause__ or current.__context__
    # A wrapped quota/auth failure must take precedence over a generic outer 5xx.
    if 429 in statuses:
        return 'rate_limited', False
    if any(status in {401, 403} for status in statuses):
        return 'authentication', False
    if any(400 <= status < 500 and status != 408 for status in statuses):
        return 'invalid_request', False
    if timed_out or any(status in {408, 504} for status in statuses):
        return 'timeout', True
    if any(status in TRANSIENT_STATUSES for status in statuses):
        return 'unavailable', True
    return 'provider_error', False


def invoke_with_retry(call, *, sleep=None):
    """At most two attempts, with a 0.5–1 second delay. SDK retries must be disabled."""
    started = time.monotonic()
    for attempt in (1, 2):
        try:
            return call()
        except ModelRequestError:
            raise
        except Exception as exc:
            kind, retryable = failure_kind(exc)
            status = provider_status(exc)
            elapsed = round(time.monotonic() - started, 3)
            if retryable and attempt == 1:
                logger.warning('Model request failed (%s; HTTP %s; elapsed %.2fs); retrying once',
                               kind, status if status is not None else 'no response', elapsed)
                (sleep or time.sleep)(random.uniform(0.5, 1.0))
                continue
            messages = {
                'timeout': 'The AI service timed out after one retry.',
                'rate_limited': 'The AI service rate limit or quota was reached. Try again after the limit resets.',
                'authentication': 'The AI service rejected the configured credentials or access permissions.',
                'unavailable': 'The AI service is temporarily unavailable after one retry.',
                'invalid_request': 'The AI service rejected the request configuration.',
                'provider_error': 'The AI request could not be completed.',
            }
            message = messages[kind] + (f' Provider status: HTTP {status}.' if status is not None else '')
            raise ModelRequestError(kind, message, attempt,
                                    http_status=status, elapsed_seconds=elapsed) from exc
