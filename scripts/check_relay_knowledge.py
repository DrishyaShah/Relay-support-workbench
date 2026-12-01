"""Measure source coverage for a small development set. No model calls or answer-quality verdicts."""
import argparse
import hashlib
import json
from pathlib import Path
from src.relay.dataset import ROOT, export_corpus
from src.relay.retrieval import get_retriever, MODEL, fingerprint, passages


def check():
    cases_path = ROOT / 'evaluations/relay-knowledge-cases.jsonl'
    cases = [json.loads(line) for line in cases_path.read_text().splitlines() if line.strip()]
    available = {row['article_id'] for row in export_corpus()}
    retriever = get_retriever()
    rows = []
    for case in cases:
        docs = retriever.search(case['question'])
        articles = {doc.metadata['article_id'] for doc in docs}
        covered = any(set(required) <= articles for required in case['sufficient_article_sets'])
        rows.append({**case, 'source_covered': covered, 'required_source_available': any(set(required) <= available for required in case['sufficient_article_sets']), 'passages': [
            {**doc.metadata, 'excerpt': doc.page_content} for doc in docs]})
    return {'kind': 'development_source_coverage', 'cases_sha256': hashlib.sha256(cases_path.read_bytes()).hexdigest(),
            'corpus_fingerprint': fingerprint(passages()), 'articles': len(available), 'available_article_ids': sorted(available), 'embedding_model': MODEL,
            'covered': sum(row['source_covered'] for row in rows), 'total': len(rows), 'results': rows,
            'limitations': 'Article presence measures candidate source coverage only, not passage sufficiency, answer correctness, or conversational helpfulness.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = check()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps({key: value for key, value in report.items() if key != 'results'}, indent=2))
    for row in report['results']:
        print(json.dumps({'id':row['id'], 'source_covered':row['source_covered'],
                          'retrieved_articles':[doc['article_id'] for doc in row['passages']]}))


if __name__ == '__main__':
    main()
