"""Pure fixture projections for a workspace supplied by the caller."""
from typing import Literal

from pydantic import AwareDatetime, BaseModel

from src.relay.models import Snapshot


def scoped_snapshot(snapshot: Snapshot, workspace_id: str):
    if workspace_id not in {workspace.id for workspace in snapshot.workspaces}:
        raise PermissionError('Workspace is unavailable')
    public = snapshot.model_dump(mode='json')
    result = {'schema_version': public['schema_version'], 'id': public['id'], 'clock': public['clock']}
    for name, records in public.items():
        if not isinstance(records, list):
            continue
        if name == 'workspaces':
            result[name] = [record for record in records if record['id'] == workspace_id]
        elif name == 'incidents':
            result[name] = [{**record, 'workspace_ids': [workspace_id] if record['workspace_ids'] else []}
                            for record in records if not record['workspace_ids'] or workspace_id in record['workspace_ids']]
        else:
            result[name] = [record for record in records if record['workspace_id'] == workspace_id]
    return result


def _workspace_delivery(snapshot: Snapshot, workspace_id: str, delivery_id: str):
    if workspace_id not in {item.id for item in snapshot.workspaces}:
        raise PermissionError('Workspace is unavailable')
    match = next((row for row in snapshot.deliveries
                  if row.workspace_id == workspace_id and row.id == delivery_id), None)
    if match is None:
        raise PermissionError('Delivery is unavailable in the active workspace')
    return match


def scoped_delivery(snapshot: Snapshot, workspace_id: str, delivery_id: str):
    return _workspace_delivery(snapshot, workspace_id, delivery_id).model_dump(mode='json')


class DeliveryAttemptView(BaseModel):
    number: int
    mode: Literal['automatic', 'manual']
    started_at: AwareDatetime
    duration_ms: int
    http_status: int | None
    failure_code: str | None


class DeliveryInspection(BaseModel):
    delivery_id: str
    resource_version: int
    observed_at: AwareDatetime
    event_id: str
    event_type: str
    endpoint_name: str
    status: Literal['pending', 'scheduled', 'queued', 'in_flight', 'needs_attention', 'failed', 'delivered']
    failure_code: str | None
    next_attempt_at: AwareDatetime | None
    attempts: list[DeliveryAttemptView]


def inspect_delivery(snapshot: Snapshot, workspace_id: str, delivery_id: str):
    delivery = _workspace_delivery(snapshot, workspace_id, delivery_id)
    endpoint = next((item for item in snapshot.endpoints
                     if item.id == delivery.endpoint_id and item.workspace_id == workspace_id), None)
    event = next((item for item in snapshot.events
                  if item.id == delivery.event_id and item.workspace_id == workspace_id), None)
    if endpoint is None or event is None:
        raise PermissionError('Delivery is unavailable in the active workspace')
    attempts = sorted(
        (item for item in snapshot.attempts
         if item.delivery_id == delivery.id and item.workspace_id == workspace_id),
        key=lambda item: item.number,
    )
    return DeliveryInspection(
        delivery_id=delivery.id,
        resource_version=delivery.version,
        observed_at=snapshot.clock,
        event_id=event.id,
        event_type=event.event_type,
        endpoint_name=endpoint.name,
        status=delivery.status,
        failure_code=delivery.failure_code,
        next_attempt_at=delivery.next_attempt_at,
        attempts=[
            DeliveryAttemptView(
                number=attempt.number,
                mode=attempt.mode,
                started_at=attempt.started_at,
                duration_ms=round((attempt.completed_at - attempt.started_at).total_seconds() * 1000),
                http_status=attempt.http_status,
                failure_code=attempt.failure_code,
            )
            for attempt in attempts
        ],
    )
