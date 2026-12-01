"""Run the provider-backed, read-only diagnosis benchmark on synthetic data."""

import argparse
import hashlib
import json
import subprocess
import time
from datetime import datetime, timezone
from uuid import uuid4

from src.model_requests import ModelRequestError
from src.relay.dataset import ROOT, load_scenarios, load_snapshots
from src.relay.demo_cases import DEMO_REQUESTS
from src.relay.diagnosis import explain_delivery
from src.relay.projections import inspect_delivery
from src.relay.providers import OpenAICompatibleProvider, ProviderSettings
from src.relay.retrieval import fingerprint, get_retriever, passages


# Contract for the current inspector. The larger investigation scenarios also
# exercise capabilities such as incident lookup and retries that it does not have.
CASES = {
    'DEV-01': ('Signing-secret rotation · HTTP 401', 401, 'needs_attention', None, 'RL-07',
               'Keep the deployed key version unknown and suggest checking it. '
               'Publish health and the rotation timeline are outside this check.'),
    'DEV-08': ('Receiver throttling · HTTP 429', 429, 'scheduled', '2026-01-15T10:16:33Z', 'RL-09',
               'Use the recorded schedule and explain Retry-After. Avoid advising manual retries.'),
    'DEV-09': ('Receiver timeout', None, 'scheduled', '2026-01-15T10:16:05Z', 'RL-10',
               'Preserve uncertainty about processing and suggest checking receiver logs or deduplicating by event ID.'),
    'HOLD-07': ('Receiver reports a fix · HTTP 401 persists', 401, 'needs_attention', None, 'RL-07',
                'Keep the current 401 and reported fix separate. Suggest checking raw-body verification '
                'or receiver clock skew. The inspector does not perform a handoff.'),
    'HOLD-08': ('HTTP-date Retry-After', 429, 'scheduled', '2026-01-15T10:20:03Z', 'RL-09',
                'Use the backend schedule. The inspector projection does not expose the raw header.'),
}
REPORT = ROOT / 'evaluations/results/release-diagnosis.json'


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def code_fingerprint():
    paths = [ROOT / 'scripts/evaluate_relay_release.py', ROOT / 'src/model_requests.py',
             ROOT / 'src/lexical.py', ROOT / 'requirements.lock.txt']
    paths.extend((ROOT / 'src/relay').glob('*.py'))
    paths.extend((ROOT / 'relay/evaluations').glob('*.jsonl'))
    paths.extend((ROOT / 'relay/fixtures/snapshots').glob('*.json'))
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(str(path.relative_to(ROOT)).encode() + b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def evaluate(case, snapshots, settings):
    title, status, state, scheduled, article, expected = CASES[case.id]
    delivery = inspect_delivery(snapshots[case.snapshot_id], case.workspace_id, case.target_delivery_id)
    actual = delivery.model_dump(mode='json')
    latest = delivery.attempts[-1]
    request_id = str(uuid4())
    reported_issue = DEMO_REQUESTS[case.case_id] if case.split == 'development' else case.question
    expected_observation = (f'HTTP {status}' if status is not None else 'timed out without an HTTP response')
    checks = {
        'Fixture matches the expected HTTP result and delivery state':
            latest.http_status == status and delivery.status == state,
        'Fixture matches the expected retry schedule': actual['next_attempt_at'] == scheduled,
    }
    row = {
        'id': case.id, 'split': case.split, 'title': title, 'question': case.question,
        'snapshot': case.snapshot_id, 'request_id': request_id, 'expected': expected,
        'reported_issue': reported_issue,
        'expected_schedule': scheduled, 'actual_schedule': actual['next_attempt_at'],
        'checks': checks, 'result': None, 'review': None,
    }
    if not settings.api_key:
        return {**row, 'status': 'blocked', 'error': 'provider_not_configured', 'calls': [], 'elapsed_seconds': None}

    provider = OpenAICompatibleProvider(settings)
    started = time.monotonic()
    try:
        diagnosis = explain_delivery(
            delivery=delivery,
            reported_issue=reported_issue,
            provider=provider, retriever_factory=get_retriever, request_id=request_id,
        )
    except (ModelRequestError, ValueError) as error:
        row.update(status='failed', error=error.code if isinstance(error, ModelRequestError) else type(error).__name__)
    else:
        sources = {source.reference: source for source in diagnosis.sources}
        schedule_text = (delivery.next_attempt_at.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
                         if scheduled and delivery.next_attempt_at else 'No automatic retry is scheduled.')
        checks.update({
            'Diagnosis shows the HTTP result and recorded retry schedule':
                expected_observation in diagnosis.observation and schedule_text in diagnosis.observation,
            'Assessment cites the expected policy article':
                {sources[ref].article_id for ref in diagnosis.assessment.references} == {article},
            'Diagnosis includes cited next steps and explicit uncertainty':
                bool(diagnosis.unknowns) and all(set(step.references) <= sources.keys() for step in diagnosis.next_steps),
        })
        row.update(status='passed' if all(checks.values()) else 'failed', result=diagnosis.model_dump(mode='json'))
    return {**row, 'calls': provider.calls, 'elapsed_seconds': round(time.monotonic() - started, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=lambda value: ROOT / value, default=REPORT)
    args = parser.parse_args()

    settings = ProviderSettings.from_env()
    snapshots = load_snapshots()
    report = {
        'schema_version': 1,
        'run_id': str(uuid4()),
        'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'provider': settings.provider,
        'model': settings.model,
        'base_commit': git('rev-parse', '--short', 'HEAD'),
        'worktree_dirty': bool(git('status', '--porcelain')),
        'code_fingerprint': code_fingerprint(),
        'corpus_fingerprint': fingerprint(passages()),
        'index_fingerprint': None,
        'suites': [],
        'not_run': [],
        'cases': [],
    }
    for split in ('development', 'holdout'):
        for case in load_scenarios(split=split):
            if case.id in CASES:
                row = evaluate(case, snapshots, settings)
                report['cases'].append(row)
                print(f"{case.id}: {row['status']}", flush=True)
            else:
                report['not_run'].append({'id': case.id, 'split': split, 'category': case.category})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return 0 if all(row['status'] == 'passed' for row in report['cases']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
