from datetime import timedelta
import pytest
from src.relay.dataset import load_facts, load_snapshots
from src.relay.policy import active_key_ids, automatic_retry_at, manual_eligibility, retry_after_seconds

@pytest.fixture
def facts():
    return load_facts()

@pytest.fixture
def snapshot():
    return load_snapshots()['rotation_unconfirmed']

def retry(facts, snapshot, **changes):
    args = dict(facts=facts, delivery_id='del_northstar', attempts=1,
                first_attempt_at=snapshot.clock, completed_at=snapshot.clock,
                http_status=503, retry_after=None)
    args.update(changes)
    return automatic_retry_at(**args)

def test_rotation_boundary_uses_half_open_key_intervals(snapshot):
    endpoint = snapshot.endpoints[0]
    boundary = endpoint.signing_key_versions[0].retired_at
    assert active_key_ids(endpoint, boundary-timedelta(microseconds=1)) == ['skv_northstar_old','skv_northstar_current']
    assert active_key_ids(endpoint, boundary) == ['skv_northstar_current']
    revoked = load_snapshots()['emergency_revoked'].endpoints[0]
    assert active_key_ids(revoked, boundary) == ['skv_northstar_current']

@pytest.mark.parametrize('status', [200, 204, 301, 400, 401, 403, 404, 410, 422])
def test_nonretryable_outcomes_do_not_get_automatic_schedule(facts, snapshot, status):
    assert retry(facts, snapshot, http_status=status) is None

@pytest.mark.parametrize('status', [408, 429, 500, 503, 504, 599, None])
def test_retryable_outcomes_have_reproducible_bounded_jitter(facts, snapshot, status):
    first = retry(facts, snapshot, http_status=status)
    assert first == retry(facts, snapshot, http_status=status)
    assert 60 <= (first-snapshot.clock).total_seconds() <= 66

def test_attempt_and_elapsed_budgets_are_enforced(facts, snapshot):
    assert retry(facts, snapshot, attempts=8) is None
    assert retry(facts, snapshot, first_attempt_at=snapshot.clock-timedelta(hours=24)) is None

def test_retry_after_cap_and_status_scope(facts, snapshot):
    at = retry(facts, snapshot, http_status=429, retry_after='999999')
    assert 3600 <= (at-snapshot.clock).total_seconds() <= 3960
    assert retry(facts, snapshot, http_status=500, retry_after='999999') == retry(facts, snapshot, http_status=500)
    assert retry_after_seconds('Thu, 15 Jan 2026 10:20:00 GMT', snapshot.clock) == 300
    assert retry_after_seconds('Thu, 15 Jan 2026 10:00:00 GMT', snapshot.clock) == 0
    assert retry_after_seconds('bad header', snapshot.clock) == 0
    assert retry_after_seconds('-10', snapshot.clock) == 0

def test_manual_retry_policy_boundaries_and_scoped_resources(facts, snapshot):
    delivery, endpoint, event = snapshot.deliveries[1], snapshot.endpoints[0], snapshot.events[1]
    assert manual_eligibility(delivery, endpoint, event, snapshot.clock, facts) == 'ELIGIBLE'
    assert manual_eligibility(delivery, endpoint, event, event.payload_expires_at, facts) == 'PAYLOAD_EXPIRED'
    assert manual_eligibility(delivery.model_copy(update={'manual_attempts':3}),endpoint,event,snapshot.clock,facts) == 'MANUAL_LIMIT_REACHED'
    with pytest.raises(ValueError, match='cross-workspace'):
        manual_eligibility(delivery, snapshot.endpoints[2], event, snapshot.clock, facts)
