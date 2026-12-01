"""Backend-only, off-path answer evaluations; never invoked by serving a chat response."""
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
from uuid import UUID
from src.relay.dataset import ROOT
from src.relay.storage import get_engine
from src.relay.providers import ProviderSettings, OpenAICompatibleProvider
from src.relay.evaluation_store import list_runs, review_run, get_evaluation
from src.relay.answer_evaluation import markdown_report


def export(record, output):
    # These reports contain conversation/evidence data. They are local administrative exports.
    output.mkdir(parents=True, exist_ok=True)
    base = output / record['id']
    base.with_suffix('.json').write_text(json.dumps(record, indent=2, ensure_ascii=False, default=str) + '\n')
    base.with_suffix('.md').write_text(markdown_report(record))
    print(json.dumps({'evaluation_id':record['id'], 'status':record['status'],
                      'json':str(base.with_suffix('.json')), 'markdown':str(base.with_suffix('.md'))}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    listing = actions.add_parser('list-runs', help='List recent run IDs without printing message bodies')
    listing.add_argument('--limit', type=int, default=20)
    listing.add_argument('--conversation-id', type=UUID)
    review = actions.add_parser('review', help='Evaluate a saved answer using the configured provider')
    review.add_argument('--run-id', type=UUID, required=True)
    review.add_argument('--live', action='store_true', help='Required acknowledgement that this makes a billable provider request')
    show = actions.add_parser('show', help='Export an existing evaluation without a provider call')
    show.add_argument('--evaluation-id', type=UUID, required=True)
    for subcommand in [review, show]:
        subcommand.add_argument('--output-dir', type=Path, default=ROOT / 'evaluations/results/answer-reviews')
    args = parser.parse_args()
    if args.action == 'review' and not args.live:
        parser.error('review requires --live; it sends the selected answer and evidence to the configured model')
    if args.action == 'list-runs':
        if not 1 <= args.limit <= 100:
            parser.error('--limit must be between 1 and 100')
        print(json.dumps(list_runs(get_engine(), args.limit, str(args.conversation_id) if args.conversation_id else None), default=str, indent=2))
        return 0
    try:
        if args.action == 'review':
            settings = ProviderSettings.from_env()
            settings = replace(settings, model=os.getenv('RELAY_EVAL_MODEL', settings.model))
            if not settings.api_key:
                parser.error('Configure the selected provider API key first')
            record = review_run(get_engine(), str(args.run_id), OpenAICompatibleProvider(settings), settings)
        else:
            record = get_evaluation(get_engine(), str(args.evaluation_id))
    except ValueError as error:
        raise SystemExit(str(error)) from error
    export(record, args.output_dir)
    return 0 if record['status'] == 'complete' else 1


if __name__ == '__main__':
    raise SystemExit(main())
