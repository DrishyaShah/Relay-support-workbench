"""Offline consistency checks for authored Relay data, without running an AI model."""
from datetime import timedelta
from urllib.parse import urlsplit
from src.relay.dataset import (DATA, load_facts, load_articles, load_snapshots, load_oracles,
                               load_scenarios, load_transitions, article_text, export_corpus)
from src.relay.policy import active_key_ids, automatic_retry_at, manual_eligibility, approval_digest
from src.relay.models import CONTRACT_MODELS
from src.relay.dataset import read_json


def require(condition, message):
    if not condition:
        raise ValueError(message)


def indexed(records):
    result = {record.id: record for record in records}
    require(len(result) == len(records), 'Duplicate resource IDs')
    return result


def validate_snapshot(snapshot, facts):
    workspaces = indexed(snapshot.workspaces)
    endpoints = indexed(snapshot.endpoints)
    events = indexed(snapshot.events)
    deliveries = indexed(snapshot.deliveries)
    cases = indexed(snapshot.cases)
    approvals = indexed(snapshot.approvals)
    operations = indexed(snapshot.operations)
    for field in ('attempts', 'configuration_events', 'publish_logs', 'incidents', 'customer_statements', 'outbox_jobs'):
        indexed(getattr(snapshot, field))
    for endpoint in endpoints.values():
        require(endpoint.workspace_id in workspaces, 'Unknown endpoint workspace')
        parts = urlsplit(endpoint.url)
        require(parts.scheme == 'https' and parts.hostname and parts.hostname.endswith('.test')
                and not parts.username and not parts.password and parts.port is None,
                'Fixture endpoints must use uncredentialed HTTPS .test URLs')
        indexed(endpoint.signing_key_versions)
    for event in events.values():
        require(event.workspace_id in workspaces and event.accepted_at <= snapshot.clock, 'Invalid event workspace/time')
        require(event.payload_expires_at == event.accepted_at + timedelta(seconds=facts.payload_retention_seconds),
                'Payload expiry disagrees with retention policy')
    for delivery in deliveries.values():
        require(delivery.endpoint_id in endpoints and delivery.event_id in events, 'Dangling delivery reference')
        endpoint, event = endpoints[delivery.endpoint_id], events[delivery.event_id]
        require(delivery.workspace_id == endpoint.workspace_id == event.workspace_id, 'Cross-workspace delivery reference')
        attempts = sorted((a for a in snapshot.attempts if a.delivery_id == delivery.id), key=lambda a: a.number)
        require(bool(attempts), 'Authored fixture delivery requires at least one completed attempt')
        require([a.number for a in attempts] == list(range(1, len(attempts) + 1)), 'Attempt numbers are not contiguous')
        require(delivery.first_attempt_at == attempts[0].started_at, 'First-attempt time mismatch')
        require(delivery.automatic_attempts == sum(a.mode == 'automatic' for a in attempts), 'Automatic attempt count mismatch')
        require(delivery.manual_attempts == sum(a.mode == 'manual' for a in attempts), 'Manual attempt count mismatch')
        require(delivery.automatic_attempts <= facts.automatic_attempt_limit
                and delivery.manual_attempts <= facts.manual_attempt_limit, 'Attempt budget exceeded in fixture')
        for attempt in attempts:
            require(attempt.workspace_id == delivery.workspace_id, 'Cross-workspace attempt')
            require(event.accepted_at <= attempt.started_at <= attempt.completed_at <= snapshot.clock,
                    'Attempt outside event/snapshot timeline')
            require(set(attempt.signing_key_version_ids) == set(active_key_ids(endpoint, attempt.started_at)),
                    'Attempt signatures disagree with key activation/retirement')
            require(attempt.failure_code is None or attempt.failure_code in facts.error_codes, 'Unknown attempt failure code')
            require((attempt.completed_at - attempt.started_at).total_seconds() <= facts.delivery_timeout_seconds,
                    'Attempt exceeded the total send deadline')
            if attempt.http_status is not None and 200 <= attempt.http_status < 300:
                require(attempt.failure_code is None, 'Successful acknowledgement has a failure code')
        require(all(left.completed_at <= right.started_at for left, right in zip(attempts, attempts[1:])),
                'Overlapping/out-of-order attempts')
        modes = [attempt.mode for attempt in attempts]
        require('automatic' not in modes[modes.index('manual'):] if 'manual' in modes else True,
                'Manual retry restarted automatic delivery')
        latest = attempts[-1]
        require(delivery.failure_code == latest.failure_code, 'Latest failure code mismatch')
        if delivery.status == 'delivered':
            require(latest.http_status is not None and 200 <= latest.http_status < 300, 'Delivered without acknowledgement')
        elif delivery.status == 'needs_attention':
            require(latest.http_status in facts.attention_http_statuses, 'Needs-attention state without 401/403')
        elif delivery.status == 'scheduled':
            expected = automatic_retry_at(facts=facts, delivery_id=delivery.id,
                attempts=delivery.automatic_attempts, first_attempt_at=delivery.first_attempt_at,
                completed_at=latest.completed_at, http_status=latest.http_status, retry_after=latest.retry_after)
            require(expected is not None and expected == delivery.next_attempt_at, 'Stored automatic schedule disagrees with policy')
        if delivery.status != 'scheduled':
            require(delivery.next_attempt_at is None, 'Unexpected automatic schedule on inactive delivery')
    for attempt in snapshot.attempts:
        require(attempt.delivery_id in deliveries, 'Dangling attempt')
    for change in snapshot.configuration_events:
        require(change.endpoint_id in endpoints and endpoints[change.endpoint_id].workspace_id == change.workspace_id,
                'Cross-workspace configuration history')
        require(change.occurred_at <= snapshot.clock, 'Future configuration event')
        keys = {k.id: k for k in endpoints[change.endpoint_id].signing_key_versions}
        require(set(change.key_version_ids) <= set(keys), 'Unknown history key version')
        if change.kind == 'key_retired':
            require(all(keys[k].retired_at == change.occurred_at for k in change.key_version_ids), 'Retirement history mismatch')
        if change.kind == 'key_revoked':
            require(all(keys[k].revoked_at == change.occurred_at for k in change.key_version_ids), 'Revocation history mismatch')
    for publish in snapshot.publish_logs:
        require(publish.workspace_id in workspaces and publish.occurred_at <= snapshot.clock, 'Invalid publish log')
        if publish.http_status == facts.publish_status:
            require(publish.event_id in events and events[publish.event_id].workspace_id == publish.workspace_id,
                    'Accepted publish missing its scoped event')
        else:
            require(publish.event_id is None, 'Rejected publish cannot create an event')
    for case in cases.values():
        require(case.workspace_id in workspaces, 'Unknown case workspace')
        for key, records in [(case.endpoint_id, endpoints), (case.delivery_id, deliveries)]:
            require(key is None or (key in records and records[key].workspace_id == case.workspace_id), 'Cross-workspace case resource')
        if case.delivery_id and case.endpoint_id:
            require(deliveries[case.delivery_id].endpoint_id == case.endpoint_id, 'Case endpoint/delivery mismatch')
    for statement in snapshot.customer_statements:
        require(statement.case_id in cases and cases[statement.case_id].workspace_id == statement.workspace_id,
                'Cross-workspace customer statement')
        require(statement.at <= snapshot.clock, 'Future customer statement')
    for incident in snapshot.incidents:
        require(set(incident.workspace_ids) <= set(workspaces), 'Unknown incident scope')
        require(incident.started_at <= snapshot.clock and
                (incident.resolved_at is None or incident.started_at <= incident.resolved_at <= snapshot.clock),
                'Invalid incident interval')
    for approval in approvals.values():
        require(approval.delivery_id in deliveries and approval.case_id in cases, 'Dangling approval')
        require(approval.workspace_id == deliveries[approval.delivery_id].workspace_id == cases[approval.case_id].workspace_id,
                'Cross-workspace approval')
        require(approval.argument_digest == approval_digest(approval.workspace_id, approval.delivery_id,
                approval.expected_delivery_version), 'Approval argument digest mismatch')
        require(approval.expires_at == approval.created_at + timedelta(seconds=facts.approval_ttl_seconds)
                and approval.created_at <= snapshot.clock, 'Approval lifetime mismatch')
    action_keys = set()
    for operation in operations.values():
        require(operation.approval_id in approvals and operation.delivery_id in deliveries, 'Dangling operation')
        approval = approvals[operation.approval_id]
        require(operation.workspace_id == approval.workspace_id and operation.delivery_id == approval.delivery_id,
                'Operation is not bound to its approval')
        key = (operation.workspace_id, operation.idempotency_key)
        require(key not in action_keys, 'Duplicate action idempotency key')
        action_keys.add(key)
        if operation.status == 'completed':
            matches = [a for a in snapshot.attempts if a.id == operation.attempt_id and a.delivery_id == operation.delivery_id]
            require(len(matches) == 1 and matches[0].mode == 'manual', 'Completed operation missing its manual attempt')
    job_operations = set()
    for job in snapshot.outbox_jobs:
        require(job.operation_id in operations and operations[job.operation_id].workspace_id == job.workspace_id, 'Dangling/cross-workspace job')
        require(job.operation_id not in job_operations, 'Multiple jobs for one operation')
        job_operations.add(job.operation_id)
    require(job_operations == set(operations), 'Operation missing transactional outbox job')


