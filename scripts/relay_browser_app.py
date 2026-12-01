"""Deterministic FastAPI entry point for the isolated Playwright harness only."""

from src.relay import api
from src.relay.answers import AnswerService
from src.relay.dataset import ROOT
from src.relay.retrieval import passages


class FixtureRetriever:
    def search(self, question):
        anchor = 'Emergency revocation is different' if 'emergency' in question.lower() else '24-hour overlap'
        return [next(doc for doc in passages() if doc.metadata['article_id'] == 'RL-06'
                     and anchor in doc.page_content)]


class FixtureProvider:
    def __init__(self):
        self.calls = []

    def generate(self, schema, messages):
        self.calls.append({'schema': schema.__name__, 'attempts': 1, 'elapsed_seconds': 0})
        if schema.__name__ == 'FollowUpQuery':
            return {'search_query': 'What happens during emergency signing-secret revocation?',
                    'response_style': 'direct'}
        text = ('Emergency revocation invalidates the revoked signing secret immediately, with no overlap.'
                if 'emergency' in messages[-1]['content'].lower()
                else 'Routine signing-secret rotation has a 24-hour overlap.')
        return {'disposition': 'answered', 'message': '', 'claims': [{'text': text, 'chunk_ids': ['S1']}]}


def create_app():
    # The deterministic test uses checked-in passages and needs no downloaded embedding index.
    api.INDEX = ROOT / 'relay/product.json'
    api.answer_service = lambda: AnswerService(FixtureProvider(), FixtureRetriever())
    return api.app
