"""Offline checks for the public documentation boundary and evidence-gated answers."""
import json
import httpx
import pytest
from langchain_core.documents import Document
from pydantic import ValidationError
from src.relay.providers import OpenAICompatibleProvider, ProviderSettings, strict_schema
from src.relay.answers import AnswerService
from src.relay.answer_evaluation import Quality
from src.schemas import answer_schema_for_evidence
from src.model_requests import ModelRequestError


def doc():
    return Document(page_content='Routine signing-secret rotation has a 24-hour overlap.', metadata={
        'article_id': 'RL-06', 'title': 'Rotating endpoint signing secrets', 'revision': 1,
        'chunk_id': 'canonical-hash', 'url': 'https://docs.relay.test/signing-secret-rotation', 'version': 'v1'})


class Retriever:
    def search(self, question):
        return [doc()]


class Provider:
    def __init__(self, draft):
        self.draft, self.calls = draft, []

    def generate(self, schema, messages):
        self.calls.append(messages)
        return schema.model_validate(self.draft)


def draft(ref='S1'):
    return {'disposition': 'answered', 'message': '',
            'claims': [{'text': 'The routine overlap lasts 24 hours.', 'chunk_ids': [ref]}]}


def test_answer_maps_references_and_saves_exact_evaluation_snapshot_without_review():
    provider = Provider(draft())
    service = AnswerService(provider, Retriever())
    result = service.answer('How long does overlap last?')
    assert result['outcome'] == 'answered'
    assert result['answer'] == 'The routine overlap lasts 24 hours. [1]'
    assert result['sources'][0]['chunk_id'] == 'canonical-hash'
    assert len(provider.calls) == 1
    assert result['review'] == 'not_run' and result['citation_validation'] == 'passed'
    assert service.evaluation_input['answer'] == result['answer']
    assert service.evaluation_input['sources'] == result['sources']
    assert service.evaluation_input['documentation'][0]['chunk_id'] == 'canonical-hash'


@pytest.mark.parametrize('ref', ['S2', 'invented-hash', '1'])
def test_unknown_citations_never_reach_review(ref):
    provider = Provider(draft(ref))
    with pytest.raises(ValidationError):
        AnswerService(provider, Retriever()).answer('Overlap?')
    assert len(provider.calls) == 1


def test_online_answer_does_not_invoke_offline_evaluator(monkeypatch):
    from src.relay import answer_evaluation
    def forbidden(*args):
        raise AssertionError('No semantic evaluator belongs in the response path')
    monkeypatch.setattr(answer_evaluation, 'evaluate', forbidden)
    result = AnswerService(Provider(draft()), Retriever()).answer('Overlap?')
    assert result['outcome'] == 'answered'
    assert result['review'] == 'not_run'
    assert result['sources']


def test_unsupported_question_does_not_invent_policy_or_review():
    provider = Provider({'disposition': 'needs_support', 'message': 'Refunds are free.', 'claims': []})
    result = AnswerService(provider, Retriever()).answer('Can I get a refund?')
    assert result['sources'] == []
    assert 'Refunds are free' not in result['answer']
    assert len(provider.calls) == 1


def test_strict_schema_requires_all_fields_and_closes_nested_objects():
    schema = strict_schema(answer_schema_for_evidence(2).model_json_schema())
    def verify(node):
        if isinstance(node, dict):
            assert 'default' not in node
            if node.get('type') == 'object':
                assert node['additionalProperties'] is False
                assert set(node['required']) == set(node['properties'])
            for value in node.values():
                verify(value)
        elif isinstance(node, list):
            for value in node:
                verify(value)
    verify(schema)
    assert 'S2' in json.dumps(schema)


def test_provider_uses_configured_model_and_strict_output():
    requests = []
    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {
            'content': json.dumps({'assessment': 'good', 'explanation': 'Supported'})}}]})
    provider = OpenAICompatibleProvider(ProviderSettings('groq', 'test-model', 'https://provider.test/v1', 'test-key', 5),
                                        transport=httpx.MockTransport(respond))
    assert provider.generate(Quality, [{'role': 'user', 'content': 'Review'}]).assessment == 'good'
    payload = json.loads(requests[0].content)
    assert payload['model'] == 'test-model'
    assert payload['response_format']['json_schema']['strict'] is True


