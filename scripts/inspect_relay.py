"""Inspect a case's public fixture view. Never print ground truth or evaluation expectations."""
import argparse
import json
from src.relay.dataset import load_scenarios, load_snapshots
from src.relay.projections import scoped_snapshot


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', default='DEV-01')
    parser.add_argument('--split', choices=['development', 'holdout'], default='development')
    args = parser.parse_args(argv)
    scenario = next((row for row in load_scenarios(split=args.split) if row.id == args.scenario), None)
    if scenario is None:
        parser.error('Scenario not found in the selected split')
    snapshot = load_snapshots()[scenario.snapshot_id]
    print(json.dumps({'scenario_id': scenario.id, 'question': scenario.question,
                      'observations': scoped_snapshot(snapshot, scenario.workspace_id)}, indent=2))

if __name__ == '__main__':
    main()
