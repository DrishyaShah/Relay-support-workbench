"""Live development smoke cases for greetings and the reported confusion/elaboration sequence."""
import json
from src.relay.answers import AnswerService
from src.relay.providers import OpenAICompatibleProvider
from src.relay.retrieval import get_retriever
from src.relay.dataset import ROOT
from src.model_requests import ModelRequestError


def main():
    provider = OpenAICompatibleProvider()
    service = AnswerService(provider, get_retriever())
    greeting = service.answer('Hi!')
    assert greeting['outcome'] == 'conversational' and not provider.calls
    history, rows = [], [{'question':'Hi!', **greeting}]
    path = ROOT / 'evaluations/results/relay-explanation-smoke.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    def save(passed, error=None):
        path.write_text(json.dumps({'passed':passed,'results':rows,'error':error},ensure_ascii=False,indent=2)+'\n')
    save(False)
    for question, style in [('What exactly is a routine signing-secret?', 'direct'),
                            ('I dont understand', 'simplify'), ('Sorry? Can you elaborate?', 'elaborate')]:
        try:
            result = service.answer(question, history=history)
        except ModelRequestError as error:
            save(False, {'question':question,'code':error.code,'http_status':error.http_status})
            raise SystemExit(str(error)) from error
        rows.append({'question':question, **result})
        save(False)
        assert result['outcome'] == 'answered' and result['citation_validation'] == 'passed', rows
        assert result['response_style'] == style, rows
        if history:
            assert result['answer'] != history[-1]['content'], rows
        if style == 'simplify':
            assert not any(jargon in result['answer'].lower() for jargon in ['symmetric', 'hmac', 'base64']), rows
        history.extend([{'role':'user','content':question}, {'role':'assistant','content':result['answer']}])
    save(True)
    print(json.dumps({'passed':True,'results':[{k:r[k] for k in ('question','answer','outcome','review')} for r in rows]},ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
