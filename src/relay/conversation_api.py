"""Cookie-owned conversation routes and customer-initiated support sharing."""
import os
import time
import logging
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from src.relay.answer_timing import measure_answer, phase
from src.relay.storage import get_engine
from src.relay.conversations import ConversationStore, ConversationError
from src.relay.providers import ProviderSettings
from src.relay.rate_limits import RateLimited, limit_visitor, provider_budget
from src.model_requests import ModelRequestError
from src.relay.conversation_intents import social_reply

logger = logging.getLogger(__name__)
COOKIE = 'relay_visitor'


def store():
    return ConversationStore(get_engine())


def same_origin(request: Request):
    allowed = set(os.getenv('RELAY_BROWSER_ORIGINS', 'http://127.0.0.1:3000,http://localhost:3000,http://127.0.0.1:8000,http://localhost:8000').split(','))
    origin = request.headers.get('origin')
    if request.method not in {'GET', 'HEAD'} and (request.headers.get('sec-fetch-site') == 'cross-site' or (origin and origin not in allowed)):
        raise HTTPException(403, {'code': 'origin_rejected', 'message': 'This browser origin is not allowed.'})


def set_cookie(response, token):
    response.set_cookie(COOKIE, token, max_age=30 * 86400, httponly=True,
                        secure=os.getenv('RELAY_COOKIE_SECURE', 'false').lower() == 'true',
                        samesite='strict', path='/api')


def owner(request: Request, response: Response, repository=Depends(store)):
    id, token = repository.session(request.cookies.get(COOKIE))
    set_cookie(response, token)
    return id


class Turn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    question: str = Field(min_length=1, max_length=2000)
    client_request_id: UUID
    parent_message_id: UUID | None

    @field_validator('question')
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError('Enter a question')
        return value.strip()


class Retry(BaseModel):
    model_config = ConfigDict(extra='forbid')
    client_request_id: UUID


class ShareConversation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    preview_version: str = Field(pattern=r'^[a-f0-9]{64}$')
    focus_message_id: UUID
    answer_ids: list[UUID] = Field(min_length=1)
    description: str = Field(default='', max_length=2000)


class Vote(BaseModel):
    model_config = ConfigDict(extra='forbid')
    helpful: bool


def create_router(service_factory):
    router = APIRouter(prefix='/api', dependencies=[Depends(same_origin)])

    @router.post('/session')
    def session(request: Request, response: Response, repository=Depends(store)):
        _, token = repository.session(request.cookies.get(COOKIE), create=True)
        set_cookie(response, token)
        return {'retention_days': 30}

    @router.get('/conversations')
    def listing(id=Depends(owner), repository=Depends(store)):
        return repository.list(id)

    @router.post('/conversations', status_code=201)
    def create(id=Depends(owner), repository=Depends(store)):
        return repository.create(id)

    @router.get('/conversations/{conversation_id}')
    def detail(conversation_id: UUID, id=Depends(owner), repository=Depends(store)):
        return repository.get(id, str(conversation_id))

    @router.post('/conversations/{conversation_id}/share')
    def share(conversation_id: UUID, body: ShareConversation, id=Depends(owner), repository=Depends(store)):
        case_id = repository.share_with_support(
            id, str(conversation_id), preview_version=body.preview_version,
            focus_id=str(body.focus_message_id), answer_ids=[str(answer_id) for answer_id in body.answer_ids],
            description=body.description.strip())
        return {'case_id': case_id}

    @router.delete('/conversations/{conversation_id}', status_code=204)
    def remove(conversation_id: UUID, id=Depends(owner), repository=Depends(store)):
        repository.remove(id, str(conversation_id))
        return Response(status_code=204)

    def perform(repository, id, conversation, run_id, settings, request, response):
        if run_id is None:
            return repository.get(id, conversation)
        started, service = time.monotonic(), None
        context_ids, timings = [], {}
        try:
            question, history = repository.context(id, conversation, run_id)
            context_ids = [message['id'] for message in history]
            result = social_reply(question)
            if result is None:
                if not settings.api_key:
                    raise ConversationError(503, 'provider_not_configured', 'Configure the selected provider API key and retry this turn.')
                limit_visitor(repository.engine, request, id)
                with measure_answer(run_id, timings), provider_budget(repository.engine):
                    with phase('answer_service_setup'):
                        service = service_factory()
                    result = service.answer(question, history=history)
            repository.finish(id, conversation, run_id, result={**result, 'request_id': run_id},
                evaluation_input=getattr(service, 'evaluation_input', None),
                metrics={'elapsed_seconds': round(time.monotonic()-started, 3), 'context_message_ids': context_ids, 'timings': timings,
                         'calls': getattr(getattr(service, 'provider', None), 'calls', [])})
        except (ModelRequestError, ConversationError) as exc:
            if isinstance(exc, ConversationError) and exc.status == 404:
                raise
            if isinstance(exc, RateLimited):
                response.headers['Retry-After'] = str(exc.retry_after)
            code = exc.code
            repository.finish(id, conversation, run_id, error={'code': code, 'message': str(exc)},
                metrics={'elapsed_seconds': round(time.monotonic()-started, 3), 'context_message_ids': context_ids, 'timings': timings,
                         'calls': getattr(getattr(service, 'provider', None), 'calls', [])})
        except Exception as exc:
            logger.warning('Conversation answer withheld; run=%s type=%s', run_id, type(exc).__name__)
            repository.finish(id, conversation, run_id,
                error={'code': 'answer_withheld', 'message': 'The answer could not be verified. Retry this turn.'},
                metrics={'elapsed_seconds': round(time.monotonic()-started, 3), 'context_message_ids': context_ids, 'timings': timings,
                         'calls': getattr(getattr(service, 'provider', None), 'calls', [])})
        return repository.get(id, conversation)

    @router.post('/conversations/{conversation_id}/messages')
    def send(conversation_id: UUID, body: Turn, request: Request, response: Response, id=Depends(owner), repository=Depends(store)):
        settings = ProviderSettings.from_env()
        conversation = str(conversation_id)
        run_id = repository.begin(id, conversation, body.question, str(body.client_request_id),
                                  str(body.parent_message_id) if body.parent_message_id else None, settings)
        return perform(repository, id, conversation, run_id, settings, request, response)

    @router.post('/conversations/{conversation_id}/messages/{message_id}/retry')
    def retry(conversation_id: UUID, message_id: UUID, body: Retry, request: Request, response: Response, id=Depends(owner), repository=Depends(store)):
        settings = ProviderSettings.from_env()
        conversation = str(conversation_id)
        run_id = repository.retry(id, conversation, str(message_id), str(body.client_request_id), settings)
        return perform(repository, id, conversation, run_id, settings, request, response)

    @router.put('/conversations/{conversation_id}/messages/{message_id}/feedback')
    def vote(conversation_id: UUID, message_id: UUID, body: Vote, id=Depends(owner), repository=Depends(store)):
        repository.vote(id, str(conversation_id), str(message_id), body.helpful)
        return {'helpful': body.helpful}

    return router
