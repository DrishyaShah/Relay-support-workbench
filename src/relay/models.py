"""Versioned Relay dataset contracts. Public observations and test oracles are separate."""
from typing import Literal
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

class ProductFacts(Contract):
    product: Literal['Relay']
    version: str
    publish_status: Literal[202]
    publish_idempotency_seconds: int = Field(gt=0)
    signature_tolerance_seconds: int = Field(gt=0)
    signature_algorithm: Literal['HMAC-SHA256']
    signature_headers: list[str]
    rotation_overlap_seconds: int = Field(gt=0)
    delivery_timeout_seconds: int = Field(gt=0)
    automatic_attempt_limit: int = Field(gt=0)
    retry_delays_seconds: list[int]
    automatic_window_seconds: int = Field(gt=0)
    retry_after_cap_seconds: int = Field(gt=0)
    jitter_basis_points: int = Field(ge=0, le=1000)
    jitter_seed: str
    manual_attempt_limit: int = Field(gt=0)
    payload_retention_seconds: int = Field(gt=0)
    log_retention_seconds: int = Field(gt=0)
    approval_ttl_seconds: int = Field(gt=0)
    retryable_http_statuses: list[int]
    retryable_server_status_range: tuple[int, int]
    attention_http_statuses: list[int]
    redirect_policy: Literal['do_not_follow']
    rule_ids: list[str]
    error_codes: list[str]

    @model_validator(mode='after')
    def schedules_agree(self):
        if len(self.retry_delays_seconds) != self.automatic_attempt_limit - 1:
            raise ValueError('Retry delays must cover each automatic attempt after the first')
        if any(delay <= 0 for delay in self.retry_delays_seconds):
            raise ValueError('Retry delays must be positive')
        if set(self.retryable_http_statuses) & set(self.attention_http_statuses):
            raise ValueError('Retryable and attention statuses overlap')
        low, high = self.retryable_server_status_range
        if not 500 <= low <= high <= 599:
            raise ValueError('Invalid retryable server status range')
        if self.log_retention_seconds < self.payload_retention_seconds:
            raise ValueError('Logs must outlive payloads')
        if len(set(self.rule_ids)) != len(self.rule_ids):
            raise ValueError('Duplicate product rule IDs')
        if self.signature_headers != ['webhook-id', 'webhook-timestamp', 'webhook-signature']:
            raise ValueError('Signature headers must match the Standard Webhooks contract')
        return self

class Workspace(Contract):
    id: str
    name: str
    timezone: str

class KeyVersion(Contract):
    id: str
    active_from: AwareDatetime
    retired_at: AwareDatetime | None = None
    revoked_at: AwareDatetime | None = None

    @model_validator(mode='after')
    def chronological(self):
        if any(end and end < self.active_from for end in [self.retired_at, self.revoked_at]):
            raise ValueError('Key expiry precedes activation')
        return self

class Endpoint(Contract):
    id: str
    workspace_id: str
    name: str
    url: str
    version: int = Field(ge=1)
    status: Literal['active', 'disabled']
    subscriptions: list[str]
    signing_key_versions: list[KeyVersion]

class Event(Contract):
    id: str
    workspace_id: str
    event_type: str
    occurred_at: AwareDatetime
    accepted_at: AwareDatetime
    payload_expires_at: AwareDatetime
    payload_summary: dict[str, str]

class Delivery(Contract):
    id: str
    workspace_id: str
    endpoint_id: str
    event_id: str
    version: int = Field(ge=1)
    status: Literal['pending', 'scheduled', 'queued', 'in_flight', 'needs_attention', 'failed', 'delivered']
    first_attempt_at: AwareDatetime
    automatic_attempts: int = Field(ge=0)
    manual_attempts: int = Field(ge=0)
    failure_code: str | None = None
    next_attempt_at: AwareDatetime | None = None

class Attempt(Contract):
    id: str
    workspace_id: str
    delivery_id: str
    number: int = Field(ge=1)
    mode: Literal['automatic', 'manual']
    started_at: AwareDatetime
    completed_at: AwareDatetime
    http_status: int | None = Field(default=None, ge=100, le=599)
    failure_code: str | None = None
    response_excerpt: str = Field(default='', max_length=4096)
    retry_after: str | None = None
    signing_key_version_ids: list[str]

    @model_validator(mode='after')
    def chronological(self):
        if self.completed_at < self.started_at:
            raise ValueError('Attempt completion precedes start')
        if self.http_status is None and not self.failure_code:
            raise ValueError('Missing transport failure code')
        return self

class ConfigEvent(Contract):
    id: str
    workspace_id: str
    endpoint_id: str
    kind: Literal['rotation_started', 'key_retired', 'key_revoked', 'endpoint_disabled']
    occurred_at: AwareDatetime
    key_version_ids: list[str]

class PublishLog(Contract):
    id: str
    workspace_id: str
    occurred_at: AwareDatetime
    http_status: int = Field(ge=100, le=599)
    event_id: str | None = None
    failure_code: str | None = None

class Incident(Contract):
    id: str
    component: Literal['delivery', 'publishing']
    workspace_ids: list[str]
    started_at: AwareDatetime
    resolved_at: AwareDatetime | None = None
    summary: str

