"""Local BM25 retrieval using SQLite FTS5, with no extra model or dependency."""
import re
import sqlite3
import threading
import weakref

# Remove conversational filler, preserving technical identifiers and negation.
STOP_WORDS = set('a an the is are was were do does did can could would should how what '
                 'which who when where why i my our me we you your it its this that these '
                 'those in on at to for of and or with by as be been have has please tell '
                 'about'.split())


class LexicalIndex:
    def __init__(self, documents):
        self.documents = {doc.metadata['chunk_id']: doc for doc in documents}
        self.lock = threading.Lock()
        self.connection = sqlite3.connect(':memory:', check_same_thread=False)
        self._finalizer = weakref.finalize(self, self.connection.close)
        self.connection.execute(
            "CREATE VIRTUAL TABLE passages USING fts5(chunk_id UNINDEXED, content, tokenize='porter unicode61')")
        self.connection.executemany('INSERT INTO passages(chunk_id, content) VALUES (?, ?)',
                                    [(key, doc.page_content) for key, doc in self.documents.items()])
        self.connection.commit()

    def search(self, query, limit=20):
        # Only literal tokens enter FTS syntax. User operators/quotes are not executed.
        terms = list(dict.fromkeys(token for token in re.findall(r'\w+', query.lower())
                                   if token not in STOP_WORDS))[:64]
        if not terms or limit <= 0:
            return []
        expression = ' OR '.join('"' + term + '"' for term in terms)
        with self.lock:
            rows = self.connection.execute(
                'SELECT chunk_id FROM passages WHERE passages MATCH ? '
                'ORDER BY bm25(passages), chunk_id LIMIT ?', (expression, limit)).fetchall()
        return [self.documents[row[0]] for row in rows]

    def close(self):
        self._finalizer()


def fuse_rankings(*rankings, limit=3, rank_constant=60):
    """Equal-weight reciprocal rank fusion, deduplicated by evidence chunk ID."""
    scores, documents = {}, {}
    for ranking in rankings:
        seen = set()
        for rank, document in enumerate(ranking, start=1):
            key = document.metadata['chunk_id']
            if key in seen:
                continue
            seen.add(key)
            documents[key] = document
            scores[key] = scores.get(key, 0) + 1 / (rank_constant + rank)
    ordered = sorted(scores, key=lambda key: (-scores[key], key))[:limit]
    return [documents[key] for key in ordered]
