from unittest.mock import Mock
import pytest
from httpx import ReadTimeout
from src.model_requests import invoke_with_retry, ModelRequestError

class ProviderError(RuntimeError):
    def __init__(self, code):
        super().__init__('Provider request failed')
        self.code = code

@pytest.mark.parametrize('first_error', [ProviderError(504), ProviderError(503),
                                        TimeoutError(), ReadTimeout('read timed out')])
def test_transient_failure_retries_once_and_can_recover(first_error):
    call = Mock(side_effect=[first_error, 'recovered'])
    sleep = Mock()
    assert invoke_with_retry(call, sleep=sleep) == 'recovered'
    assert call.call_count == 2
    sleep.assert_called_once()
    assert 0.5 <= sleep.call_args.args[0] <= 1.0

@pytest.mark.parametrize('code', [408, 500, 502, 503, 504])
def test_persistent_transient_failure_stops_after_two_attempts(code):
    call = Mock(side_effect=ProviderError(code))
    sleep = Mock()
    with pytest.raises(ModelRequestError) as result:
        invoke_with_retry(call, sleep=sleep)
    assert result.value.attempts == 2
    assert result.value.code == ('timeout' if code in {408, 504} else 'unavailable')
    assert call.call_count == 2 and sleep.call_count == 1

@pytest.mark.parametrize('code,kind', [(429, 'rate_limited'), (401, 'authentication'),
                                     (403, 'authentication'), (400, 'invalid_request'),
                                     (404, 'invalid_request')])
def test_quota_authentication_and_invalid_requests_are_never_retried(code, kind):
    call = Mock(side_effect=ProviderError(code))
    sleep = Mock()
    with pytest.raises(ModelRequestError) as result:
        invoke_with_retry(call, sleep=sleep)
    assert result.value.code == kind and result.value.attempts == 1
    call.assert_called_once()
    sleep.assert_not_called()

def test_retry_stops_if_second_attempt_returns_quota_error():
    call = Mock(side_effect=[ProviderError(504), ProviderError(429), 'must never be called'])
    with pytest.raises(ModelRequestError) as result:
        invoke_with_retry(call, sleep=Mock())
    assert result.value.code == 'rate_limited' and call.call_count == 2

def test_wrapped_provider_timeout_is_recognized_without_parsing_error_text():
    wrapped = RuntimeError('SDK wrapper')
    wrapped.__cause__ = ProviderError(504)
    call = Mock(side_effect=[wrapped, 'recovered'])
    assert invoke_with_retry(call, sleep=Mock()) == 'recovered'

def test_validation_and_programming_errors_are_not_retried():
    call = Mock(side_effect=ValueError('Invalid structured output'))
    with pytest.raises(ModelRequestError) as result:
        invoke_with_retry(call, sleep=Mock())
    assert result.value.code == 'provider_error'
    call.assert_called_once()

def test_success_needs_one_attempt_and_no_delay():
    call, sleep = Mock(return_value='ok'), Mock()
    assert invoke_with_retry(call, sleep=sleep) == 'ok'
    call.assert_called_once()
    sleep.assert_not_called()

def test_wrapped_quota_error_takes_precedence_over_generic_server_failure():
    wrapped = ProviderError(500)
    wrapped.__cause__ = ProviderError(429)
    call, sleep = Mock(side_effect=wrapped), Mock()
    with pytest.raises(ModelRequestError) as result:
        invoke_with_retry(call, sleep=sleep)
    assert result.value.code == 'rate_limited'
    call.assert_called_once()
    sleep.assert_not_called()


def test_errors_keep_status_and_timing_for_diagnostics(caplog):
    call = Mock(side_effect=ProviderError(504))
    with pytest.raises(ModelRequestError) as result:
        invoke_with_retry(call, sleep=Mock())
    error = result.value
    assert error.http_status == 504 and error.elapsed_seconds >= 0
    assert error.attempts == 2
    assert 'HTTP 504' in str(error)
    assert 'HTTP 504' in caplog.text
