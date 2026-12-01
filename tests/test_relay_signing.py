import json
from datetime import datetime, timedelta
from unittest.mock import patch
import pytest
from standardwebhooks.webhooks import Webhook, WebhookVerificationError
from src.relay.dataset import DATA, read_json
from src.relay.signing import signature

@pytest.fixture
def vector():
    return read_json(DATA / 'fixtures/signing_vectors.json')

def frozen(at):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz)
    return patch('standardwebhooks.webhooks.datetime', Clock)

def test_independent_verifier_accepts_each_signature_in_overlap(vector):
    at = datetime.fromisoformat(vector['signed_at'].replace('Z','+00:00'))
    with frozen(at):
        for secret in vector['synthetic_secrets'].values():
            assert Webhook(secret).verify(vector['payload_utf8'],vector['headers'])['event_id'] == vector['event_id']

def test_reserialized_body_fails_even_when_json_is_equivalent(vector):
    at = datetime.fromisoformat(vector['signed_at'].replace('Z','+00:00'))
    reserialized = json.dumps(json.loads(vector['payload_utf8']), indent=2)
    assert json.loads(reserialized) == json.loads(vector['payload_utf8'])
    with frozen(at), pytest.raises(WebhookVerificationError):
        Webhook(vector['synthetic_secrets']['current']).verify(reserialized,vector['headers'])

@pytest.mark.parametrize('offset', [-301,301])
def test_replay_window_is_checked_in_both_directions(vector,offset):
    at = datetime.fromisoformat(vector['signed_at'].replace('Z','+00:00'))
    with frozen(at+timedelta(seconds=offset)), pytest.raises(WebhookVerificationError):
        Webhook(vector['synthetic_secrets']['current']).verify(vector['payload_utf8'],vector['headers'])

def test_retired_key_does_not_verify_a_current_only_header(vector):
    at = datetime.fromisoformat(vector['signed_at'].replace('Z','+00:00'))
    headers = {**vector['headers'],'webhook-signature':vector['expected_signatures']['current']}
    with frozen(at), pytest.raises(WebhookVerificationError):
        Webhook(vector['synthetic_secrets']['old']).verify(vector['payload_utf8'],headers)

def test_signing_rejects_ambiguous_identifiers_and_naive_time(vector):
    at = datetime.fromisoformat(vector['signed_at'].replace('Z','+00:00'))
    with pytest.raises(ValueError):
        signature(vector['synthetic_secrets']['current'],'id.with.separator',at,b'{}')
    with pytest.raises(ValueError):
        signature(vector['synthetic_secrets']['current'],'evt_test',at.replace(tzinfo=None),b'{}')

@pytest.mark.parametrize('offset', [-300,300])
def test_exact_timestamp_tolerance_boundary_is_valid(vector,offset):
    at = datetime.fromisoformat(vector['signed_at'].replace('Z','+00:00'))
    with frozen(at+timedelta(seconds=offset)):
        assert Webhook(vector['synthetic_secrets']['current']).verify(vector['payload_utf8'],vector['headers'])
