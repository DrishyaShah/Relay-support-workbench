"""Provisioned staff accounts and opaque, revocable browser sessions."""

import hashlib
import hmac
import re
import secrets
from datetime import timedelta

from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from src.relay.conversations import ConversationError, uid
from src.relay.storage import staff_sessions, staff_users

SESSION_SECONDS = 8 * 3600
EMAIL = re.compile(r'[^\s@]+@[^\s@]+\.[^\s@]+')
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')
DUMMY_HASH = f'{"00" * 16}:{"00" * 32}'


def normalize_email(value):
    value = value.strip().lower()
    return value if len(value) <= 254 and EMAIL.fullmatch(value) else None


def password_digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2, dklen=32).hex()


def provision_staff(engine, email, password):
    email = normalize_email(email)
    if email is None:
        raise ValueError('Enter a valid email address.')
    if len(password) < 15 or len(password.encode()) > 1024:
        raise ValueError('Use at least 15 characters and at most 1024 bytes for the password.')
    salt = secrets.token_bytes(16)
    try:
        with engine.begin() as db:
            db.execute(insert(staff_users).values(id=uid(), email=email, active=True,
                password_hash=f'{salt.hex()}:{password_digest(password, salt)}'))
    except IntegrityError as exc:
        raise ValueError('A staff account with that email already exists.') from exc
    return email


def deactivate_staff(engine, email):
    with engine.begin() as db:
        staff_id = db.execute(update(staff_users).where(staff_users.c.email == normalize_email(email))
                              .values(active=False).returning(staff_users.c.id)).scalar_one_or_none()
        if staff_id is None:
            raise ValueError('Staff account not found.')
        db.execute(delete(staff_sessions).where(staff_sessions.c.staff_id == staff_id))


def token_hash(token):
    return hashlib.sha256(token.encode('ascii')).hexdigest()


def sign_in(repository, email, password):
    failure = ConversationError(401, 'invalid_staff_credentials', 'The email or password is incorrect.')
    if len(password.encode()) > 1024:
        raise failure
    with repository.engine.connect() as db:
        account = db.execute(select(staff_users).where(
            staff_users.c.email == normalize_email(email))).mappings().first()
    salt, expected = (account['password_hash'] if account else DUMMY_HASH).split(':')
    matches = hmac.compare_digest(password_digest(password, bytes.fromhex(salt)), expected)
    if not matches or not account or not account['active']:
        raise failure

    token = secrets.token_urlsafe(32)
    with repository.engine.begin() as db:
        # Serialize session issuance with deactivation for this staff account.
        active = db.execute(update(staff_users).where(staff_users.c.id == account['id'],
            staff_users.c.active.is_(True), staff_users.c.password_hash == account['password_hash'])
            .values(active=True))
        if not active.rowcount:
            raise failure
        stamp = repository.clock()
        db.execute(delete(staff_sessions).where(staff_sessions.c.staff_id == account['id'],
                                              staff_sessions.c.expires_at <= stamp))
        db.execute(insert(staff_sessions).values(token_hash=token_hash(token), staff_id=account['id'],
                                                expires_at=stamp + timedelta(seconds=SESSION_SECONDS)))
    return account['email'], token


def current_staff(repository, token):
    if TOKEN.fullmatch(token):
        with repository.engine.connect() as db:
            email = db.execute(select(staff_users.c.email).join(staff_sessions).where(
                staff_users.c.active.is_(True), staff_sessions.c.token_hash == token_hash(token),
                staff_sessions.c.expires_at > repository.clock())).scalar_one_or_none()
            if email is not None:
                return email
    raise ConversationError(401, 'staff_session_required', 'Sign in to open the support inbox.')


def sign_out(repository, token):
    if TOKEN.fullmatch(token):
        with repository.engine.begin() as db:
            db.execute(delete(staff_sessions).where(staff_sessions.c.token_hash == token_hash(token)))
