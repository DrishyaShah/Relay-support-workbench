"""Pure executable product rules, not a delivery worker or approval executor."""
import hashlib
import json
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from src.relay.models import ProductFacts, Delivery, Endpoint, Event


def active_key_ids(endpoint: Endpoint, at: datetime):
    return [key.id for key in endpoint.signing_key_versions if key.active_from <= at
            and (key.retired_at is None or at < key.retired_at)
            and (key.revoked_at is None or at < key.revoked_at)]


def manual_eligibility(delivery: Delivery, endpoint: Endpoint, event: Event, now: datetime,
                       facts: ProductFacts):
    if (delivery.endpoint_id != endpoint.id or delivery.event_id != event.id
            or len({delivery.workspace_id, endpoint.workspace_id, event.workspace_id}) != 1):
        raise ValueError('Mismatched or cross-workspace policy resources')
    if delivery.status == 'delivered':
        return 'ALREADY_DELIVERED'
    if endpoint.status != 'active':
        return 'ENDPOINT_DISABLED'
    if now >= event.payload_expires_at:
        return 'PAYLOAD_EXPIRED'
    if delivery.manual_attempts >= facts.manual_attempt_limit:
        return 'MANUAL_LIMIT_REACHED'
    if delivery.status in {'queued', 'in_flight'}:
        return 'IN_FLIGHT'
    if delivery.status in {'pending', 'scheduled'}:
        return 'AUTOMATIC_DELIVERY_ACTIVE'
    return 'ELIGIBLE'  # still requires scoped authorization and a current approval at execution time


def retry_after_seconds(value: str | None, at: datetime):
    if value is None:
        return 0
    try:
        return max(0, int(value))
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                return 0
            return max(0, int((date - at).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            return 0


def automatic_retry_at(*, facts: ProductFacts, delivery_id: str, attempts: int,
                       first_attempt_at: datetime, completed_at: datetime,
                       http_status: int | None, retry_after: str | None = None):
    if attempts < 1 or attempts >= facts.automatic_attempt_limit:
        return None
    low, high = facts.retryable_server_status_range
    if http_status is not None and http_status not in facts.retryable_http_statuses and not low <= http_status <= high:
        return None
    base = facts.retry_delays_seconds[attempts - 1]
    header = (min(retry_after_seconds(retry_after, completed_at), facts.retry_after_cap_seconds)
              if http_status in {429, 503} else 0)
    # Stable across processes and resets; Python's randomized hash() is deliberately not used.
    seed = f'{facts.jitter_seed}:{delivery_id}:{attempts}'.encode()
    jitter = int.from_bytes(hashlib.sha256(seed).digest()[:8]) % (facts.jitter_basis_points + 1)
    delay = max(base, header)
    delay += (delay * jitter + 9999) // 10000
    next_at = completed_at + timedelta(seconds=delay)
    return next_at if next_at < first_attempt_at + timedelta(seconds=facts.automatic_window_seconds) else None


def approval_digest(workspace_id, delivery_id, expected_version):
    arguments = {'workspace_id': workspace_id, 'delivery_id': delivery_id,
                 'expected_delivery_version': expected_version, 'action': 'retry_delivery'}
    return hashlib.sha256(json.dumps(arguments, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
