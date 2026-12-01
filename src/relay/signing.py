"""Construct reproducible synthetic signature examples; verification uses Standard Webhooks."""
import base64
import hashlib
import hmac
from datetime import datetime


def signature(secret: str, event_id: str, at: datetime, payload: bytes):
    if not event_id or any(c in event_id for c in '.\r\n'):
        raise ValueError('Invalid event ID')
    if at.tzinfo is None or not isinstance(payload, bytes):
        raise ValueError('Signing requires an aware timestamp and exact payload bytes')
    if not secret.startswith('whsec_'):
        raise ValueError('Expected a synthetic whsec_ secret')
    key = base64.b64decode(secret.removeprefix('whsec_'), validate=True)
    if not 24 <= len(key) <= 64:
        raise ValueError('Signing key must contain 24–64 bytes')
    message = event_id.encode() + b'.' + str(int(at.timestamp())).encode() + b'.' + payload
    value = hmac.new(key, message, hashlib.sha256).digest()
    return 'v1,' + base64.b64encode(value).decode()
