from concurrent.futures import ThreadPoolExecutor
from langchain_core.documents import Document
from src.lexical import LexicalIndex, fuse_rankings

def doc(key, content):
    return Document(page_content=content, metadata={'chunk_id': key,
        'url': 'https://docs.relay.test/' + key, 'version': 'v1'})

def test_bm25_finds_explicit_permission_evidence_and_handles_inflections():
    irrelevant = doc('restricted', 'Restricted assets may be hidden from users.')
    relevant = doc('default', 'By default users can discover glossaries regardless of their role.')
    index = LexicalIndex([irrelevant, relevant])
    try:
        assert index.search('Can a user discover a glossary by default?')[0] == relevant
        assert index.search('glossary')[0] == relevant
    finally:
        index.close()

def test_literal_queries_cannot_change_fts_or_sql_structure():
    relevant = doc('known', 'An API returns the error AUTH_403 when credentials fail.')
    index = LexicalIndex([relevant])
    try:
        for query in ['" OR * NOT (', "'); DROP TABLE passages; --", '[bad syntax]', '', 'the and of']:
            index.search(query)
        assert index.search('AUTH_403')[0] == relevant
    finally:
        index.close()

def test_shared_index_can_be_queried_from_multiple_threads():
    relevant = doc('known', 'Configure Okta SSO for Amazon Redshift.')
    index = LexicalIndex([relevant])
    try:
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(index.search, ['Okta'] * 8))
        assert all(result == [relevant] for result in results)
    finally:
        index.close()

def test_fusion_promotes_cross_retriever_agreement_and_deduplicates():
    dense_only = doc('dense', 'Semantic match')
    shared = doc('shared', 'Exact and semantic match')
    lexical_only = doc('lexical', 'Exact identifier match')
    result = fuse_rankings([dense_only, shared], [lexical_only, shared, shared])
    assert result[0] == shared
    assert len({d.metadata['chunk_id'] for d in result}) == 3
    assert fuse_rankings([shared], []) == [shared]
    assert fuse_rankings([], []) == []
