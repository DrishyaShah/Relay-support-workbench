"""Run the same browser journey with a deterministic or live Relay backend."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from uuid import uuid4

from alembic import command
from alembic.config import Config
import httpx
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from src.relay.dataset import ROOT
from src.relay.providers import ProviderSettings
from src.relay.retrieval import INDEX
from src.relay.staff import provision_staff
from src.relay.storage import make_engine

FRONTEND = ROOT / 'frontend'
EMAIL = 'relay-browser@example.test'
LOCAL_TEST_DATABASE = 'postgresql+psycopg2://relay:relay_local_only@127.0.0.1:5433/relay'


@contextmanager
def temporary_database():
    url = make_url(os.environ.get('RELAY_TEST_DATABASE_URL', LOCAL_TEST_DATABASE))
    if url.get_backend_name() != 'postgresql' or url.host not in {'localhost', '127.0.0.1', '::1'}:
        raise ValueError('Use a loopback PostgreSQL instance for RELAY_TEST_DATABASE_URL.')
    name = 'relay_browser_' + uuid4().hex
    admin = make_engine(url).execution_options(isolation_level='AUTOCOMMIT')
    with admin.connect() as db:
        db.execute(text(f'CREATE DATABASE {name}'))
    engine = make_engine(url.set(database=name))
    try:
        config = Config(str(ROOT / 'alembic.ini'))
        with engine.begin() as connection:
            config.attributes['connection'] = connection
            command.upgrade(config, 'head')
        password = secrets.token_urlsafe(24)
        provision_staff(engine, EMAIL, password)
        yield engine.url.render_as_string(hide_password=False), password
    finally:
        engine.dispose()
        with admin.connect() as db:
            db.execute(text(f'DROP DATABASE {name}'))
        admin.dispose()


def available_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


@contextmanager
def server(args, cwd, env, log_path):
    with log_path.open('w') as log:
        process = subprocess.Popen(args, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            yield process
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()


def wait_ready(process, url, validate, timeout=60):
    started = time.perf_counter()
    while time.perf_counter() - started < timeout:
        if process.poll() is not None:
            raise RuntimeError(f'Test server exited before readiness: {url}')
        try:
            response = httpx.get(url, timeout=4)
            if response.is_success and validate(response):
                return response
        except httpx.HTTPError:
            pass
        time.sleep(.2)
    raise RuntimeError(f'Test server did not become ready: {url}')


def browser_trials(mode, count, output, *, warmup=False, answers_only=False):
    output.mkdir(parents=True, exist_ok=False)
    report = {'mode': mode, 'startup_warmup': warmup, 'answers_only': answers_only, 'trials': []}
    workspace = FRONTEND / '.relay-browser' / uuid4().hex
    front_port, api_port = available_port(), available_port()
    while api_port == front_port:
        api_port = available_port()
    base, api = f'http://127.0.0.1:{front_port}', f'http://127.0.0.1:{api_port}'
    entrypoint = ['scripts.relay_browser_app:create_app', '--factory'] if mode == 'deterministic' else ['src.relay.api:app']
    try:
        # Next generates TypeScript files during dev startup. Keep them in the test copy.
        workspace.mkdir(parents=True)
        for file in ('next.config.ts', 'tsconfig.json', 'package.json', 'package-lock.json'):
            shutil.copy2(FRONTEND / file, workspace / file)
        shutil.copytree(FRONTEND / 'app', workspace / 'app')
        (workspace / 'node_modules').symlink_to(FRONTEND / 'node_modules', target_is_directory=True)
        with temporary_database() as (url, password):
            env = dict(os.environ, RELAY_DATABASE_URL=url, RELAY_COOKIE_SECURE='false',
                       RELAY_BROWSER_ORIGINS=base, RELAY_ANSWER_TIMING_LOG='1',
                       RELAY_WARM_RETRIEVAL='true' if warmup else 'false')
            if mode == 'deterministic':
                env.update(RELAY_AI_PROVIDER='groq', GROQ_API_KEY='deterministic-browser-test',
                           RELAY_AI_MODEL='deterministic-browser-test', RELAY_AI_TIMEOUT_SECONDS='10')
            # The frontend and browser need no configured model or database secrets.
            web_env = {key: value for key, value in os.environ.items()
                       if key not in {'GROQ_API_KEY', 'OPENAI_API_KEY', 'RELAY_DATABASE_URL', 'RELAY_TEST_DATABASE_URL'}}
            with server(['node', 'node_modules/next/dist/bin/next', 'dev', '--hostname', '127.0.0.1',
                         '--port', str(front_port)], workspace,
                        dict(web_env, RELAY_BACKEND_ORIGIN=api, NEXT_TELEMETRY_DISABLED='1'),
                        output / 'frontend.log') as web:
                wait_ready(web, base, lambda response: 'Ask Relay' in response.text)
                for index in range(1, count + 1):
                    log = output / f'api-{index}.log'
                    trial_file = output / f'trial-{index}.json'
                    trial = {'trial': index, 'api_log': log.name}
                    report['trials'].append(trial)
                    started = time.perf_counter()
                    with server([sys.executable, '-m', 'uvicorn', *entrypoint, '--host', '127.0.0.1', '--port',
                                 str(api_port)], ROOT, env, log) as backend:
                        try:
                            def api_ready(response):
                                health = response.json()
                                trial['retrieval_warmup'] = health['retrieval_warmup']
                                expected = 'ready' if warmup else 'disabled'
                                if trial['retrieval_warmup']['status'] != expected:
                                    raise RuntimeError(f"Unexpected retrieval warmup status: {trial['retrieval_warmup']['status']}")
                                return all(health[key] for key in ('database_ready', 'ai_configured', 'index_ready'))

                            wait_ready(backend, api + '/api/health', api_ready)
                            trial['api_ready_seconds'] = round(time.perf_counter() - started, 3)
                            result = subprocess.run(['node', 'tests/browser/cold-start.mjs'], cwd=FRONTEND, check=False,
                                timeout=365, env=dict(web_env, RELAY_TEST_BASE_URL=base, RELAY_TEST_MODE=mode,
                                    RELAY_TEST_STAFF_EMAIL=EMAIL, RELAY_TEST_STAFF_PASSWORD=password,
                                    RELAY_TEST_STARTUP_WARMUP='1' if warmup else '0',
                                    RELAY_TEST_ANSWERS_ONLY='1' if answers_only else '0',
                                    RELAY_TEST_TRIAL_FILE=str(trial_file)))
                            trial['passed'] = result.returncode == 0
                            if trial_file.exists():
                                trial.update(json.loads(trial_file.read_text()))
                        except (RuntimeError, subprocess.TimeoutExpired) as exc:
                            trial.update(passed=False, error=str(exc))
                    print(f"Trial {index}: {'passed' if trial.get('passed') else 'failed'}", flush=True)
    except (RuntimeError, OSError, SQLAlchemyError, ValueError) as exc:
        report['error'] = str(exc) if not isinstance(exc, SQLAlchemyError) else type(exc).__name__
        raise
    finally:
        shutil.rmtree(workspace, ignore_errors=True)
        (output / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    return 0 if all(trial.get('passed') for trial in report['trials']) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Explicitly allow live provider calls.')
    parser.add_argument('--trials', type=int)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--warmup', action='store_true', help='Warm local retrieval before each live trial.')
    parser.add_argument('--answers-only', action='store_true', help='Measure only the two first-turn answers.')
    args = parser.parse_args()
    count = args.trials if args.trials is not None else (3 if args.live else 1)
    if not 1 <= count <= 5:
        parser.error('Use between one and five trials.')
    if args.warmup and not args.live:
        parser.error('--warmup requires --live.')
    if args.live and (not INDEX.is_file() or not ProviderSettings.from_env().api_key):
        parser.error('Live mode requires a built Relay search index and a configured model provider.')
    if not (FRONTEND / 'node_modules/playwright').is_dir():
        parser.error('Install frontend dependencies with npm ci.')
    mode = 'live' if args.live else 'deterministic'
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    output = (args.output or ROOT / f'evaluations/results/browser-{mode}-{stamp}-{uuid4().hex[:6]}').resolve()
    print(f'Browser artifacts: {output}', flush=True)
    return browser_trials(mode, count, output, warmup=args.warmup, answers_only=args.answers_only)


if __name__ == '__main__':
    raise SystemExit(main())
