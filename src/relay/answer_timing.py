"""Request-local retrieval timings for conversation runs."""

import logging
import os
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter

logger = logging.getLogger("uvicorn.error")
_current: ContextVar[tuple[str, dict, bool] | None] = ContextVar('relay_answer_timing', default=None)


@contextmanager
def measure_answer(run_id, timings):
    trace = os.getenv('RELAY_ANSWER_TIMING_LOG') == '1'
    token = _current.set((run_id, timings, trace))
    try:
        yield
    finally:
        _current.reset(token)


@contextmanager
def phase(name):
    current = _current.get()
    if current is None:
        yield
        return
    run_id, timings, trace = current
    started = perf_counter()
    if trace:
        logger.info('Answer timing run=%s phase=%s event=start', run_id, name)
    try:
        yield
    finally:
        seconds = round(perf_counter() - started, 6)
        timings[name + '_seconds'] = seconds
        if trace:
            logger.info('Answer timing run=%s phase=%s event=end seconds=%.6f', run_id, name, seconds)