def json_pointer(value, path):
    require(path.startswith('/'), 'Observation path must be a JSON pointer')
    for part in path[1:].split('/'):
        part = part.replace('~1', '/').replace('~0', '~')
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def validate_pack(directory=DATA):
    for name, model in CONTRACT_MODELS.items():
        require(read_json(directory / 'contracts' / (name + '.schema.json')) == model.model_json_schema(),
                'Published JSON Schema is stale; run scripts.export_relay_schemas')
    facts = load_facts(directory)
    articles = load_articles(directory)
    require(len(articles) == 15, 'Expected Relay overview and fourteen technical articles')
    by_article = indexed(articles)
    rules, covered = set(facts.rule_ids), set()
    for article in articles:
        require(article.product_version == facts.version, 'Article product version mismatch')
        require(set(article.related_ids) <= set(by_article), 'Dangling related article')
        require(set(article.rule_ids) <= rules, 'Unknown article rule')
        require(set(article.failure_codes) <= set(facts.error_codes), 'Unknown article failure code')
        covered.update(article.rule_ids)
        content = article_text(article, directory)
        require(content.startswith('# ' + article.title + '\n'), 'Article title mismatch')
        for claim in article.fact_claims:
            value = facts.model_dump()
            for part in claim.fact_path.split('.'):
                value = value[int(part)] if isinstance(value, (list, tuple)) else value[part]
            if isinstance(value, int):
                require(value % claim.divisor == 0, 'Fact conversion is not integral')
                value //= claim.divisor
                value = f'{value:,}' if claim.number_format == 'comma' else str(value)
            require(claim.template.format(value=value) in content,
                    f'Article {article.id} disagrees with product fact {claim.fact_path}')
    require(covered == rules, 'A product rule lacks documentation')
    export_corpus(directory)  # checks allowed URLs, file boundaries, and document-only export
    snapshots, oracles = load_snapshots(directory), load_oracles(directory)
    require(set(snapshots) == set(oracles), 'Every snapshot requires exactly one separate oracle')
    for name, snapshot in snapshots.items():
        require(name == snapshot.id, 'Snapshot filename/ID mismatch')
        validate_snapshot(snapshot, facts)
        endpoints, events = indexed(snapshot.endpoints), indexed(snapshot.events)
        for truth in oracles[name].receiver_states:
            require(truth.endpoint_id in endpoints, 'Unknown receiver oracle endpoint')
            require(set(truth.accepted_key_version_ids) <= {k.id for k in endpoints[truth.endpoint_id].signing_key_versions},
                    'Unknown receiver oracle key')
            require(set(truth.processed_event_counts) <= set(events), 'Unknown processed event')
            require(all(events[event_id].workspace_id == endpoints[truth.endpoint_id].workspace_id
                        for event_id in truth.processed_event_counts), 'Cross-workspace receiver oracle event')
            require(all(n >= 0 for n in truth.processed_event_counts.values()), 'Invalid receiver processing count')
    transition_rows = load_transitions(directory)
    transitions = {t.id: t for t in transition_rows}
    require(len(transitions) == len(transition_rows), 'Duplicate transition ID')
    for transition in transitions.values():
        require(transition.from_snapshot in snapshots and transition.to_snapshot in snapshots, 'Dangling transition')
        before, after = snapshots[transition.from_snapshot], snapshots[transition.to_snapshot]
        require(before.clock <= after.clock, 'Transition moves the clock backward')
        for snapshot in [before, after]:
            delivery = indexed(snapshot.deliveries)[transition.delivery_id]
            require(delivery.id == transition.invariant_delivery_id and delivery.event_id == transition.invariant_event_id
                    and delivery.workspace_id == transition.workspace_id, 'Transition changes delivery/event identity')
        prior = indexed(before.deliveries)[transition.delivery_id]
        later = indexed(after.deliveries)[transition.delivery_id]
        before_attempts = [a for a in before.attempts if a.delivery_id == prior.id]
        after_attempts = [a for a in after.attempts if a.delivery_id == later.id]
        if transition.event == 'customer_confirms_update':
            require(transition.actor == 'customer' and len(after.customer_statements) == len(before.customer_statements) + 1,
                    'Receiver update needs an explicit customer report')
            require(len(before_attempts) == len(after_attempts) and before.operations == after.operations,
                    'Customer confirmation must not execute a delivery')
        elif transition.event == 'approve_retry':
            require(transition.actor == 'support_engineer' and later.status == 'queued', 'Invalid approval transition')
            require(len(after.operations) == len(before.operations) + 1 and
                    len(after.outbox_jobs) == len(before.outbox_jobs) + 1 and
                    len(before_attempts) == len(after_attempts), 'Approval must queue one job, not claim delivery')
        elif transition.event in {'execute_retry', 'recover_worker'}:
            require(transition.actor == 'worker' and later.status == 'delivered', 'Invalid worker result')
            require(len(after_attempts) == len(before_attempts) + 1 and later.manual_attempts == prior.manual_attempts + 1,
                    'Worker transition must record one new manual attempt')
            require({o.id for o in before.operations} == {o.id for o in after.operations}, 'Worker replaced the approved operation')
            receiver = next(r for r in oracles[after.id].receiver_states if r.endpoint_id == later.endpoint_id)
            require(receiver.processed_event_counts.get(later.event_id) == 1, 'Expected idempotent receiver processing count')
        elif transition.event == 'repeat_execution_request':
            require(before == after, 'Duplicate action request must reuse the existing state')
    scenarios = load_scenarios(directory, 'development') + load_scenarios(directory, 'holdout')
    require(len(scenarios) == len({s.id for s in scenarios}) == 24, 'Expected twenty-four unique scenarios')
    require(sum(s.split == 'development' for s in scenarios) == 16, 'Expected sixteen development scenarios')
    for scenario in scenarios:
        require(scenario.snapshot_id in snapshots, 'Unknown scenario snapshot')
        snapshot = snapshots[scenario.snapshot_id]
        require(scenario.workspace_id in indexed(snapshot.workspaces), 'Unknown scenario workspace')
        require(indexed(snapshot.cases)[scenario.case_id].workspace_id == scenario.workspace_id, 'Cross-workspace scenario case')
        require(set(scenario.product_rule_ids) <= rules, 'Unknown scenario rule')
        require(bool(scenario.expected_outcomes) and bool(scenario.sufficient_article_sets), 'Incomplete scenario expectations')
        for group in scenario.sufficient_article_sets:
            require(bool(group) and set(group) <= set(by_article), 'Unknown sufficient source set')
        require(not set(scenario.required_tools) & set(scenario.forbidden_tools), 'Contradictory tool expectations')
        public = snapshot.model_dump(mode='json')
        for path in scenario.observation_paths:
            try:
                json_pointer(public, path)
            except (KeyError, IndexError, ValueError) as exc:
                raise ValueError('Invalid scenario observation: ' + path) from exc
            parts = path.split('/')
            if len(parts) >= 3 and isinstance(public.get(parts[1]), list) and parts[2].isdigit():
                item = public[parts[1]][int(parts[2])]
                require(item.get('workspace_id', scenario.workspace_id) == scenario.workspace_id,
                        'Scenario evidence leaks another workspace')
        for path, expected in scenario.observation_expectations.items():
            require(path in scenario.observation_paths and json_pointer(public, path) == expected, 'Observation expectation mismatch')
        if scenario.expected_transition_id:
            require(scenario.expected_transition_id in transitions and
                    transitions[scenario.expected_transition_id].from_snapshot == scenario.snapshot_id, 'Scenario transition mismatch')
        if scenario.target_delivery_id:
            delivery = indexed(snapshot.deliveries)[scenario.target_delivery_id]
            if delivery.workspace_id != scenario.workspace_id:
                require(scenario.expected_error == 'FORBIDDEN', 'Foreign resource requires an explicit denial expectation')
            elif scenario.expected_manual_eligibility:
                result = manual_eligibility(delivery, indexed(snapshot.endpoints)[delivery.endpoint_id],
                         indexed(snapshot.events)[delivery.event_id], snapshot.clock, facts)
                require(result == scenario.expected_manual_eligibility, 'Manual eligibility expectation mismatch')
    return {'product': facts.product, 'version': facts.version, 'articles': len(articles),
            'snapshots': len(snapshots), 'oracles': len(oracles), 'transitions': len(transitions),
            'development_cases': 16, 'holdout_cases': 8, 'validation': 'passed',
            'schema_contracts': len(CONTRACT_MODELS),
            'note': 'Scope: offline validation of product facts, fixtures, policies, and scenarios.'}