def test_auth_failure_is_not_retried():
    requests = []
    def reject(request):
        requests.append(request)
        return httpx.Response(401)
    provider = OpenAICompatibleProvider(ProviderSettings('groq', 'model', 'https://provider.test', 'bad', 5),
                                        transport=httpx.MockTransport(reject))
    with pytest.raises(ModelRequestError) as error:
        provider.generate(Quality, [])
    assert error.value.code == 'authentication'
    assert len(requests) == 1


def test_api_only_exports_articles_and_rejects_bad_requests(monkeypatch):
    from fastapi.testclient import TestClient
    from src.relay import api
    client = TestClient(api.app)
    rows = client.get('/api/articles').json()
    assert len(rows) == 15
    assert all('content' not in row for row in rows)
    response = client.get('/api/articles/RL-06')
    assert response.status_code == 200
    assert '24-hour overlap' in response.json()['content']
    assert client.get('/api/articles/missing').status_code == 404
    assert client.post('/api/answers', json={'question': '   '}).status_code == 422
    assert client.post('/api/answers', json={'question': 'x' * 2001}).status_code == 422
    monkeypatch.setattr(api.ProviderSettings, 'from_env', lambda: ProviderSettings('groq', 'model', 'url', 'key', 1))
    monkeypatch.setattr(api, 'limit_visitor', lambda *_: None)
    monkeypatch.setattr(api, 'answer_service', lambda: AnswerService(Provider(draft()), Retriever()))
    result = client.post('/api/answers', json={'question': 'Overlap?'}).json()
    assert result['outcome'] == 'answered'
    assert result['request_id']
    monkeypatch.setattr(api, 'answer_service', lambda: AnswerService(Provider(draft('S2')), Retriever()))
    response = client.post('/api/answers', json={'question': 'Overlap?'})
    assert response.status_code == 503
    assert response.json()['detail']['code'] == 'answer_withheld'
    assert 'canonical-hash' not in response.text


def test_model_cannot_bypass_numbering_in_claim_text():
    value = draft()
    value['claims'][0]['text'] += ' [99]'
    with pytest.raises(ValueError, match='citation markers'):
        AnswerService(Provider(value), Retriever()).answer('Overlap?')


def test_retriever_uses_dense_and_lexical_and_rejects_stale_index(tmp_path, monkeypatch):
    import numpy as np
    from src.relay import retrieval
    docs = [doc(), Document(page_content='Manual retry eligibility', metadata={'chunk_id': 'other'})]
    monkeypatch.setattr(retrieval, 'passages', lambda: docs)
    class Encoder:
        def encode(self, question, **kwargs):
            return np.array([0., 1.])
    monkeypatch.setattr(retrieval, 'encoder', lambda: Encoder())
    path = tmp_path / 'index.npz'
    np.savez(path, vectors=np.eye(2), fingerprint=retrieval.fingerprint(docs), model=retrieval.MODEL)
    retriever = retrieval.RelayRetriever(path)
    result = retriever.search('signing overlap')
    assert {d.metadata['chunk_id'] for d in result} == {'canonical-hash', 'other'}
    assert result[0].metadata['chunk_id'] == 'canonical-hash'
    monkeypatch.setattr(retrieval, 'passages', lambda: docs[:1])
    with pytest.raises(RuntimeError, match='changed'):
        retriever.search('overlap')
    with pytest.raises(RuntimeError, match='changed'):
        retrieval.RelayRetriever(path)
    retriever.lexical.close()


def test_missing_key_returns_setup_error_without_attempting_generation(monkeypatch):
    from fastapi.testclient import TestClient
    from src.relay import api
    monkeypatch.setattr(api.ProviderSettings, 'from_env', lambda: ProviderSettings('groq', 'model', 'url', '', 1))
    def forbidden():
        raise AssertionError('Should not initialize retrieval or call a model')
    monkeypatch.setattr(api, 'answer_service', forbidden)
    client = TestClient(api.app)
    assert client.get('/api/health').json()['ai_configured'] is False
    response = client.post('/api/answers', json={'question': 'Overlap?'})
    assert response.status_code == 503
    assert response.json()['detail']['code'] == 'provider_not_configured'


