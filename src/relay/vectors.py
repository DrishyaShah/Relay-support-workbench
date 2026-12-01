"""Check public signing examples with an independent Standard Webhooks verifier."""
from datetime import datetime, timezone
from unittest.mock import patch
from src.relay.dataset import DATA, read_json
from src.relay.signing import signature


def validate_signing_vectors(directory=DATA):
    from standardwebhooks.webhooks import Webhook
    vector = read_json(directory / 'fixtures/signing_vectors.json')
    if vector['purpose'] != 'PUBLIC_TEST_VECTOR_ONLY' or not vector['not_for_production']:
        raise ValueError('Signing examples must be explicitly public synthetic test material')
    at = datetime.fromisoformat(vector['signed_at'].replace('Z', '+00:00'))
    if int(at.timestamp()) != vector['unix_timestamp']:
        raise ValueError('Signing vector timestamp mismatch')
    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz or timezone.utc)
    for name, secret in vector['synthetic_secrets'].items():
        actual = signature(secret, vector['event_id'], at, vector['payload_utf8'].encode())
        if actual != vector['expected_signatures'][name]:
            raise ValueError('Signing vector digest mismatch')
        with patch('standardwebhooks.webhooks.datetime', FrozenClock):
            parsed = Webhook(secret).verify(vector['payload_utf8'], vector['headers'])
        if parsed['event_id'] != vector['event_id']:
            raise ValueError('Verifier returned the wrong event')
    return {'verifier': 'standardwebhooks', 'synthetic_keys_verified': len(vector['synthetic_secrets'])}
