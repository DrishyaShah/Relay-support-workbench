"""Load Relay assets locally. Corpus export reads articles only, never fixtures or oracles."""
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit
from src.relay.models import ProductFacts, Article, Snapshot, Oracle, Scenario, Transition

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'relay'


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def load_facts(directory=DATA):
    return ProductFacts.model_validate(read_json(Path(directory) / 'product.json'))


def load_articles(directory=DATA):
    return [Article.model_validate(row) for row in read_json(Path(directory) / 'knowledge/manifest.json')]


def load_snapshots(directory=DATA):
    return {p.stem: Snapshot.model_validate(read_json(p))
            for p in sorted((Path(directory) / 'fixtures/snapshots').glob('*.json'))}


def load_oracles(directory=DATA):
    # Test/evaluation code must opt into this loader; it is not used by corpus export.
    rows = read_json(Path(directory) / 'fixtures/ground_truth.json')
    result = {row['snapshot_id']: Oracle.model_validate(row) for row in rows}
    if len(result) != len(rows):
        raise ValueError('Duplicate snapshot oracle')
    return result


def load_scenarios(directory=DATA, split='development'):
    if split not in {'development', 'holdout'}:
        raise ValueError('Split must be development or holdout')
    path = Path(directory) / 'evaluations' / (split + '.jsonl')
    cases = [Scenario.model_validate_json(line) for line in path.read_text().splitlines() if line.strip()]
    if any(case.split != split for case in cases):
        raise ValueError('Scenario split does not match its file')
    return cases


def load_transitions(directory=DATA):
    return [Transition.model_validate(row) for row in read_json(Path(directory) / 'fixtures/transitions.json')]


def article_text(article, directory=DATA):
    base = (Path(directory) / 'knowledge').resolve()
    path = (base / article.path).resolve()
    if not path.is_relative_to(base) or not path.is_file() or path.suffix != '.md':
        raise ValueError('Article path must be a Markdown file within knowledge/')
    return path.read_text(encoding='utf-8')


def export_corpus(directory=DATA):
    records = []
    seen = set()
    for article in load_articles(directory):
        url = urlsplit(article.url)
        if (url.scheme != 'https' or url.netloc != 'docs.relay.test' or url.query or url.fragment
                or article.url in seen):
            raise ValueError('Relay articles require unique canonical docs.relay.test URLs')
        seen.add(article.url)
        content = article_text(article, directory)
        records.append({'knowledge_base': 'relay', 'article_id': article.id,
                        'title': article.title, 'url': article.url,
                        'product_version': article.product_version, 'revision': article.revision,
                        'audience': article.audience, 'source_id': hashlib.sha256(article.url.encode()).hexdigest(),
                        'version': hashlib.sha256(content.encode()).hexdigest(), 'content': content})
    return records