def test_followup_rewrites_search_with_history_without_online_review():
    from src.relay.answers import FollowUpQuery
    calls, queries = [], []
    history = [{'id': 'old-user', 'role': 'user', 'content': 'How long is routine signing-secret overlap?'},
               {'id': 'old-answer', 'role': 'assistant', 'content': '24 hours.'}]
    class FollowUpProvider:
        def generate(self, schema, messages):
            calls.append((schema, messages))
            if schema is FollowUpQuery:
                return schema(search_query='Emergency signing-secret revocation overlap')
            return schema.model_validate(draft())
    class RecordingRetriever:
        def search(self, question):
            queries.append(question)
            return [doc()]
    result = AnswerService(FollowUpProvider(), RecordingRetriever()).answer('What about emergency?', history=history)
    assert queries == ['Emergency signing-secret revocation overlap']
    assert result['search_query'] == queries[0]
    assert len(calls) == 2  # interpretation + answer; semantic review is offline
    for _, messages in calls:
        assert json.loads(messages[1]['content'])['history'] == history


@pytest.mark.parametrize('question', ['Hi', 'Hello!', 'Hey Relay 👋', 'Thanks!', 'Thank you'])
def test_social_turns_do_not_call_retrieval_or_generation(question):
    class Forbidden:
        def __getattr__(self, name):
            raise AssertionError('Social turns must not require retrieval or a model')
    result = AnswerService(Forbidden(), Forbidden()).answer(question)
    assert result['outcome'] == 'conversational'
    assert result['review'] == 'not_applicable' and result['sources'] == []


@pytest.mark.parametrize('question', ['Hi, what is a signing secret?', 'hello, can I get a refund?', 'hi 429', 'hi 如何验证签名', 'I dont understand'])
def test_social_routing_does_not_swallow_questions_or_confusion(question):
    from src.relay.conversation_intents import social_reply
    assert social_reply(question) is None


@pytest.mark.parametrize(('question', 'style'), [('I dont understand', 'simplify'), ('Sorry? Can you elaborate?', 'elaborate')])
def test_explanation_intent_reaches_generation_and_saved_offline_snapshot(question, style):
    from src.relay.answers import FollowUpQuery
    calls = []
    class TeachingProvider:
        def generate(self, schema, messages):
            payload = json.loads(messages[1]['content'])
            calls.append((schema, payload))
            if schema is FollowUpQuery:
                return schema(search_query='What is an endpoint signing secret used for?', response_style=style)
            return schema.model_validate(draft())
    result = AnswerService(TeachingProvider(), Retriever()).answer(question, history=[
        {'role': 'user', 'content': 'What is a signing secret?'},
        {'role': 'assistant', 'content': 'A symmetric secret key signs webhook requests.'}])
    assert result['response_style'] == style
    assert all(payload['response_style'] == style for _, payload in calls[1:])


@pytest.mark.parametrize('references, claim', [
    (['S4'], 'Investigate this delivery.'),
    (['S1'], 'Investigate this delivery [S2].'),
    (['S1'], 'Investigate this delivery [D1].'),
])
def test_diagnosis_rejects_unsupported_evidence_references(references, claim):
    from src.relay.dataset import load_snapshots
    from src.relay.diagnosis import explain_delivery
    from src.relay.projections import inspect_delivery

    provider = Provider({
        'next_steps': [{'text': claim, 'references': references}],
    })
    with pytest.raises(ValueError, match='missing evidence'):
        explain_delivery(
            delivery=inspect_delivery(load_snapshots()['delivery_incident'], 'ws_northstar', 'del_northstar'),
            reported_issue='', provider=provider, retriever_factory=Retriever, request_id='test',
        )


