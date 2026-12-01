"""Run on migrated SQLite and, when configured, an isolated PostgreSQL schema."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import uuid
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, func, text
from fastapi.testclient import TestClient
from src.relay.dataset import ROOT
from src.relay.storage import make_engine, metadata, sessions, conversations, messages, runs, feedback
from src.relay.conversations import ConversationStore, ConversationError
from src.relay.providers import ProviderSettings

SETTINGS = ProviderSettings('groq', 'test-model', 'unused', 'test-key', 1)
RESULT = {'outcome': 'answered', 'answer': 'Routine overlap lasts 24 hours. [1]', 'sources': [], 'review': 'accepted'}


def key(): return str(uuid.uuid4())


@pytest.fixture(params=['sqlite', 'postgres'])
def repository(request, tmp_path):
    schema = None
    if request.param == 'postgres':
        url = os.getenv('RELAY_TEST_DATABASE_URL')
        if not url:
            pytest.skip('Set RELAY_TEST_DATABASE_URL to run PostgreSQL integration checks')
        from sqlalchemy.engine import make_url
        admin = make_engine(url)
        schema = 'relay_test_' + uuid.uuid4().hex
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA {schema}'))
        engine = make_engine(make_url(url).update_query_dict({'options': f'-csearch_path={schema}'}))
    else:
        engine = make_engine(f'sqlite:///{tmp_path}/relay.sqlite3')
    config = Config(str(ROOT / 'alembic.ini'))
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 'head')
    clock = [datetime(2026, 11, 20, tzinfo=timezone.utc)]
    store = ConversationStore(engine, clock=lambda: clock[0])
    store.test_clock = clock
    yield store
    engine.dispose()
    if schema:
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def identity(store):
    owner, token = store.session(create=True)
    return owner, token, store.create(owner)['id']


def count(store, table):
    with store.engine.connect() as connection:
        return connection.execute(select(func.count()).select_from(table)).scalar_one()


def test_migration_and_persistence_across_repository_instances(repository):
    owner, token, id = identity(repository)
    request = key()
    run = repository.begin(owner, id, 'Overlap?', request, None, SETTINGS)
    repository.finish(owner, id, run, result=RESULT)
    restarted = ConversationStore(repository.engine, clock=repository.clock)
    assert restarted.session(token)[0] == owner
    view = restarted.get(owner, id)
    assert [m['role'] for m in view['messages']] == ['user', 'assistant']
    assert view['messages'][1]['run']['result'] == RESULT
    assert restarted.begin(owner, id, 'Overlap?', request, None, SETTINGS) is None
    assert count(repository, messages) == 2


def test_duplicate_requests_conflicts_and_context_are_isolated(repository):
    owner, _, id = identity(repository)
    request = key()
    run = repository.begin(owner, id, 'Routine rotation overlap?', request, None, SETTINGS)
    assert repository.begin(owner, id, 'Routine rotation overlap?', request, None, SETTINGS) is None
    with pytest.raises(ConversationError, match='different question'):
        repository.begin(owner, id, 'Different', request, None, SETTINGS)
    with pytest.raises(ConversationError, match='already being prepared'):
        repository.begin(owner, id, 'Other question', key(), None, SETTINGS)
    repository.finish(owner, id, run, result=RESULT)
    tail = repository.get(owner, id)['messages'][-1]['id']
    with pytest.raises(ConversationError, match='another tab'):
        repository.begin(owner, id, 'Emergency?', key(), None, SETTINGS)
    followup = repository.begin(owner, id, 'What about emergency?', key(), tail, SETTINGS)
    question, history = repository.context(owner, id, followup)
    assert question == 'What about emergency?'
    assert [m['role'] for m in history] == ['user', 'assistant']
    other = repository.create(owner)['id']
    another_run = repository.begin(owner, other, 'What about emergency?', key(), None, SETTINGS)
    assert repository.context(owner, other, another_run)[1] == []


def test_failed_turn_retry_is_idempotent_and_keeps_attempt_history(repository):
    owner, _, id = identity(repository)
    run = repository.begin(owner, id, 'Overlap?', key(), None, SETTINGS)
    repository.finish(owner, id, run, error={'code': 'timeout', 'message': 'Timed out'})
    assistant = repository.get(owner, id)['messages'][-1]
    retry_key = key()
    retry = repository.retry(owner, id, assistant['id'], retry_key, SETTINGS)
    assert repository.retry(owner, id, assistant['id'], retry_key, SETTINGS) is None
    assert repository.finish(owner, id, run, result=RESULT) is False
    repository.finish(owner, id, retry, result=RESULT)
    assert repository.retry(owner, id, assistant['id'], retry_key, SETTINGS) is None
    view = repository.get(owner, id)
    assert view['messages'][-1]['id'] == assistant['id']
    assert view['messages'][-1]['status'] == 'complete'
    assert count(repository, messages) == 2 and count(repository, runs) == 2
    repository.vote(owner, id, assistant['id'], False)
    repository.vote(owner, id, assistant['id'], True)
    assert repository.get(owner, id)['messages'][-1]['helpful'] is True
    repository.remove(owner, id)
    assert all(count(repository, table) == 0 for table in [conversations, messages, runs, feedback])


def test_interrupted_run_recovers_and_cannot_publish_a_late_answer(repository):
    owner, _, id = identity(repository)
    run = repository.begin(owner, id, 'Overlap?', key(), None, SETTINGS)
    repository.test_clock[0] += timedelta(seconds=22)
    recovered = repository.get(owner, id)
    assert recovered['active_run_id'] is None
    assert recovered['messages'][-1]['run']['error_code'] == 'interrupted'
    assert recovered['messages'][-1]['status'] == 'failed'
    retry = repository.retry(owner, id, recovered['messages'][-1]['id'], key(), SETTINGS)
    assert repository.finish(owner, id, run, result=RESULT) is False
    assert repository.finish(owner, id, retry, result=RESULT)


def test_concurrent_submissions_only_append_one_turn(repository):
    owner, _, id = identity(repository)
    def submit(_):
        try:
            return repository.begin(owner, id, 'Overlap?', key(), None, SETTINGS)
        except ConversationError as exc:
            assert exc.code == 'conversation_busy'
            return None
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(submit, range(2)))
    assert len([run for run in results if run]) == 1
    assert count(repository, messages) == 2


def test_inactive_chats_and_sessions_expire_at_exact_boundary(repository):
    owner, token, id = identity(repository)
    repository.test_clock[0] += timedelta(days=30)
    assert repository.list(owner) == []
    with pytest.raises(ConversationError, match='expired'):
        repository.get(owner, id)
    with pytest.raises(ConversationError, match='browser session'):
        repository.session(token)
    assert repository.cleanup() == {'expired_conversations': 1, 'expired_sessions': 1}
    assert count(repository, conversations) == 0


def test_context_is_bounded_and_omits_failed_pairs(repository):
    owner, _, id = identity(repository)
    parent = None
    for turn in range(8):
        run = repository.begin(owner, id, f'Question {turn}', key(), parent, SETTINGS)
        repository.finish(owner, id, run, result=RESULT)
        parent = repository.get(owner, id)['messages'][-1]['id']
    run = repository.begin(owner, id, 'Latest', key(), parent, SETTINGS)
    _, history = repository.context(owner, id, run)
    assert len(history) == 12 and history[0]['content'] == 'Question 2'


def test_api_session_cookie_ownership_feedback_and_csrf(repository, monkeypatch):
    from src.relay import api, conversation_api
    api.app.dependency_overrides[conversation_api.store] = lambda: repository
    monkeypatch.setattr(api.ProviderSettings, 'from_env', lambda: SETTINGS)
    class Service:
        provider = type('Provider', (), {'calls': []})()
        def answer(self, question, *, history): return RESULT
    monkeypatch.setattr(api, 'answer_service', lambda: Service())
    alice, bob = TestClient(api.app), TestClient(api.app)
    try:
        session = alice.post('/api/session')
        assert session.status_code == 200
        assert 'HttpOnly' in session.headers['set-cookie'] and 'SameSite=strict' in session.headers['set-cookie']
        assert 'no-store' in session.headers['cache-control']
        assert 'token' not in session.text
        assert TestClient(api.app).get('/api/conversations').status_code == 401
        bob.post('/api/session')
        id = alice.post('/api/conversations').json()['id']
        view = alice.post(f'/api/conversations/{id}/messages', json={
            'question': 'Overlap?', 'client_request_id': key(), 'parent_message_id': None}).json()
        message = view['messages'][-1]['id']
        assert view['messages'][-1]['status'] == 'complete'
        assert bob.get('/api/conversations').json() == []
        assert bob.get(f'/api/conversations/{id}').status_code == 404
        assert bob.delete(f'/api/conversations/{id}').status_code == 404
        assert bob.put(f'/api/conversations/{id}/messages/{message}/feedback', json={'helpful': False}).status_code == 404
        assert bob.post(f'/api/conversations/{id}/messages/{message}/retry', json={'client_request_id': key()}).status_code == 404
        assert bob.post(f'/api/conversations/{id}/messages', json={
            'question':'Steal', 'client_request_id': key(), 'parent_message_id': None}).status_code == 404
        assert alice.put(f'/api/conversations/{id}/messages/{message}/feedback', json={'helpful': False}).status_code == 200
        assert alice.get(f'/api/conversations/{id}').json()['messages'][-1]['helpful'] is False
        assert alice.post('/api/conversations', headers={'origin': 'https://evil.test'}).status_code == 403
        assert alice.delete(f'/api/conversations/{id}').status_code == 204
        assert alice.get(f'/api/conversations/{id}').status_code == 404
    finally:
        api.app.dependency_overrides.clear()


def test_social_turns_persist_without_provider_and_do_not_displace_topic_context(repository, monkeypatch):
    from src.relay import api, conversation_api
    api.app.dependency_overrides[conversation_api.store] = lambda: repository
    monkeypatch.setattr(api.ProviderSettings, 'from_env', lambda: ProviderSettings('groq', 'test', 'unused', '', 1))
    def forbidden(): raise AssertionError('A greeting must not construct the AI service')
    monkeypatch.setattr(api, 'answer_service', forbidden)
    client = TestClient(api.app)
    try:
        client.post('/api/session')
        id = client.post('/api/conversations').json()['id']
        response = client.post(f'/api/conversations/{id}/messages', json={
            'question':'Hi!', 'client_request_id':key(), 'parent_message_id':None})
        assert response.status_code == 200
        view = response.json()
        greeting = view['messages'][-1]
        assert greeting['status'] == 'complete'
        assert greeting['run']['result']['outcome'] == 'conversational'
        assert greeting['run']['metrics']['calls'] == []
        # The stored greeting is UI history but not factual model context for the first real question.
        with repository.engine.connect() as db:
            owner = db.execute(select(conversations.c.session_id).where(conversations.c.id == id)).scalar_one()
        run = repository.begin(owner, id, 'What is a signing secret?', key(), greeting['id'], SETTINGS)
        assert repository.context(owner, id, run)[1] == []
    finally:
        api.app.dependency_overrides.clear()


def evaluation_snapshot():
    return {'question':'Does every failure keep retrying?', 'history':[], 'response_style':'direct',
            'outcome':'answered','answer':'All failures retry until success. [1]',
            'sources':[{'number':1,'article_id':'RL-07','chunk_id':'old-hash','version':'old-version',
                        'excerpt':'401/403 needs attention and is not automatically repeated.'}],
            'documentation':[{'reference':'S1','content':'401/403 needs attention and is not automatically repeated.'}]}


def evaluation_result():
    quality = {'assessment':'good','explanation':'Clear and relevant wording'}
    return {'factual_support':'unsupported','findings':[{'claim':'All failures retry until success.',
        'cited_sources':[1],'support':'unsupported','explanation':'The saved excerpt excludes 401/403.'}],
        'relevance':quality,'clarity':quality,'completeness':{'assessment':'needs_improvement','explanation':'Missing retry exceptions'},
        'adaptation':{'assessment':'not_applicable','explanation':'First turn'},'suggested_changes':['Qualify eligible retry failures.']}


def test_offline_review_persists_findings_without_changing_the_answer(repository):
    from src.relay.evaluation_store import review_run, get_evaluation
    from src.relay.storage import evaluations
    from src.relay.answer_evaluation import markdown_report
    owner, _, id = identity(repository)
    run = repository.begin(owner,id,'Does every failure keep retrying?',key(),None,SETTINGS)
    snapshot = evaluation_snapshot()
    original = {'outcome':'answered','answer':snapshot['answer'],'sources':snapshot['sources'],'review':'not_run'}
    repository.finish(owner,id,run,result=original,evaluation_input=snapshot)
    class Reviewer:
        calls = []
        def generate(self,schema,payload):
            import json
            received = json.loads(payload[1]['content'])
            assert received['sources'][0]['version'] == 'old-version'
            return schema.model_validate(evaluation_result())
    record = review_run(repository.engine,run,Reviewer(),SETTINGS)
    assert record['status'] == 'complete'
    assert record['result']['factual_support'] == 'unsupported'
    assert record['result']['clarity']['assessment'] == 'good'
    assert record['input_snapshot']['snapshot_origin'] == 'captured_at_generation'
    assert 'Qualify eligible retry failures.' in markdown_report(record)
    assert get_evaluation(repository.engine,record['id'])['input_sha256'] == record['input_sha256']
    view = repository.get(owner,id)
    assert view['messages'][-1]['content'] == original['answer']
    assert view['messages'][-1]['run']['result'] == original
    assert 'evaluation_input' not in view['messages'][-1]['run']
    assert count(repository,evaluations) == 1
    assert 'evaluations' not in view['messages'][-1]['run']
    repository.remove(owner,id)
    assert count(repository,evaluations) == 0


def test_failed_offline_review_records_operational_failure_not_a_bad_answer(repository):
    from src.relay.evaluation_store import review_run
    from src.model_requests import ModelRequestError
    owner, _, id = identity(repository)
    run = repository.begin(owner,id,'Overlap?',key(),None,SETTINGS)
    repository.finish(owner,id,run,result=RESULT,evaluation_input=evaluation_snapshot())
    class Unavailable:
        calls = []
        def generate(self,*args): raise ModelRequestError('rate_limited','Quota reached',1,http_status=429)
    record = review_run(repository.engine,run,Unavailable(),SETTINGS)
    assert record['status'] == 'failed' and record['error_code'] == 'rate_limited'
    assert record['result'] is None
    assert repository.get(owner,id)['messages'][-1]['status'] == 'complete'


def test_legacy_run_review_uses_original_cited_excerpts_and_marks_missing_context(repository):
    from src.relay.evaluation_store import snapshot_for_run
    owner, _, id = identity(repository)
    run = repository.begin(owner,id,'Old question',key(),None,SETTINGS)
    repository.finish(owner,id,run,result=RESULT)
    with repository.engine.connect() as db:
        snapshot = snapshot_for_run(db,run)
    assert snapshot['snapshot_origin'] == 'legacy_cited_sources_only'
    assert snapshot['question'] == 'Old question'
    assert snapshot['answer'] == RESULT['answer']
    assert snapshot['documentation'] == []
    assert 'Only the original cited excerpts' in snapshot['evidence_limit']


def test_customer_share_creates_one_staff_only_snapshot(repository):
    from src.relay.api import app
    from src.relay.conversation_api import store
    from src.relay.staff import provision_staff, deactivate_staff

    login = {'email': 'engineer@example.test', 'password': 'local only staff test passphrase'}
    other_login = {'email': 'second@example.test', 'password': 'another local test passphrase'}
    provision_staff(repository.engine, **login)
    provision_staff(repository.engine, **other_login)
    owner, token, conversation = identity(repository)
    foreign_owner, foreign_token, foreign_chat = identity(repository)
    unrelated = repository.begin(owner, conversation, 'An unrelated private question', key(), None, SETTINGS)
    repository.finish(owner, conversation, unrelated, result=RESULT)
    earlier = repository.get(owner, conversation)['messages'][-1]['id']
    repository.begin(foreign_owner, foreign_chat, 'Other chat', key(), None, SETTINGS)
    foreign_answer = repository.get(foreign_owner, foreign_chat)['messages'][-1]['id']
    run = repository.begin(owner, conversation, 'How long is the overlap?', key(), earlier, SETTINGS)
    source = {'number': 1, 'article_id': 'RL-06', 'title': 'Rotate signing secrets',
              'excerpt': 'The overlap is 24 hours.', 'revision': 1}
    repository.finish(owner, conversation, run, result={**RESULT, 'sources': [source]},
                      evaluation_input={'private': 'evaluation input'})
    last = repository.get(owner, conversation)['messages'][-1]['id']
    repository.vote(owner, conversation, last, False)
    route = f'/api/conversations/{conversation}/share'
    request_body = {
        'preview_version': repository.get(owner, conversation)['support_preview_version'],
        'focus_message_id': last,
        'answer_ids': [last],
        'description': '  Still seeing outbound failures.  ',
    }

    app.dependency_overrides[store] = lambda: repository
    try:
        with TestClient(app) as customer, TestClient(app) as foreign, TestClient(app) as staff:
            customer.cookies.set('relay_visitor', token)
            foreign.cookies.set('relay_visitor', foreign_token)
            assert foreign.post(route, json=request_body).status_code == 404
            assert customer.post(route, json={**request_body, 'answer_ids': [foreign_answer, last]}).status_code == 422
            repository.vote(owner, conversation, last, True)
            assert customer.post(route, json=request_body).status_code == 409
            repository.vote(owner, conversation, last, False)
            assert customer.post(route, json=request_body,
                                 headers={'Origin': 'https://example.test'}).status_code == 403
            created = customer.post(route, json=request_body)
            assert created.status_code == 200
            case_id = created.json()['case_id']
            assert customer.post(route, json=request_body).json() == {'case_id': case_id}
            assert customer.get(f'/api/conversations/{conversation}').json()['support_case_id'] == case_id

            case_path = f'/api/support/cases/{case_id}'
            assert customer.get('/api/support/cases').status_code == 401
            assert customer.get(case_path).status_code == 401
            assert staff.post('/api/support/session', json={**login, 'password': 'invalid'}).status_code == 401
            signed_in = staff.post('/api/support/session', json=login)
            assert signed_in.json() == {'email': login['email']}
            assert 'HttpOnly' in signed_in.headers['set-cookie']
            assert 'Path=/api/support' in signed_in.headers['set-cookie']
            assert staff.get('/api/support/session').json() == {'email': login['email']}
            assert staff.get('/api/support/cases').json()[0]['title'] == 'How long is the overlap?'
            assert staff.get(f'/api/conversations/{conversation}').status_code == 401

            repository.vote(owner, conversation, last, True)
            later = repository.begin(owner, conversation, 'New private follow-up', key(), last, SETTINGS)
            repository.finish(owner, conversation, later, result=RESULT)
            response = staff.get(case_path)
            assert response.status_code == 200
            assert response.headers['cache-control'] == 'no-store'
            assert response.json()['demo_delivery'] is None
            unavailable = staff.get(f'{case_path}/deliveries/del_northstar')
            assert unavailable.status_code == 404
            assert unavailable.json()['detail']['code'] == 'delivery_context_unavailable'
            assert response.json()['description'] == 'Still seeing outbound failures.'
            snapshot = response.json()['transcript']
            assert len(snapshot) == 2
            assert snapshot[1]['sources'] == [source]
            assert snapshot[1]['helpful'] is False
            assert snapshot[1]['focused'] is True
            assert 'evaluation_input' not in response.text
            assert 'An unrelated private question' not in response.text
            assert 'New private follow-up' not in response.text

            prior_cookie = staff.cookies.get('relay_staff')
            assert staff.delete('/api/support/session').status_code == 204
            assert staff.get(case_path, headers={'Cookie': f'relay_staff={prior_cookie}'}).status_code == 401
            assert staff.post('/api/support/session', json=login).status_code == 200
            deactivate_staff(repository.engine, login['email'])
            assert staff.get(case_path).status_code == 401
            assert staff.post('/api/support/session', json=login).status_code == 401
            assert staff.post('/api/support/session', json=other_login).status_code == 200
            assert staff.get(case_path).status_code == 200
            assert customer.delete(f'/api/conversations/{conversation}').status_code == 204
            assert staff.get(case_path).status_code == 404
    finally:
        app.dependency_overrides.pop(store)


def test_delivery_inspection_is_staff_only_and_uses_the_seeded_case_workspace(repository, monkeypatch):
    import json
    from src.relay import support_api
    from sqlalchemy import update
    from src.relay.api import app
    from src.relay.conversation_api import store
    from src.relay.demo_cases import seed_demo_cases
    from src.relay.staff import provision_staff
    from src.relay.storage import support_cases, support_demo_cases

    case_ids = seed_demo_cases(repository.engine, clock=repository.clock)
    with repository.engine.begin() as db:
        db.execute(update(support_cases).where(support_cases.c.id == case_ids['case_northstar'])
                   .values(description='Old demo case wording'))
    assert seed_demo_cases(repository.engine, clock=repository.clock) == case_ids
    assert count(repository, support_demo_cases) == 3
    login = {'email': 'inspector@example.test', 'password': 'local only staff test passphrase'}
    provision_staff(repository.engine, **login)
    monkeypatch.setitem(app.dependency_overrides, store, lambda: repository)

    def case_path(workspace):
        return f"/api/support/cases/{case_ids[f'case_{workspace}']}"

    def delivery_path(workspace, delivery_id):
        return f'{case_path(workspace)}/deliveries/{delivery_id}'

    prompts = []

    class TestProvider:
        calls = []

        def generate(self, schema, messages):
            prompts.append(json.loads(messages[1]['content']))
            return {
                'additional_check': 'none',
            }

    def no_retriever():
        pytest.fail('Curated diagnosis should read its citations without embedding search')

    monkeypatch.setattr(support_api.ProviderSettings, 'from_env', lambda: SETTINGS)
    monkeypatch.setattr(support_api, 'OpenAICompatibleProvider', lambda settings: TestProvider())
    monkeypatch.setattr(support_api, 'get_retriever', no_retriever)

    with TestClient(app) as client:
        northstar = delivery_path('northstar', 'del_northstar')
        diagnose = f'{northstar}/diagnosis'
        assert client.post(diagnose).status_code == 401
        assert not prompts
        assert client.get(northstar).status_code == 401
        assert client.post('/api/support/session', json=login).status_code == 200
        assert len(client.get('/api/support/cases').json()) == 3
        northstar_case = client.get(case_path('northstar')).json()
        assert northstar_case['demo_delivery'] == {'suggested_id': 'del_northstar'}
        assert northstar_case['description'].startswith('We started a signing-secret rotation')

        response = client.get(northstar)
        assert response.status_code == 200
        assert response.headers['cache-control'] == 'no-store'
        delivery = response.json()
        assert delivery['status'] == 'needs_attention'
        assert delivery['failure_code'] == 'SIGNATURE_INVALID'
        assert delivery['next_attempt_at'] is None
        assert delivery['observed_at'] == '2026-01-15T10:15:00Z'
        assert delivery['attempts'][0]['http_status'] == 401
        assert set(delivery['attempts'][0]) == {
            'number', 'mode', 'started_at', 'duration_ms', 'http_status', 'failure_code',
        }
        assert set(delivery) == {
            'delivery_id', 'resource_version', 'observed_at', 'event_id', 'event_type',
            'endpoint_name', 'status', 'failure_code', 'next_attempt_at', 'attempts',
        }

        cedar = client.get(delivery_path('cedar', 'del_cedar')).json()
        assert cedar['attempts'][0]['http_status'] == 429
        assert cedar['next_attempt_at'] == '2026-01-15T10:16:33Z'
        beacon = client.get(delivery_path('beacon', 'del_beacon')).json()
        assert beacon['attempts'][0]['http_status'] is None
        assert beacon['attempts'][0]['failure_code'] == 'RECEIVER_TIMEOUT'
        cross_workspace = client.get(delivery_path('northstar', 'del_cedar'))
        unknown = client.get(delivery_path('northstar', 'del_missing'))
        assert cross_workspace.status_code == unknown.status_code == 404
        assert cross_workspace.json() == unknown.json()

        foreign_diagnosis = client.post(f"{delivery_path('northstar', 'del_cedar')}/diagnosis")
        assert foreign_diagnosis.status_code == 404
        assert foreign_diagnosis.json() == unknown.json()
        assert client.post(f"{delivery_path('northstar', 'del_northstar_previous')}/diagnosis").status_code == 422
        assert not prompts
        result = client.post(diagnose)
        assert result.status_code == 200
        assert result.headers['cache-control'] == 'no-store'
        assert result.json()['assessment']['references'] == ['S1']
        assert result.json()['sources'][0]['article_id'] == 'RL-07'
        assert 'HTTP 401' in result.json()['observation']
        assert 'No automatic retry' in result.json()['observation']
        assert 'does not retry' in result.json()['assessment']['text']
        assert 'does not establish' in result.json()['unknowns'][0]
        assert len(prompts) == 1
        assert prompts[0]['D1'] == {
            'event_id': delivery['event_id'],
            'delivery_state': 'needs_attention',
            'http_status': 401,
            'recorded_failure': 'SIGNATURE_INVALID',
            'automatic_retry_scheduled': False,
        }
        assert 'ground_truth' not in str(prompts)

        with repository.engine.begin() as db:
            conversation_id = db.execute(select(support_cases.c.conversation_id).where(
                support_cases.c.id == case_ids['case_northstar'])).scalar_one()
            db.execute(update(conversations).where(conversations.c.id == conversation_id)
                       .values(updated_at=repository.clock() - timedelta(days=31)))
        assert client.post(diagnose).status_code == 404
        assert len(prompts) == 1
        assert client.get(northstar).status_code == 404
        assert seed_demo_cases(repository.engine, clock=repository.clock) == case_ids
        assert client.get(northstar).status_code == 200


def test_staff_golden_runs_are_paired_persisted_and_bounded(repository, monkeypatch):
    import json
    from src.relay import golden_evaluation as golden
    from src.relay.api import app
    from src.relay.conversation_api import store
    from src.relay.staff import provision_staff

    monkeypatch.setitem(app.dependency_overrides, store, lambda: repository)
    monkeypatch.setattr(ProviderSettings, 'from_env', lambda: SETTINGS)
    monkeypatch.setenv('RELAY_EVAL_MODELS', 'candidate-model')
    events = []

    class Provider:
        def __init__(self, settings, *, max_completion_tokens):
            assert max_completion_tokens == golden.COMPLETION_CAP
            self.model, self.calls = settings.model, []

        def generate(self, schema, messages):
            payload = json.loads(messages[1]['content'])
            events.append((self.model, schema.__name__, payload))
            if schema is golden.ContentReview:
                assert 'model' not in payload
                return {
                    'supported_by_citations': True, 'required_facts_present': True,
                    'forbidden_claim_absent': True, 'explanation': 'Reviewed against the fixture.',
                }
            if schema.__name__ == 'FollowUpQuery':
                return {'search_query': 'emergency revocation', 'response_style': 'direct'}
            if 'refund' in payload['question']:
                return {'disposition': 'needs_support', 'message': '', 'claims': []}
            return {'disposition': 'answered', 'message': '',
                    'claims': [{'text': 'Synthetic answer.', 'chunk_ids': ['S1']}]}

    monkeypatch.setattr(golden, 'OpenAICompatibleProvider', Provider)
    monkeypatch.setattr(golden, 'get_retriever', lambda: pytest.fail('Fixed evidence must bypass search'))
    login = {'email': 'eval-test@example.test', 'password': 'local evaluation tests passphrase'}
    provision_staff(repository.engine, **login)

    with TestClient(app) as client:
        path = '/api/support/evaluations'
        body = {'request_id': key(), 'candidate_model': 'candidate-model',
                'mode': 'fixed_evidence', 'split': 'development'}
        assert client.get(path + '/options').status_code == 401
        assert client.post(path, json=body).status_code == 401
        assert not events
        assert client.post('/api/support/session', json=login).status_code == 200
        assert client.get(path + '/options').json()['models'] == ['test-model', 'candidate-model']
        assert client.post(path, json=body, headers={'Origin': 'https://other.invalid'}).status_code == 403
        assert client.post(path, json={**body, 'candidate_model': 'unknown'}).status_code == 422
        response = client.post(path, json=body)
        assert response.status_code == 202
        assert response.headers['cache-control'] == 'no-store'
        record = client.get(path + '/' + body['request_id']).json()
        assert record['status'] == 'complete'
        assert record['config']['max_provider_attempts'] == 20
        assert client.get(path).json()[0]['id'] == body['request_id']
        assert len(events) == 10
        for row in record['result']['cases']:
            a, b = row['baseline'], row['candidate']
            assert a['routing_pass'] and b['routing_pass']
            assert a['retrieved'] == b['retrieved']
            assert a['evidence_covered'] is b['evidence_covered'] is None
        assert all(name != 'FollowUpQuery' for _, name, _ in events)
        assert all(model == 'test-model' for model, name, _ in events if name == 'ContentReview')
        assert client.post(path, json=body).status_code == 202
        assert len(events) == 10
        assert client.post(path, json={**body, 'split': 'holdout'}).status_code == 409
        assert client.get(path + '/' + key()).status_code == 404

        class Retriever:
            def search(self, question):
                return golden.passages()[:1]

        monkeypatch.setattr(golden, 'get_retriever', Retriever)
        full = {**body, 'request_id': key(), 'mode': 'full_pipeline'}
        assert client.post(path, json=full).status_code == 202
        record = client.get(path + '/' + full['request_id']).json()
        assert record['config']['max_provider_attempts'] == 24
        overview, followup, unsupported = record['result']['cases']
        assert overview['baseline']['evidence_covered'] is True
        assert followup['candidate']['evidence_covered'] is False
        assert unsupported['candidate']['evidence_covered'] is None
        assert sum(name == 'FollowUpQuery' for _, name, _ in events) == 2


def test_golden_run_expiration_releases_the_budget_slot(repository, monkeypatch):
    from src.relay import golden_evaluation as golden

    monkeypatch.setenv('RELAY_EVAL_MODELS', '')
    stamp = repository.test_clock[0]
    monkeypatch.setattr(golden, 'now', lambda: repository.test_clock[0])
    engine = repository.engine
    old, new = key(), key()
    assert golden.start_run(engine, old, SETTINGS, SETTINGS.model, 'fixed_evidence', 'holdout')[0]
    with pytest.raises(ConversationError) as error:
        golden.start_run(engine, new, SETTINGS, SETTINGS.model, 'fixed_evidence', 'holdout')
    assert error.value.status == 409
    repository.test_clock[0] = stamp + golden.RUN_LEASE
    assert golden.start_run(engine, new, SETTINGS, SETTINGS.model, 'fixed_evidence', 'holdout')[0]
    assert golden.run_record(engine, old)['error_code'] == 'run_interrupted'


def test_public_limits_are_shared_across_stateless_turns_and_retries(repository, monkeypatch):
    from src.relay.api import app
    from src.relay import api
    from src.relay.conversation_api import store

    monkeypatch.setattr('src.relay.rate_limits.time', lambda: 120.0)
    monkeypatch.setitem(app.dependency_overrides, store, lambda: repository)
    monkeypatch.setattr(ProviderSettings, 'from_env', lambda: SETTINGS)
    monkeypatch.setenv('RELAY_VISITOR_TURNS_PER_MINUTE', '1')
    monkeypatch.setenv('RELAY_CLIENT_TURNS_PER_MINUTE', '2')
    calls = []

    class Service:
        def answer(self, question, *, history=None):
            calls.append(question)
            return RESULT

    monkeypatch.setattr(api, 'answer_service', Service)

    with TestClient(app) as client:
        assert client.post('/api/session').status_code == 200
        conversation = client.post('/api/conversations').json()['id']
        path = f'/api/conversations/{conversation}/messages'
        assert client.post('/api/answers', json={'question': 'How long is overlap?'}).status_code == 200
        body = {'question': 'How do retries work?', 'client_request_id': key(), 'parent_message_id': None}
        first = client.post(path, json=body)
        assert first.status_code == 200
        assert int(first.headers['retry-after']) > 0
        blocked = first.json()['messages'][-1]
        assert blocked['run']['error_code'] == 'visitor_rate_limited'
        retry = client.post(f"{path}/{blocked['id']}/retry", json={'client_request_id': key()})
        assert retry.json()['messages'][-1]['run']['error_code'] == 'visitor_rate_limited'
        assert len(calls) == 1

    with TestClient(app) as other:
        assert other.post('/api/session').status_code == 200
        assert other.post('/api/answers', json={'question': 'What is an endpoint?'}).status_code == 200
        other.cookies.clear()
        blocked = other.post('/api/answers', json={'question': 'What is a delivery?'},
                             headers={'X-Forwarded-For': '192.0.2.10'})
        assert blocked.status_code == 429
        assert blocked.json()['detail']['code'] == 'visitor_rate_limited'
        assert 0 < int(blocked.headers['retry-after']) <= 60
        assert other.post('/api/answers', json={'question': 'hi'}).status_code == 200
    assert len(calls) == 2


def test_attempt_budget_is_atomic_and_preserves_chat_capacity(repository, monkeypatch):
    from src.relay.rate_limits import RateLimited, claim_provider_attempt, provider_budget

    clock = [120.0]
    monkeypatch.setattr('src.relay.rate_limits.time', lambda: clock[0])
    monkeypatch.setenv('RELAY_PROVIDER_ATTEMPTS_PER_MINUTE', '3')
    monkeypatch.setenv('RELAY_PROVIDER_ATTEMPTS_PER_DAY', '4')
    monkeypatch.setenv('RELAY_EVAL_ATTEMPTS_PER_MINUTE', '1')

    def run(evaluation):
        with provider_budget(repository.engine, evaluation=evaluation):
            try:
                claim_provider_attempt()
                return 'admitted'
            except RateLimited as exc:
                return exc.code

    assert run(True) == 'admitted'
    assert run(True) == 'provider_budget_exhausted'
    with ThreadPoolExecutor(max_workers=4) as workers:
        assert sorted(workers.map(run, [False] * 4)) == ['admitted'] * 2 + ['provider_budget_exhausted'] * 2
    clock[0] += 60
    assert run(False) == 'admitted'
    assert run(False) == 'provider_budget_exhausted'
    clock[0] += 86400
    assert run(False) == 'admitted'


@pytest.mark.parametrize('provider_status', [429, 503])
def test_budget_counts_wire_attempts_and_never_retries_429(repository, monkeypatch, provider_status):
    import httpx
    from dataclasses import replace
    from src.relay.answer_evaluation import Quality
    from src.relay.providers import OpenAICompatibleProvider
    from src.relay.rate_limits import RateLimited, provider_budget
    from src.model_requests import ModelRequestError, invoke_with_retry

    monkeypatch.setattr('src.relay.rate_limits.time', lambda: 120.0)
    monkeypatch.setenv('RELAY_PROVIDER_ATTEMPTS_PER_MINUTE', '1')
    monkeypatch.setattr('src.relay.providers.invoke_with_retry',
                        lambda call: invoke_with_retry(call, sleep=lambda _duration: None))
    wire_calls = []

    def on_request(request):
        wire_calls.append(request)
        return httpx.Response(provider_status)

    provider = OpenAICompatibleProvider(replace(SETTINGS, base_url='https://provider.test'),
                                       transport=httpx.MockTransport(on_request))
    with provider_budget(repository.engine):
        with pytest.raises(ModelRequestError) as failure:
            provider.generate(Quality, [])
        assert failure.value.code == ('rate_limited' if provider_status == 429 else 'provider_budget_exhausted')
        assert provider.calls[-1]['attempts'] == 1
        with pytest.raises(RateLimited):
            provider.generate(Quality, [])
        assert provider.calls[-1]['attempts'] == 0
    assert len(wire_calls) == 1
