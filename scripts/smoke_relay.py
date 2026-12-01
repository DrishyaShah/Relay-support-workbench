"""Two live provider acceptance questions, separate from the private investigation benchmark."""
import json
import re
import time
from src.relay.answers import AnswerService
from src.relay.providers import OpenAICompatibleProvider, ProviderSettings
from src.relay.retrieval import get_retriever


def main():
    settings = ProviderSettings.from_env()
    if not settings.api_key:
        raise SystemExit('Configure GROQ_API_KEY (or the selected provider key) in .env first.')
    service = AnswerService(OpenAICompatibleProvider(settings), get_retriever())
    checks = [('How long does signing-secret overlap last?', 'answered'),
              ('Can I get a refund on my Relay subscription?', 'needs_support')]
    results = []
    for question, expected in checks:
        started = time.monotonic()
        answer = service.answer(question)
        passed = answer['outcome'] == expected
        if expected == 'answered':
            passed &= bool(re.search(r'24[\s\-\u2011]+hour', answer['answer'], re.I))
            passed &= answer['citation_validation'] == 'passed' and any(s['article_id'] == 'RL-06' for s in answer['sources'])
        else:
            passed &= not answer['sources']
        results.append({'question': question, 'passed': bool(passed), 'elapsed_seconds': round(time.monotonic()-started, 2), **answer})
    print(json.dumps({'provider': settings.provider, 'model': settings.model, 'results': results}, indent=2, ensure_ascii=False))
    return 0 if all(row['passed'] for row in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
