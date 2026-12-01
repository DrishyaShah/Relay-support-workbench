"""Conversation schema and lazy PostgreSQL engine."""
import os
from functools import lru_cache
from sqlalchemy import (MetaData, Table, Column, String, Integer, BigInteger, Text, DateTime,
                        ForeignKey, UniqueConstraint, CheckConstraint, JSON, Boolean, Index, create_engine, event)
from dotenv import load_dotenv
from src.relay.dataset import ROOT

metadata = MetaData()
sessions = Table('relay_visitor_sessions', metadata,
    Column('id', String(36), primary_key=True),
    Column('token_hash', String(64), nullable=False, unique=True),
    Column('created_at', DateTime(timezone=True), nullable=False),
    Column('expires_at', DateTime(timezone=True), nullable=False))
conversations = Table('relay_conversations', metadata,
    Column('id', String(36), primary_key=True),
    Column('session_id', String(36), ForeignKey(sessions.c.id, ondelete='CASCADE'), nullable=False),
    Column('title', String(100), nullable=False),
    Column('created_at', DateTime(timezone=True), nullable=False),
    Column('updated_at', DateTime(timezone=True), nullable=False),
    Column('next_sequence', Integer, nullable=False),
    Column('active_run_id', String(36)),
    Column('lease_expires_at', DateTime(timezone=True)))
messages = Table('relay_messages', metadata,
    Column('id', String(36), primary_key=True),
    Column('conversation_id', String(36), ForeignKey(conversations.c.id, ondelete='CASCADE'), nullable=False),
    Column('sequence', Integer, nullable=False),
    Column('role', String(10), nullable=False),
    Column('content', Text, nullable=False),
    Column('status', String(12), nullable=False),
    Column('client_request_id', String(36)),
    Column('created_at', DateTime(timezone=True), nullable=False),
    UniqueConstraint('conversation_id', 'sequence', name='uq_relay_message_sequence'),
    UniqueConstraint('conversation_id', 'client_request_id', name='uq_relay_client_request'),
    CheckConstraint("role in ('user','assistant')", name='ck_relay_message_role'),
    CheckConstraint("status in ('complete','pending','failed')", name='ck_relay_message_status'))
runs = Table('relay_answer_runs', metadata,
    Column('id', String(36), primary_key=True),
    Column('conversation_id', String(36), ForeignKey(conversations.c.id, ondelete='CASCADE'), nullable=False),
    Column('message_id', String(36), ForeignKey(messages.c.id, ondelete='CASCADE'), nullable=False),
    Column('request_key', String(36), nullable=False),
    Column('attempt', Integer, nullable=False),
    Column('status', String(12), nullable=False),
    Column('provider', String(32), nullable=False),
    Column('model', String(128), nullable=False),
    Column('created_at', DateTime(timezone=True), nullable=False),
    Column('finished_at', DateTime(timezone=True)),
    Column('result', JSON),
    Column('error_code', String(64)),
    Column('metrics', JSON),
    Column('evaluation_input', JSON),
    UniqueConstraint('conversation_id', 'request_key', name='uq_relay_run_request'),
    UniqueConstraint('message_id', 'attempt', name='uq_relay_run_attempt'),
    CheckConstraint("status in ('pending','complete','failed')", name='ck_relay_run_status'))
feedback = Table('relay_message_feedback', metadata,
    Column('message_id', String(36), ForeignKey(messages.c.id, ondelete='CASCADE'), primary_key=True),
    Column('helpful', Integer, nullable=False),
    Column('updated_at', DateTime(timezone=True), nullable=False),
    CheckConstraint('helpful in (0,1)', name='ck_relay_feedback_value'))
