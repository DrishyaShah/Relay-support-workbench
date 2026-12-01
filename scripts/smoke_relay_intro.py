"""Live development checks for the introductory knowledge slice; no conversation or customer data."""
import json
from src.relay.answers import AnswerService
from src.relay.providers import OpenAICompatibleProvider, ProviderSettings
from src.relay.retrieval import get_retriever
from src.relay.dataset import ROOT
from src.model_requests import ModelRequestError


def main():
    settings = ProviderSettings.from_env()
    if not settings.api_key:
        raise SystemExit('Configure the selected provider key before running live checks.')
    service = AnswerService(OpenAICompatibleProvider(settings), get_retriever())
    rows = []
    path = ROOT / 'evaluations/results/relay-intro-live.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    def save(error=None):
        report = {'provider':settings.provider,'model':settings.model,'results':rows,'error':error,
                  'note':'Development smoke checks. Source presence and citation validation do not establish factual correctness or helpfulness.'}
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    for question, required in [('What does Relay do?', 'RL-00'), ('What is a signing secret used for?', 'RL-05')]:
        try:
            result = service.answer(question)
        except ModelRequestError as error:
            save({'question':question,'code':error.code,'http_status':error.http_status})
            print(json.dumps({'completed':len(rows),'blocked':error.code,'http_status':error.http_status}))
            return 1
        passed = result['outcome'] == 'answered' and result['citation_validation'] == 'passed' and any(
            source['article_id'] == required for source in result['sources'])
        rows.append({'question':question,'source_check_passed':passed,**result})
        save()
        print(json.dumps({'question':question,'source_check_passed':passed,'answer':result['answer'],
                          'review':result['review'],'source_articles':[source['article_id'] for source in result['sources']]},ensure_ascii=False))
    return 0 if all(row['source_check_passed'] for row in rows) else 1


if __name__ == '__main__':
    raise SystemExit(main())
