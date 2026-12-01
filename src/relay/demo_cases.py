"""Seed synthetic inbox cases and resolve their server-owned delivery scope."""

from functools import lru_cache
import secrets
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.relay.conversations import RETENTION, now, uid
from src.relay.dataset import DATA, read_json
from src.relay.models import Snapshot
from src.relay.storage import conversations, sessions, support_cases, support_demo_cases

SNAPSHOT_ID = 'rotation_unconfirmed'
DEMO_REQUESTS = {
    'case_northstar': (
        'We started a signing-secret rotation yesterday. Our order webhooks are returning 401 '
        'now that the overlap has ended. Will Relay retry this delivery?'
    ),
    'case_cedar': 'Our destination keeps returning 429. When will Relay try this delivery again?',
    'case_beacon': 'This delivery timed out. Can we tell if our billing system processed the event?',
}
DEMO_SESSION_ID = str(uuid5(NAMESPACE_URL, 'relay:delivery-inspector:demo-session'))


@lru_cache(maxsize=1)
def demo_snapshot():
    path = DATA / 'fixtures' / 'snapshots' / f'{SNAPSHOT_ID}.json'
    return Snapshot.model_validate(read_json(path))


def demo_fixture_case(snapshot_id, fixture_case_id):
    if snapshot_id != SNAPSHOT_ID or fixture_case_id not in DEMO_REQUESTS:
        return None
    return next((case for case in demo_snapshot().cases if case.id == fixture_case_id), None)


def seed_demo_cases(engine, *, clock=now):
    snapshot = demo_snapshot()
    existing_query = select(support_cases.c.id, support_cases.c.conversation_id).join(support_demo_cases)
    cases = {}
    with engine.begin() as db:
        stamp = clock()
        # One synthetic session serializes concurrent seeds. No browser token is issued.
        session_insert = postgres_insert if engine.dialect.name == 'postgresql' else sqlite_insert
        db.execute(session_insert(sessions).values(
            id=DEMO_SESSION_ID, token_hash=secrets.token_hex(32), created_at=stamp,
            expires_at=stamp + RETENTION,
        ).on_conflict_do_update(index_elements=[sessions.c.id], set_={'expires_at': stamp + RETENTION}))

        for fixture_case_id in DEMO_REQUESTS:
            fixture = demo_fixture_case(snapshot.id, fixture_case_id)
            if fixture is None:
                raise ValueError(f'Demo fixture case is missing: {fixture_case_id}')
            existing = db.execute(existing_query.where(
                support_demo_cases.c.snapshot_id == snapshot.id,
                support_demo_cases.c.fixture_case_id == fixture.id,
            )).first()
            if existing is not None:
                db.execute(update(conversations).where(conversations.c.id == existing.conversation_id)
                           .values(updated_at=stamp))
                db.execute(update(support_cases).where(support_cases.c.id == existing.id)
                           .values(description=DEMO_REQUESTS[fixture.id]))
                cases[fixture.id] = existing.id
                continue

            workspace = next(item for item in snapshot.workspaces if item.id == fixture.workspace_id)
            conversation_id, case_id = uid(), uid()
            title = f'{workspace.name} · {fixture.subject}'[:100]
            db.execute(insert(conversations).values(
                id=conversation_id, session_id=DEMO_SESSION_ID, title=title,
                created_at=stamp, updated_at=stamp, next_sequence=0,
            ))
            db.execute(insert(support_cases).values(
                id=case_id, conversation_id=conversation_id, title=title,
                created_at=stamp, description=DEMO_REQUESTS[fixture.id], transcript=[],
            ))
            db.execute(insert(support_demo_cases).values(
                case_id=case_id, snapshot_id=snapshot.id, fixture_case_id=fixture.id,
            ))
            cases[fixture.id] = case_id
    return cases
