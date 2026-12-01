"""Staff access to customer-shared snapshots in the local Relay demo."""

import logging
import os
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select

from src.relay.conversation_api import same_origin, store
from src.relay.conversations import ConversationError, RETENTION
from src.model_requests import ModelRequestError
from src.relay import golden_evaluation as golden
from src.relay.demo_cases import DEMO_REQUESTS, demo_fixture_case, demo_snapshot
from src.relay.diagnosis import DeliveryDiagnosis, explain_delivery
from src.relay.projections import DeliveryInspection, inspect_delivery
from src.relay.providers import OpenAICompatibleProvider, ProviderSettings
from src.relay.rate_limits import RateLimited, provider_budget
from src.relay.retrieval import get_retriever
from src.relay.staff import SESSION_SECONDS, current_staff, sign_in, sign_out
from src.relay.storage import conversations, sessions, support_cases, support_demo_cases

logger = logging.getLogger(__name__)

COOKIE = 'relay_staff'
COOKIE_PATH = '/api/support'


class StaffLogin(BaseModel):
    email: str
    password: SecretStr


def staff_required(request: Request, repository=Depends(store)):
    return current_staff(repository, request.cookies.get(COOKIE, ''))


def visible_cases(repository):
    stamp = repository.clock()
    return support_cases.join(conversations).join(sessions), (
        conversations.c.updated_at > stamp - RETENTION,
        sessions.c.expires_at > stamp,
    )


router = APIRouter(prefix='/api/support', dependencies=[Depends(same_origin)])


@router.post('/session')
def login(body: StaffLogin, request: Request, response: Response, repository=Depends(store)):
    email, token = sign_in(repository, body.email, body.password.get_secret_value())
    sign_out(repository, request.cookies.get(COOKIE, ''))
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, path=COOKIE_PATH,
        httponly=True, secure=os.getenv('RELAY_COOKIE_SECURE', 'false').lower() == 'true', samesite='strict',
    )
    return {'email': email}


@router.get('/session')
def session(email=Depends(staff_required)):
    return {'email': email}


@router.delete('/session', status_code=204)
def logout(request: Request, response: Response, repository=Depends(store)):
    sign_out(repository, request.cookies.get(COOKIE, ''))
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite='strict',
                           secure=os.getenv('RELAY_COOKIE_SECURE', 'false').lower() == 'true')


@router.get('/cases', dependencies=[Depends(staff_required)])
def inbox(repository=Depends(store)):
    source, conditions = visible_cases(repository)
    with repository.engine.connect() as db:
        rows = db.execute(select(support_cases.c.id, support_cases.c.title, support_cases.c.created_at)
                          .select_from(source).where(*conditions)
                          .order_by(support_cases.c.created_at.desc(), support_cases.c.id).limit(100))
        return [dict(row) for row in rows.mappings()]


def _case_lookup(repository, case_id, *columns):
    source, conditions = visible_cases(repository)
    with repository.engine.connect() as db:
        row = db.execute(select(*columns).select_from(source.outerjoin(support_demo_cases))
                         .where(*conditions, support_cases.c.id == str(case_id))).mappings().first()
    if row is None:
        raise ConversationError(404, 'case_not_found', 'Case not found or expired.')
    return dict(row)


@router.get('/cases/{case_id}', dependencies=[Depends(staff_required)])
def case_detail(case_id: UUID, repository=Depends(store)):
    case = _case_lookup(repository, case_id, support_cases.c.id, support_cases.c.title,
                        support_cases.c.created_at, support_cases.c.description, support_cases.c.transcript,
                        support_demo_cases.c.snapshot_id, support_demo_cases.c.fixture_case_id)
    fixture = demo_fixture_case(case.pop('snapshot_id'), case.pop('fixture_case_id'))
    case['demo_delivery'] = {'suggested_id': fixture.delivery_id} if fixture is not None else None
    return case