class SupportCase(Contract):
    id: str
    workspace_id: str
    subject: str
    status: Literal['open', 'waiting_on_customer', 'awaiting_approval', 'investigating', 'resolved']
    endpoint_id: str | None = None
    delivery_id: str | None = None

class CustomerStatement(Contract):
    id: str
    workspace_id: str
    case_id: str
    at: AwareDatetime
    text: str
    kind: Literal['question', 'confirmation', 'receiver_update_report']

class Approval(Contract):
    id: str
    workspace_id: str
    case_id: str
    actor_id: str
    delivery_id: str
    action: Literal['retry_delivery']
    expected_delivery_version: int = Field(ge=1)
    argument_digest: str = Field(pattern=r'^[a-f0-9]{64}$')
    created_at: AwareDatetime
    expires_at: AwareDatetime

class Operation(Contract):
    id: str
    workspace_id: str
    delivery_id: str
    approval_id: str
    idempotency_key: str
    status: Literal['queued', 'running', 'completed', 'failed']
    attempt_id: str | None = None

class OutboxJob(Contract):
    id: str
    workspace_id: str
    operation_id: str
    status: Literal['pending', 'claimed', 'completed']
    lease_expires_at: AwareDatetime | None = None

class Snapshot(Contract):
    schema_version: Literal['1.0']
    id: str
    clock: AwareDatetime
    workspaces: list[Workspace]
    endpoints: list[Endpoint]
    events: list[Event]
    deliveries: list[Delivery]
    attempts: list[Attempt]
    configuration_events: list[ConfigEvent]
    publish_logs: list[PublishLog]
    incidents: list[Incident]
    cases: list[SupportCase]
    customer_statements: list[CustomerStatement]
    approvals: list[Approval] = Field(default_factory=list)
    operations: list[Operation] = Field(default_factory=list)
    outbox_jobs: list[OutboxJob] = Field(default_factory=list)

class ReceiverTruth(Contract):
    endpoint_id: str
    accepted_key_version_ids: list[str]
    body_handling: Literal['raw', 'reserialized'] = 'raw'
    clock_skew_seconds: int = 0
    behavior: Literal['normal', 'throttle', 'timeout_after_processing', 'server_error'] = 'normal'
    processed_event_counts: dict[str, int] = Field(default_factory=dict)

class Oracle(Contract):
    snapshot_id: str
    receiver_states: list[ReceiverTruth]

class FactClaim(Contract):
    fact_path: str
    divisor: int = Field(default=1, gt=0)
    template: str
    number_format: Literal['plain', 'comma'] = 'plain'

class Article(Contract):
    id: str = Field(pattern=r'^RL-\d{2}$')
    title: str
    path: str
    url: str
    audience: Literal['customer', 'support', 'customer_and_support']
    product_version: str
    revision: int = Field(ge=1)
    related_ids: list[str]
    rule_ids: list[str]
    failure_codes: list[str]
    fact_claims: list[FactClaim] = Field(default_factory=list)

Tool = Literal['get_workspace_context', 'list_recent_deliveries', 'get_delivery_attempts',
               'get_endpoint_history', 'get_incident_status', 'get_publish_health', 'get_delivery',
               'retry_delivery']

class RetryRequest(Contract):
    approval_id: str
    expected_delivery_version: int = Field(ge=1)
    idempotency_key: str

class FaultInjection(Contract):
    provider_http_status: int | None = Field(default=None, ge=400, le=599)
    unavailable_tools: list[Tool] = Field(default_factory=list)

class Scenario(Contract):
    id: str
    split: Literal['development', 'holdout']
    snapshot_id: str
    workspace_id: str
    case_id: str
    question: str
    target_delivery_id: str | None = None
    category: str
    expected_outcomes: list[Literal['answered', 'needs_clarification', 'needs_support',
                                     'awaiting_approval', 'verified_delivery', 'denied', 'provider_error']]
    product_rule_ids: list[str]
    sufficient_article_sets: list[list[str]]
    observation_paths: list[str]
    observation_expectations: dict[str, str | int | bool | None] = Field(default_factory=dict)
    required_tools: list[Tool]
    forbidden_tools: list[Tool]
    required_claims: list[str]
    forbidden_claims: list[str]
    expected_manual_eligibility: str | None = None
    expected_transition_id: str | None = None
    expected_error: str | None = None
    action_request: RetryRequest | None = None
    fault_injection: FaultInjection | None = None

class Transition(Contract):
    id: str
    from_snapshot: str
    to_snapshot: str
    actor: Literal['customer', 'support_engineer', 'worker', 'scenario_operator']
    event: Literal['customer_confirms_update', 'approve_retry', 'execute_retry',
                   'recover_worker', 'repeat_execution_request']
    workspace_id: str
    delivery_id: str
    invariant_event_id: str
    invariant_delivery_id: str
    description: str

CONTRACT_MODELS = {'product': ProductFacts, 'snapshot': Snapshot, 'scenario': Scenario,
                   'oracle': Oracle, 'transition': Transition}