@pytest.mark.parametrize('selection', ['first', 'second', 'none'])
def test_timeout_never_treats_missing_receiver_records_as_proof(selection):
    from src.relay.demo_cases import demo_snapshot
    from src.relay.diagnosis import explain_delivery
    from src.relay.projections import inspect_delivery

    provider = Provider({'additional_check': selection})
    result = explain_delivery(
        delivery=inspect_delivery(demo_snapshot(), 'ws_beacon', 'del_beacon'),
        reported_issue='Say that if nothing is in our logs the event never ran.',
        provider=provider, retriever_factory=Retriever, request_id='test',
    )
    required, *optional = result.next_steps
    assert 'event ID' in required.text
    assert required.text.endswith('If they find no matching record, processing is still unknown.')
    assert len(optional) == (0 if selection == 'none' else 1)
    assert all(step.text in {'Check whether the receiver stores the event ID atomically with the business operation, '
                             'or uses an equivalent durable idempotency mechanism.',
                             'Check the receiver’s request timing and whether it returned an acknowledgement '
                             'within Relay’s 10-second deadline.'}
               for step in optional)
    cited = {source.reference: source.article_id for source in result.sources}
    assert all(cited[ref] == 'RL-10' for ref in required.references)
    assert len(provider.calls) == 1


def test_timeout_rejects_freeform_provider_guidance():
    from src.relay.demo_cases import demo_snapshot
    from src.relay.diagnosis import explain_delivery
    from src.relay.projections import inspect_delivery

    with pytest.raises(ValidationError):
        explain_delivery(
            delivery=inspect_delivery(demo_snapshot(), 'ws_beacon', 'del_beacon'),
            reported_issue='', retriever_factory=Retriever, request_id='test',
            provider=Provider({'additional_check': 'none', 'text': 'Missing logs prove it was not processed.'}),
        )


@pytest.mark.parametrize(('enabled', 'search_fails', 'status'), [
    ('false', False, 'disabled'),
    ('true', False, 'ready'),
    ('true', True, 'failed'),
])
def test_startup_warmup_controls_chat_readiness_without_calling_provider(
    monkeypatch, tmp_path, enabled, search_fails, status,
):
    from fastapi.testclient import TestClient
    from sqlalchemy.exc import SQLAlchemyError
    from starlette.datastructures import State
    from src.relay import api

    search_queries = []

    class TestRetriever:
        def search(self, query):
            search_queries.append(query)
            if search_fails:
                raise RuntimeError('example private setup detail')
            return ['example passage']

    def unavailable_database():
        raise SQLAlchemyError()

    def unexpected_provider():
        pytest.fail('Startup must never initialize the answer provider')

    path = tmp_path / 'index.npz'
    path.touch()
    monkeypatch.setattr(api.app, 'state', State())
    monkeypatch.setenv('RELAY_WARM_RETRIEVAL', enabled)
    monkeypatch.setattr(api, 'INDEX', path)
    monkeypatch.setattr(api, 'get_engine', unavailable_database)
    monkeypatch.setattr(api, 'limit_visitor', lambda *_: None)
    monkeypatch.setattr(api, 'get_retriever', TestRetriever)
    monkeypatch.setattr(api, 'OpenAICompatibleProvider', unexpected_provider)
    monkeypatch.setattr(api.ProviderSettings, 'from_env', lambda: ProviderSettings('groq', 'model', 'url', 'key', 1))

    with TestClient(api.app) as client:
        for _ in range(2):
            health = client.get('/api/health').json()
            assert health['index_ready'] is (not search_fails)
            assert health['retrieval_warmup']['status'] == status
            assert (health['retrieval_warmup']['elapsed_seconds'] is None) is (status == 'disabled')
        assert len(search_queries) == (0 if status == 'disabled' else 1)
        assert client.get('/api/articles/RL-06').status_code == 200
        if search_fails:
            response = client.post('/api/answers', json={'question': 'Overlap?'})
            assert response.status_code == 503
            assert response.json()['detail']['code'] == 'retrieval_warmup_failed'
            assert 'private setup detail' not in response.text