def _delivery_lookup(repository, case_id, delivery_id):
    binding = _case_lookup(repository, case_id, support_demo_cases.c.snapshot_id,
                           support_demo_cases.c.fixture_case_id)
    fixture = demo_fixture_case(binding['snapshot_id'], binding['fixture_case_id'])
    if fixture is None:
        raise ConversationError(404, 'delivery_context_unavailable', 'Delivery data is unavailable for this case.')
    try:
        return fixture, inspect_delivery(demo_snapshot(), fixture.workspace_id, delivery_id)
    except PermissionError:
        raise ConversationError(404, 'delivery_not_found', 'Delivery unavailable in this case.') from None


@router.get('/cases/{case_id}/deliveries/{delivery_id}', dependencies=[Depends(staff_required)])
def delivery_detail(case_id: UUID, delivery_id: str, repository=Depends(store)) -> DeliveryInspection:
    _, delivery = _delivery_lookup(repository, case_id, delivery_id)
    return delivery


@router.post('/cases/{case_id}/deliveries/{delivery_id}/diagnosis', dependencies=[Depends(staff_required)])
def diagnose_delivery(case_id: UUID, delivery_id: str, repository=Depends(store)) -> DeliveryDiagnosis:
    fixture, delivery = _delivery_lookup(repository, case_id, delivery_id)
    if not delivery.failure_code or not delivery.attempts:
        raise ConversationError(422, 'no_delivery_failure', 'This delivery has no current failure to explain.')

    request_id = str(uuid4())
    try:
        settings = ProviderSettings.from_env()
        if not settings.api_key:
            raise ConversationError(503, 'provider_not_configured', 'Configure Relay’s AI provider to generate a diagnosis.')
        provider = OpenAICompatibleProvider(settings)
        with provider_budget(repository.engine):
            result = explain_delivery(
                delivery=delivery, reported_issue=DEMO_REQUESTS[fixture.id] if fixture.delivery_id == delivery_id else '',
                provider=provider, retriever_factory=get_retriever, request_id=request_id,
            )
    except RateLimited as error:
        raise HTTPException(429, {'code': error.code, 'message': str(error)},
                            headers={'Retry-After': str(error.retry_after)}) from error
    except ConversationError:
        raise
    except ModelRequestError as error:
        logger.warning('Delivery diagnosis model failed; request=%s code=%s attempts=%s',
                       request_id, error.code, error.attempts)
        raise ConversationError(503, error.code, str(error)) from error
    except Exception as error:
        logger.warning('Delivery diagnosis unavailable; request=%s type=%s', request_id, type(error).__name__)
        raise ConversationError(503, 'diagnosis_unavailable',
                                'Relay could not generate a diagnosis. You can still inspect the delivery evidence.') from error
    logger.info('Delivery diagnosis complete; request=%s provider=%s model=%s calls=%s',
                request_id, settings.provider, settings.model, provider.calls)
    return result


class GoldenRunRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    candidate_model: str = Field(min_length=1, max_length=128)
    mode: golden.Mode
    split: golden.Split


@router.get('/evaluations/options', dependencies=[Depends(staff_required)])
def golden_options():
    return golden.options(ProviderSettings.from_env())


@router.get('/evaluations', dependencies=[Depends(staff_required)])
def golden_history(repository=Depends(store)):
    return golden.recent_runs(repository.engine)


@router.get('/evaluations/{run_id}', dependencies=[Depends(staff_required)])
def golden_detail(run_id: UUID, repository=Depends(store)):
    return golden.run_record(repository.engine, str(run_id))


@router.post('/evaluations', status_code=202, dependencies=[Depends(staff_required)])
def golden_start(body: GoldenRunRequest, tasks: BackgroundTasks, repository=Depends(store)):
    settings = ProviderSettings.from_env()
    run_id = str(body.request_id)
    started, cases, corpus = golden.start_run(
        repository.engine, run_id, settings, body.candidate_model, body.mode, body.split,
    )
    if started:
        tasks.add_task(golden.finish_run, repository.engine, run_id, cases, corpus,
                       settings, body.candidate_model, body.mode)
    return golden.run_record(repository.engine, run_id)