evaluations = Table('relay_answer_evaluations', metadata,
    Column('id', String(36), primary_key=True),
    Column('answer_run_id', String(36), ForeignKey(runs.c.id, ondelete='CASCADE'), nullable=False),
    Column('status', String(12), nullable=False),
    Column('evaluator_version', String(64), nullable=False),
    Column('provider', String(32), nullable=False),
    Column('model', String(128), nullable=False),
    Column('input_snapshot', JSON, nullable=False),
    Column('input_sha256', String(64), nullable=False),
    Column('created_at', DateTime(timezone=True), nullable=False),
    Column('finished_at', DateTime(timezone=True)),
    Column('result', JSON),
    Column('error_code', String(64)),
    Column('metrics', JSON),
    CheckConstraint("status in ('running','complete','failed')", name='ck_relay_evaluation_status'))
support_cases = Table('relay_support_cases', metadata,
    Column('id', String(36), primary_key=True),
    Column('conversation_id', String(36), ForeignKey(conversations.c.id, ondelete='CASCADE'), nullable=False),
    Column('title', String(100), nullable=False),
    Column('created_at', DateTime(timezone=True), nullable=False),
    Column('description', Text),
    Column('transcript', JSON, nullable=False),
    UniqueConstraint('conversation_id', name='uq_relay_case_conversation'))
support_demo_cases = Table('relay_support_demo_cases', metadata,
    Column('case_id', String(36), ForeignKey(support_cases.c.id, ondelete='CASCADE'), primary_key=True),
    Column('snapshot_id', String(64), nullable=False),
    Column('fixture_case_id', String(64), nullable=False),
    UniqueConstraint('snapshot_id', 'fixture_case_id', name='uq_relay_demo_fixture_case'))
staff_users = Table('relay_staff_users', metadata,
    Column('id', String(36), primary_key=True),
    Column('email', String(254), nullable=False, unique=True),
    Column('password_hash', String(100), nullable=False),
    Column('active', Boolean, nullable=False))
staff_sessions = Table('relay_staff_sessions', metadata,
    Column('token_hash', String(64), primary_key=True),
    Column('staff_id', String(36), ForeignKey(staff_users.c.id, ondelete='CASCADE'), nullable=False),
    Column('expires_at', DateTime(timezone=True), nullable=False))
golden_runs = Table('relay_golden_runs', metadata,
    Column('id', String(36), primary_key=True),
    Column('status', String(12), nullable=False),
    Column('active_slot', Integer, unique=True),
    Column('created_at', DateTime(timezone=True), nullable=False),
    Column('deadline', DateTime(timezone=True), nullable=False),
    Column('config', JSON, nullable=False),
    Column('result', JSON),
    Column('error_code', String(64)),
    CheckConstraint("status in ('running','complete','failed')", name='ck_relay_golden_status'))
rate_limits = Table('relay_rate_limits', metadata,
    Column('key', String(100), primary_key=True),
    Column('window_start', BigInteger, nullable=False),
    Column('used', Integer, nullable=False))
Index('ix_relay_rate_limits_window', rate_limits.c.window_start)
Index('ix_relay_staff_sessions_staff', staff_sessions.c.staff_id)
Index('ix_relay_evaluation_run_created', evaluations.c.answer_run_id, evaluations.c.created_at)
Index('ix_relay_conversation_owner_activity', conversations.c.session_id, conversations.c.updated_at)
Index('ix_relay_run_message_created', runs.c.message_id, runs.c.created_at)
Index('ix_relay_session_expiry', sessions.c.expires_at)


def database_url():
    load_dotenv(ROOT / '.env')
    return os.getenv('RELAY_DATABASE_URL', 'postgresql+psycopg2://relay:relay_local_only@127.0.0.1:5433/relay')


def make_engine(url):
    engine = create_engine(url, pool_pre_ping=True,
                           connect_args={'connect_timeout': 3} if str(url).startswith('postgresql') else {'check_same_thread': False})
    if engine.dialect.name == 'sqlite':
        @event.listens_for(engine, 'connect')
        def foreign_keys(connection, record):
            connection.execute('PRAGMA foreign_keys=ON')
    return engine


@lru_cache(maxsize=1)
def get_engine():
    return make_engine(database_url())
