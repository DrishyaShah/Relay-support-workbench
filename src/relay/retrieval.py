"""Small, versioned local dense index + BM25. Only approved Relay articles are indexed."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path
import numpy as np
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from src.relay.answer_timing import phase
from src.relay.dataset import ROOT, export_corpus
from src.lexical import LexicalIndex, fuse_rankings

INDEX = ROOT / 'data/relay/search.npz'
MODEL = 'sentence-transformers/all-MiniLM-L6-v2'


def passages():
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
    docs = []
    for row in export_corpus():
        for position, content in enumerate(splitter.split_text(row['content'])):
            key = hashlib.sha256(f"{row['version']}:{position}:{content}".encode()).hexdigest()
            docs.append(Document(page_content=content, metadata={
                k: row[k] for k in ('article_id', 'title', 'url', 'version', 'revision')
            } | {'chunk_id': key}))
    return docs


def fingerprint(docs):
    return hashlib.sha256(json.dumps([d.metadata['chunk_id'] for d in docs]).encode()).hexdigest()


@lru_cache(maxsize=1)
def encoder(allow_download=False):
    with phase('encoder_load'):
        from sentence_transformers import SentenceTransformer
        return SentenceTransformer(MODEL, cache_folder=str(ROOT / 'data/model-cache'), local_files_only=not allow_download)


def build_index(path=INDEX, *, allow_download=False):
    docs = passages()
    vectors = encoder(allow_download).encode([d.page_content for d in docs], normalize_embeddings=True)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(path).with_suffix('.tmp')
    with temporary.open('wb') as target:
        np.savez_compressed(target, vectors=vectors, fingerprint=fingerprint(docs), model=MODEL)
    temporary.replace(path)
    get_retriever.cache_clear()
    return {'chunks': len(docs), 'articles': len(export_corpus()), 'embedding_model': MODEL}


class RelayRetriever:
    def __init__(self, path=INDEX):
        self.docs = passages()
        with np.load(path, allow_pickle=False) as stored:
            if str(stored['fingerprint']) != fingerprint(self.docs) or str(stored['model']) != MODEL:
                raise RuntimeError('Relay documents changed. Rebuild the search index.')
            self.vectors = stored['vectors'].copy()
        if self.vectors.ndim != 2 or len(self.vectors) != len(self.docs):
            raise RuntimeError('Invalid Relay search index. Rebuild it.')
        self.lexical = LexicalIndex(self.docs)

    def search(self, question):
        with phase('corpus_validation'):
            if fingerprint(passages()) != fingerprint(self.docs):
                raise RuntimeError('Relay documents changed. Rebuild the search index and restart the API.')
        with phase('encoder_lookup'):
            model = encoder()
        with phase('query_encoding'):
            query = model.encode(question, normalize_embeddings=True)
        with phase('hybrid_search'):
            order = np.argsort(-(self.vectors @ query), kind='stable')[:12]
            dense = [self.docs[int(i)] for i in order]
            return fuse_rankings(dense, self.lexical.search(question, limit=12), limit=4)


@lru_cache(maxsize=1)
def get_retriever():
    return RelayRetriever()
