"""Administrative offline evaluations of saved runs. No HTTP route or automatic per-turn job."""
import time
from sqlalchemy import select, insert, update
from src.relay.storage import runs, messages, conversations, evaluations
from src.relay.conversations import now, uid, RETENTION
from src.relay.answer_evaluation import evaluate, input_digest, EVALUATOR_VERSION
from src.model_requests import ModelRequestError


def list_runs(engine, limit=20, conversation_id=None):
    query = select(runs.c.id, runs.c.conversation_id, runs.c.created_at, runs.c.status).join(
        conversations, conversations.c.id == runs.c.conversation_id).where(conversations.c.updated_at > now() - RETENTION)
    if conversation_id:
        query = query.where(runs.c.conversation_id == conversation_id)
    with engine.connect() as db:
        return [dict(row) for row in db.execute(query.order_by(runs.c.created_at.desc()).limit(limit)).mappings()]


def snapshot_for_run(db, run_id):
    run = db.execute(select(runs).join(conversations, conversations.c.id == runs.c.conversation_id).where(
        runs.c.id == run_id, conversations.c.updated_at > now() - RETENTION)).mappings().first()
    if not run or run['status'] != 'complete' or not run['result']:
        raise ValueError('Select an unexpired, completed answer run.')
    if run['result'].get('outcome') == 'conversational':
        raise ValueError('Local greetings do not require factual evaluation.')
    if run['evaluation_input']:
        return {**run['evaluation_input'], 'snapshot_origin': 'captured_at_generation'}
    # Older runs preserve their delivered answer and cited excerpts, but not all retrieved candidates.
    assistant = db.execute(select(messages).where(messages.c.id == run['message_id'])).mappings().one()
    user = db.execute(select(messages).where(messages.c.conversation_id == run['conversation_id'],
        messages.c.sequence == assistant['sequence'] - 1)).mappings().one()
    ids = (run['metrics'] or {}).get('context_message_ids', [])
    history = []
    if ids:
        history = [{'id':row['id'], 'role':row['role'], 'content':row['content']} for row in db.execute(select(messages).where(
            messages.c.conversation_id == run['conversation_id'], messages.c.id.in_(ids)).order_by(messages.c.sequence)).mappings()]
    return {'question': user['content'], 'history': history, **run['result'],
            'documentation': [], 'snapshot_origin': 'legacy_cited_sources_only',
            'evidence_limit': 'Only the original cited excerpts are available. Do not infer that other documentation was absent from retrieval.'}


def get_evaluation(engine, evaluation_id):
    with engine.connect() as db:
        row = db.execute(select(evaluations).join(runs, runs.c.id == evaluations.c.answer_run_id).join(
            conversations, conversations.c.id == runs.c.conversation_id).where(
            evaluations.c.id == evaluation_id, conversations.c.updated_at > now() - RETENTION)).mappings().first()
        if not row:
            raise ValueError('Evaluation not found or conversation expired/deleted.')
        return dict(row)


def review_run(engine, run_id, provider, settings):
    id, started = uid(), time.monotonic()
    with engine.begin() as db:
        snapshot = snapshot_for_run(db, run_id)
        db.execute(insert(evaluations).values(id=id, answer_run_id=run_id, status='running',
            evaluator_version=EVALUATOR_VERSION, provider=settings.provider, model=settings.model,
            input_snapshot=snapshot, input_sha256=input_digest(snapshot), created_at=now()))
    result, error = None, None
    try:
        result = evaluate(provider, snapshot).model_dump()
    except ModelRequestError as exc:
        error = exc.code
    except Exception:
        error = 'evaluation_invalid'
    with engine.begin() as db:
        changed = db.execute(update(evaluations).where(evaluations.c.id == id).values(
            status='failed' if error else 'complete', result=result, error_code=error,
            finished_at=now(), metrics={'elapsed_seconds':round(time.monotonic()-started, 3),
                                       'calls':getattr(provider, 'calls', [])})).rowcount
        if not changed:
            raise ValueError('The parent conversation was deleted during evaluation; no report was retained.')
    return get_evaluation(engine, id)
