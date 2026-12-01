"""Validate Relay product facts, articles, fixtures, scenarios, and signing vectors offline."""
import argparse
import hashlib
import json
from pathlib import Path
from src.relay.dataset import DATA
from src.relay.validation import validate_pack
from src.relay.vectors import validate_signing_vectors


def validate(directory=DATA):
    report = validate_pack(directory)
    report['signing_vectors'] = validate_signing_vectors(directory)
    assets = [directory / 'product.json', *sorted((directory / 'knowledge').glob('*')),
              *sorted((directory / 'contracts').glob('*.json')),
              *sorted((directory / 'fixtures').glob('*.json')),
              *sorted((directory / 'fixtures/snapshots').glob('*.json')),
              *sorted((directory / 'evaluations').glob('*.jsonl'))]
    report['asset_sha256'] = {str(p.relative_to(directory)): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in assets if p.is_file()}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=DATA)
    parser.add_argument('--report', type=Path, help='Optional report path; does not run model calls or delivery actions')
    args = parser.parse_args()
    report = validate(args.directory)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({key: value for key, value in report.items() if key != 'asset_sha256'}, indent=2))

if __name__ == '__main__':
    main()
