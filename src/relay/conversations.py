"""Durable, owner-scoped conversations. No transaction is held during an AI request."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import secrets
import uuid
from sqlalchemy import select, insert, update, delete, func
from src.relay.storage import sessions, conversations, messages, runs, feedback, support_cases

RETENTION = timedelta(days=30)


def now():
    return datetime.now(timezone.utc)


def uid():
    return str(uuid.uuid4())


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


class ConversationError(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message
        super().__init__(message)


class ConversationStore:
    def __init__(self, engine, clock=now):
        self.engine, self.clock = engine, clock

    def session(self, token=None, *, create=False):
        stamp = self.clock()
        hashed = hashlib.sha256((token or '').encode()).hexdigest()
        with self.engine.begin() as db:
            row = db.execute(select(sessions).where(sessions.c.token_hash == hashed,
                                                    sessions.c.expires_at > stamp)).mappings().first()
            if row:
                db.execute(update(sessions).where(sessions.c.id == row['id']).values(expires_at=stamp + RETENTION))
                return row['id'], token
            if not create:
                raise ConversationError(401, 'session_required', 'Start a browser session to access conversations.')
            token, id = secrets.token_urlsafe(32), uid()
            db.execute(insert(sessions).values(id=id, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                                              created_at=stamp, expires_at=stamp + RETENTION))
            return id, token

    def _owned(self, db, owner, id):
        # This short no-op UPDATE obtains the same row lock on PostgreSQL and SQLite.
        result = db.execute(update(conversations).where(conversations.c.id == id,
            conversations.c.session_id == owner, conversations.c.updated_at > self.clock() - RETENTION)
            .values(next_sequence=conversations.c.next_sequence))
        if result.rowcount != 1:
            raise ConversationError(404, 'conversation_not_found', 'Conversation not found or expired.')
        row = dict(db.execute(select(conversations).where(conversations.c.id == id)).mappings().one())
        if row['active_run_id'] and aware(row['lease_expires_at']) <= self.clock():
            run = db.execute(select(runs).where(runs.c.id == row['active_run_id'])).mappings().one()
            db.execute(update(runs).where(runs.c.id == run['id']).values(
                status='failed', error_code='interrupted', finished_at=self.clock()))
            db.execute(update(messages).where(messages.c.id == run['message_id']).values(
                status='failed', content='The answer was interrupted. Retry this turn to continue.'))
            db.execute(update(conversations).where(conversations.c.id == id).values(active_run_id=None, lease_expires_at=None))
            row['active_run_id'] = None
        return row

    def create(self, owner):
        id, stamp = uid(), self.clock()
        with self.engine.begin() as db:
            db.execute(insert(conversations).values(id=id, session_id=owner, title='New conversation',
                       created_at=stamp, updated_at=stamp, next_sequence=0))
        return self.get(owner, id)

    def list(self, owner):
        with self.engine.connect() as db:
            return [dict(row) for row in db.execute(select(
                conversations.c.id, conversations.c.title, conversations.c.updated_at).where(
                conversations.c.session_id == owner, conversations.c.updated_at > self.clock() - RETENTION)
                .order_by(conversations.c.updated_at.desc(), conversations.c.id)).mappings()]

    def get(self, owner, id):
        with self.engine.begin() as db:
            row = self._owned(db, owner, id)
            db.execute(update(conversations).where(conversations.c.id == id).values(updated_at=self.clock()))
            case_id = self._case_id(db, id)
            transcript = self._transcript(db, id)
            return {'id': id, 'title': row['title'], 'messages': transcript,
                    'active_run_id': row['active_run_id'], 'retention_days': 30,
                    'support_case_id': case_id, 'support_preview_version': self._preview_version(transcript)}

    @staticmethod
    def _case_id(db, conversation_id):
        return db.execute(select(support_cases.c.id).where(
            support_cases.c.conversation_id == conversation_id)).scalar_one_or_none()

    @staticmethod
    def _transcript(db, conversation_id):
        rows = [dict(row) for row in db.execute(select(messages).where(
            messages.c.conversation_id == conversation_id).order_by(messages.c.sequence)).mappings()]
        run_columns = [column for column in runs.c if column.name != 'evaluation_input']
        attempts = db.execute(select(*run_columns).where(
            runs.c.conversation_id == conversation_id).order_by(runs.c.attempt)).mappings()
        latest = {run['message_id']: dict(run) for run in attempts}
        votes = dict(db.execute(select(feedback.c.message_id, feedback.c.helpful).join(
            messages, feedback.c.message_id == messages.c.id).where(
            messages.c.conversation_id == conversation_id)).all())
        for message in rows:
            message['run'] = latest.get(message['id'])
            message['helpful'] = bool(votes[message['id']]) if message['id'] in votes else None
        return rows

    @staticmethod
    def _preview_version(rows):
        # Changes to messages, retries, and votes all invalidate an older preview.
        visible = [
            (row['id'], row['status'], row['content'], row['helpful'], (row['run'] or {}).get('id'))
            for row in rows
        ]
        return hashlib.sha256(json.dumps(visible, ensure_ascii=False).encode()).hexdigest()

    def share_with_support(self, owner, id, *, preview_version, focus_id, answer_ids, description):
        with self.engine.begin() as db:
            conversation = self._owned(db, owner, id)
            existing = self._case_id(db, id)
            if existing:
                return existing
            if conversation['active_run_id']:
                raise ConversationError(409, 'conversation_busy', 'Wait for the answer before sending your case.')
            rows = self._transcript(db, id)
            if self._preview_version(rows) != preview_version:
                raise ConversationError(409, 'conversation_changed', 'This conversation changed. Review the updated chat before sending your case.')

            pairs = {
                answer['id']: (question, answer)
                for question, answer in zip(rows, rows[1:])
                if question['role'] == 'user' and answer['role'] == 'assistant'
            }
            selected = set(answer_ids)
            if focus_id not in selected or not selected.issubset(pairs):
                raise ConversationError(422, 'invalid_case_turns', 'Select the answer you need help with and any relevant context from this chat.')
            focus_question, focus_answer = pairs[focus_id]
            if focus_answer['status'] != 'complete' or not (focus_answer['run'] or {}).get('result'):
                raise ConversationError(422, 'invalid_case_turns', 'Start the case from a completed answer.')

            transcript = [
                self._case_message(message, focused=message['id'] == focus_id)
                for answer_id, pair in pairs.items() if answer_id in selected
                for message in pair
            ]
            case_id = uid()
            db.execute(insert(support_cases).values(
                id=case_id, conversation_id=id, title=focus_question['content'][:100],
                description=description or None, created_at=self.clock(), transcript=transcript))
            return case_id

    @staticmethod
    def _case_message(message, *, focused):
        run = message['run'] or {}
        result = run.get('result') or {}
        return {
            'role': message['role'],
            'content': message['content'],
            'status': message['status'],
            'helpful': message['helpful'],
            'request_id': run.get('id'),
            'focused': focused,
            'sources': [
                {field: source[field] for field in ('number', 'article_id', 'title', 'excerpt', 'revision')
                 if field in source}
                for source in result.get('sources', [])
            ],
        }

    def remove(self, owner, id):
        with self.engine.begin() as db:
            self._owned(db, owner, id)
            db.execute(delete(conversations).where(conversations.c.id == id))

    def _start_run(self, db, conversation, assistant, key, settings):
        id, stamp = uid(), self.clock()
        attempt = db.execute(select(func.coalesce(func.max(runs.c.attempt), 0)).where(runs.c.message_id == assistant)).scalar_one() + 1
        db.execute(insert(runs).values(id=id, conversation_id=conversation, message_id=assistant,
                   request_key=key, attempt=attempt, status='pending', provider=settings.provider,
                   model=settings.model, created_at=stamp))
        db.execute(update(messages).where(messages.c.id == assistant).values(status='pending', content=''))
        db.execute(update(conversations).where(conversations.c.id == conversation).values(
            active_run_id=id, lease_expires_at=stamp + timedelta(seconds=4 * settings.timeout + 15), updated_at=stamp))
        return id

    def begin(self, owner, id, question, key, parent, settings):
        with self.engine.begin() as db:
            row = self._owned(db, owner, id)
            existing = db.execute(select(messages).where(messages.c.conversation_id == id,
                messages.c.client_request_id == key)).mappings().first()
            if existing:
                if existing['content'] != question:
                    raise ConversationError(409, 'request_key_reused', 'This request ID belongs to a different question.')
                return None
            if db.execute(select(runs.c.id).where(runs.c.conversation_id == id, runs.c.request_key == key)).first():
                raise ConversationError(409, 'request_key_reused', 'This request ID has already been used.')
            if row['active_run_id']:
                raise ConversationError(409, 'conversation_busy', 'An answer is already being prepared in this conversation.')
            tail = db.execute(select(messages.c.id).where(messages.c.conversation_id == id)
                              .order_by(messages.c.sequence.desc()).limit(1)).scalar_one_or_none()
            if tail != parent:
                raise ConversationError(409, 'conversation_changed', 'This conversation changed in another tab. Review the latest messages.')
            user, assistant, stamp = uid(), uid(), self.clock()
            db.execute(insert(messages), [dict(id=user, conversation_id=id, sequence=row['next_sequence'],
                role='user', content=question, status='complete', client_request_id=key, created_at=stamp),
                dict(id=assistant, conversation_id=id, sequence=row['next_sequence'] + 1,
                role='assistant', content='', status='pending', client_request_id=None, created_at=stamp)])
            db.execute(update(conversations).where(conversations.c.id == id).values(
                next_sequence=row['next_sequence'] + 2,
                title=question[:80] if row['next_sequence'] == 0 else row['title']))
            return self._start_run(db, id, assistant, key, settings)

    def retry(self, owner, id, message_id, key, settings):
        with self.engine.begin() as db:
            row = self._owned(db, owner, id)
            existing = db.execute(select(runs).where(runs.c.conversation_id == id, runs.c.request_key == key)).mappings().first()
            if existing:
                if existing['message_id'] != message_id:
                    raise ConversationError(409, 'request_key_reused', 'This retry ID belongs to another turn.')
                return None
            tail = db.execute(select(messages).where(messages.c.conversation_id == id)
                              .order_by(messages.c.sequence.desc()).limit(1)).mappings().first()
            if not tail or tail['id'] != message_id or tail['role'] != 'assistant' or tail['status'] != 'failed' or row['active_run_id']:
                raise ConversationError(409, 'retry_unavailable', 'Only the latest failed answer can be retried.')
            return self._start_run(db, id, message_id, key, settings)

    def context(self, owner, id, run_id):
        view = self.get(owner, id)
        current = next((m for m in view['messages'] if m['run'] and m['run']['id'] == run_id), None)
        if not current:
            raise ConversationError(404, 'run_not_found', 'Answer run not found.')
        question = next(m for m in view['messages'] if m['sequence'] == current['sequence'] - 1)
        # Complete pairs only. Never send pending/failed model output or another chat's history.
        pairs, budget = [], 12000
        previous = [m for m in view['messages'] if m['sequence'] < question['sequence']]
        for offset in range(len(previous) - 2, -1, -2):
            pair = previous[offset:offset + 2]
            if len(pair) != 2 or pair[1]['status'] != 'complete' or ((pair[1].get('run') or {}).get('result') or {}).get('outcome') == 'conversational':
                continue
            size = sum(len(m['content']) for m in pair)
            if size > budget or len(pairs) >= 6:
                break
            pairs.append(pair)
            budget -= size
        history = [{'id': m['id'], 'role': m['role'], 'content': m['content']} for pair in reversed(pairs) for m in pair]
        return question['content'], history

    def finish(self, owner, id, run_id, *, result=None, error=None, metrics=None, evaluation_input=None):
        with self.engine.begin() as db:
            row = self._owned(db, owner, id)
            if row['active_run_id'] != run_id:
                return False  # A deleted, expired, or superseded run cannot publish a late answer.
            run = db.execute(select(runs).where(runs.c.id == run_id)).mappings().one()
            status = 'failed' if error else 'complete'
            content = error['message'] if error else result['answer']
            db.execute(update(runs).where(runs.c.id == run_id).values(status=status, result=result,
                       error_code=error['code'] if error else None, metrics=metrics, evaluation_input=evaluation_input, finished_at=self.clock()))
            db.execute(update(messages).where(messages.c.id == run['message_id']).values(status=status, content=content))
            db.execute(update(conversations).where(conversations.c.id == id).values(
                active_run_id=None, lease_expires_at=None, updated_at=self.clock()))
            return True

    def vote(self, owner, id, message_id, helpful):
        with self.engine.begin() as db:
            self._owned(db, owner, id)
            message = db.execute(select(messages).where(messages.c.id == message_id,
                messages.c.conversation_id == id, messages.c.role == 'assistant', messages.c.status == 'complete')).first()
            if not message:
                raise ConversationError(404, 'message_not_found', 'Completed answer not found.')
            db.execute(delete(feedback).where(feedback.c.message_id == message_id))
            db.execute(insert(feedback).values(message_id=message_id, helpful=int(helpful), updated_at=self.clock()))
            db.execute(update(conversations).where(conversations.c.id == id).values(updated_at=self.clock()))

    def cleanup(self):
        with self.engine.begin() as db:
            count = db.execute(delete(conversations).where(conversations.c.updated_at <= self.clock() - RETENTION)).rowcount
            expired = db.execute(delete(sessions).where(sessions.c.expires_at <= self.clock())).rowcount
            return {'expired_conversations': count, 'expired_sessions': expired}
