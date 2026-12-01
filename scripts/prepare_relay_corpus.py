"""Export only versioned Relay knowledge articles. Never read evaluation or fixture oracles."""
import argparse
import hashlib
import json
from pathlib import Path
from src.relay.dataset import ROOT, DATA, export_corpus


def prepare(output_dir, directory=DATA):
    records = export_corpus(directory)
    encoded = ''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in records)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / 'corpus.jsonl').write_text(encoded)
    report = {'knowledge_base': 'relay', 'documents': len(records),
              'corpus_sha256': hashlib.sha256(encoded.encode()).hexdigest(),
              'product_version': records[0]['product_version'] if records else None,
              'includes_customer_data': False, 'includes_ground_truth': False}
    (output_dir / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'data/relay')
    args = parser.parse_args()
    print(json.dumps(prepare(args.output_dir), indent=2))

if __name__ == '__main__':
    main()
