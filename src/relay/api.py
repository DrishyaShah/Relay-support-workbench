"""Local Relay documentation and session-owned conversation API. Run with uvicorn src.relay.api:app."""
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import text
from src.relay.conversations import ConversationError
from src.relay.storage import get_engine
from src.relay.conversation_api import COOKIE, create_router, same_origin, store
from src.relay.support_api import router as support_router
from pydantic import BaseModel, ConfigDict, Field, field_validator
from src.relay.dataset import ROOT, export_corpus
from src.relay.providers import OpenAICompatibleProvider, ProviderSettings
from src.relay.retrieval import INDEX, get_retriever
from src.relay.rate_limits import RateLimited, limit_visitor, provider_budget
from src.relay.answers import AnswerService
from src.model_requests import ModelRequestError
from src.relay.conversation_intents import social_reply

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application):
    load_dotenv(ROOT / '.env')
    application.state.retrieval_warmup = {'status': 'disabled', 'elapsed_seconds': None}
    if os.getenv('RELAY_WARM_RETRIEVAL', '').lower() in {'1', 'true'}:
        started = time.perf_counter()
        try:
            if not get_retriever().search('How does Relay deliver and retry webhooks?'):
                raise RuntimeError('Warmup search returned no passages')
        except Exception as error:
            status = 'failed'
            logger.warning('Relay retrieval warmup failed; type=%s', type(error).__name__)
        else:
            status = 'ready'
        application.state.retrieval_warmup = {
            'status': status, 'elapsed_seconds': round(time.perf_counter() - started, 3),
        }
    yield


app = FastAPI(title='Relay documentation API', version='0.1.0', lifespan=lifespan)


def retrieval_warmup():
    return getattr(app.state, 'retrieval_warmup', {'status': 'disabled', 'elapsed_seconds': None})


class Question(BaseModel):
    model_config = ConfigDict(extra='forbid')
    question: str = Field(min_length=1, max_length=2000)

    @field_validator('question')
    @classmethod
    def meaningful(cls, value):
        if not value.strip():
            raise ValueError('Enter a question')
        return value.strip()


def answer_service():
    if retrieval_warmup()['status'] == 'failed':
        raise ConversationError(
            503, 'retrieval_warmup_failed',
            'Relay retrieval warmup failed. Check the search index and model cache, then restart the API.',
        )
    return AnswerService(OpenAICompatibleProvider(), get_retriever())


@app.get('/api/health')
def health():
    settings = ProviderSettings.from_env()
    try:
        with get_engine().connect() as connection:
            database_ready = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == '0007'
    except SQLAlchemyError:
        database_ready = False
    warmup = retrieval_warmup()
    return {'database_ready': database_ready, 'provider': settings.provider, 'model': settings.model,
            'ai_configured': bool(settings.api_key), 'index_ready': INDEX.is_file() and warmup['status'] != 'failed',
            'retrieval_warmup': warmup}


@app.get('/api/articles')
def articles():
    return [{k: v for k, v in row.items() if k != 'content'} for row in export_corpus()]


@app.get('/api/articles/{article_id}')
def article(article_id: str):
    for row in export_corpus():
        if row['article_id'] == article_id:
            return row
    raise HTTPException(404, 'Article not found')


@app.post('/api/answers', dependencies=[Depends(same_origin)])
def answer(body: Question, request: Request, repository=Depends(store)):
    request_id = str(uuid.uuid4())
    social = social_reply(body.question)
    if social:
        return {**social, 'request_id': request_id}
    if not ProviderSettings.from_env().api_key:
        raise HTTPException(503, {'code': 'provider_not_configured',
                                 'message': 'Add the selected provider API key to the backend .env, then restart the API.',
                                 'request_id': request_id})
    try:
        visitor_id = None
        if request.cookies.get(COOKIE):
            try:
                visitor_id, _ = repository.session(request.cookies[COOKIE])
            except ConversationError as exc:
                if exc.status != 401:
                    raise
        limit_visitor(repository.engine, request, visitor_id)
        with provider_budget(repository.engine):
            return {**answer_service().answer(body.question), 'request_id': request_id}
    except RateLimited as exc:
        raise HTTPException(429, {'code': exc.code, 'message': str(exc), 'request_id': request_id},
                            headers={'Retry-After': str(exc.retry_after)}) from exc
    except (ConversationError, SQLAlchemyError):
        raise
    except ModelRequestError as exc:
        raise HTTPException(503, {'code': exc.code, 'message': str(exc), 'request_id': request_id}) from exc
    except FileNotFoundError as exc:
        raise HTTPException(503, {'code': 'index_missing', 'message': 'Build the Relay search index first.',
                                 'request_id': request_id}) from exc
    except Exception as exc:
        logger.warning('Relay answer withheld; request=%s type=%s', request_id, type(exc).__name__)
        raise HTTPException(503, {'code': 'answer_withheld',
                                 'message': 'The answer could not be verified. Please try again.',
                                 'request_id': request_id}) from exc


@app.exception_handler(ConversationError)
async def conversation_error(request: Request, error: ConversationError):
    return JSONResponse(status_code=error.status, content={'detail': {'code': error.code, 'message': error.message}}, headers={'Cache-Control': 'no-store'})


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, error: SQLAlchemyError):
    logger.warning('Relay database unavailable; type=%s', type(error).__name__)
    return JSONResponse(status_code=503, content={'detail': {'code': 'database_unavailable', 'message': 'Conversation storage is unavailable. Start PostgreSQL and run the Relay migrations.'}}, headers={'Cache-Control': 'no-store'})


@app.middleware('http')
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(('/api/session', '/api/conversations', '/api/support')):
        response.headers['Cache-Control'] = 'no-store'
    return response


app.include_router(create_router(lambda: answer_service()))
app.include_router(support_router)
