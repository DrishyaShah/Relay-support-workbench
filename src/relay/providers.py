"""Provider-neutral structured generation. Keys and provider traffic stay server-side."""
import copy
import json
import os
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel
from src.relay.answer_timing import phase
from src.relay.dataset import ROOT
from src.relay.rate_limits import claim_provider_attempt, RateLimited
from src.model_requests import invoke_with_retry


class StructuredProvider(Protocol):
    def generate(self, schema: type[BaseModel], messages: list[dict]) -> BaseModel: ...


def strict_schema(schema):
    result = copy.deepcopy(schema)
    def visit(node):
        if isinstance(node, dict):
            node.pop('default', None)
            if node.get('type') == 'object':
                node['additionalProperties'] = False
                node['required'] = list(node.get('properties', {}))
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)
    visit(result)
    return result


@dataclass(frozen=True)
class ProviderSettings:
    provider: str
    model: str
    base_url: str
    api_key: str = field(repr=False)
    timeout: float

    @classmethod
    def from_env(cls):
        load_dotenv(ROOT / '.env')
        provider = os.getenv('RELAY_AI_PROVIDER', 'groq')
        if provider not in {'groq', 'openai'}:
            raise ValueError('RELAY_AI_PROVIDER must be groq or openai')
        defaults = {'groq': ('openai/gpt-oss-20b', 'https://api.groq.com/openai/v1', 'GROQ_API_KEY'),
                    'openai': ('gpt-4.1-mini', 'https://api.openai.com/v1', 'OPENAI_API_KEY')}
        model, url, key = defaults[provider]
        timeout = float(os.getenv('RELAY_AI_TIMEOUT_SECONDS', '30'))
        if not 0 < timeout <= 120:
            raise ValueError('RELAY_AI_TIMEOUT_SECONDS must be between 0 and 120')
        return cls(provider, os.getenv('RELAY_AI_MODEL', model), url, os.getenv(key, ''), timeout)


class OpenAICompatibleProvider:
    """Groq and OpenAI implement this protocol; configured models must support strict JSON Schema."""
    def __init__(self, settings=None, *, transport=None, max_completion_tokens=4096):
        self.settings = settings or ProviderSettings.from_env()
        self.transport = transport
        self.max_completion_tokens = max_completion_tokens
        self.calls = []

    def generate(self, schema, messages):
        if not self.settings.api_key:
            raise RuntimeError('Configure the selected provider API key in the backend .env')
        body = {'model': self.settings.model, 'messages': messages, 'max_completion_tokens': self.max_completion_tokens,
                'response_format': {'type': 'json_schema', 'json_schema': {
                    'name': schema.__name__, 'strict': True,
                    'schema': strict_schema(schema.model_json_schema())}}}
        attempts, usage = 0, {}
        started = time.monotonic()
        def request():
            nonlocal attempts, usage
            try:
                claim_provider_attempt()
            except RateLimited as error:
                error.attempts = attempts
                raise
            attempts += 1
            with httpx.Client(timeout=self.settings.timeout, transport=self.transport) as client:
                response = client.post(self.settings.base_url + '/chat/completions', json=body,
                                       headers={'Authorization': 'Bearer ' + self.settings.api_key})
                # Retain numeric status for the shared bounded retry policy; do not log payloads or credentials.
                if response.is_error:
                    error = RuntimeError('Provider rejected request')
                    error.status_code = response.status_code
                    raise error
                data = response.json()
                usage = {key: value for key, value in data.get('usage', {}).items()
                         if key in {'prompt_tokens', 'completion_tokens', 'total_tokens'} and isinstance(value, int)}
                choice = data['choices'][0]
                if choice.get('finish_reason') != 'stop' or choice['message'].get('refusal'):
                    raise ValueError('Provider did not finish a structured answer')
                return schema.model_validate(json.loads(choice['message']['content']))
        try:
            with phase('provider_' + schema.__name__):
                return invoke_with_retry(request)
        finally:
            self.calls.append({'schema': schema.__name__, 'attempts': attempts,
                               'elapsed_seconds': round(time.monotonic() - started, 3), **usage})
