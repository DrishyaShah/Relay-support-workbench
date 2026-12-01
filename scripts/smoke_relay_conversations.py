"""Live Groq + PostgreSQL smoke check on an owned temporary loopback API process.

Creates synthetic conversations, restarts its own API, checks isolation, then deletes its test data.
"""
import json
from pathlib import Path
import re
import subprocess
import socket
import sys
import time
import uuid
import httpx
from src.relay.dataset import ROOT


def main():
    process = None
    port = '8001'
    base = f'http://127.0.0.1:{port}'
    def start():
        nonlocal process
        process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'src.relay.api:app', '--host', '127.0.0.1', '--port', port],
                                   cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError('Temporary smoke API could not start (port 8001 must be free).')
            try:
                if httpx.get(base + '/api/health', timeout=1).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(.1)
        raise RuntimeError('Temporary smoke API did not become ready')
    def stop():
        nonlocal process
        if process:
            process.terminate()
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=5)
            process = None
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1', int(port))) == 0:
            raise RuntimeError('Port 8001 is already in use; stop the other test process first.')
    ids, result = [], {}
    client = None
    try:
        start()
        with httpx.Client(base_url=base, timeout=740) as client:
            client.post('/api/session').raise_for_status()
            created = client.post('/api/conversations'); created.raise_for_status()
            id = created.json()['id']; ids.append(id)
            def ask(question, parent=None):
                response = client.post(f'/api/conversations/{id}/messages', json={
                    'question': question, 'client_request_id': str(uuid.uuid4()), 'parent_message_id': parent})
                response.raise_for_status()
                view = response.json()
                answer = view['messages'][-1]
                assert answer['status'] == 'complete', answer['content']
                assert answer['run']['result']['citation_validation'] == 'passed', answer['content']
                assert any(source['article_id'] == 'RL-06' for source in answer['run']['result']['sources'])
                return view, answer
            first, answer = ask('How long does routine signing-secret overlap last?')
            assert re.search(r'24[\s\-\u2011]+hour', answer['content'], re.I), answer['content']
            second, followup = ask('What about emergency revocation?', answer['id'])
            assert re.search(r'immediate|no overlap|without.*overlap', followup['content'], re.I), followup['content']
            assert re.search(r'key|secret', followup['content'], re.I), followup['content']
            assert len(followup['run']['metrics']['context_message_ids']) == 2
            stop(); start()
            reopened = client.get(f'/api/conversations/{id}'); reopened.raise_for_status()
            assert len(reopened.json()['messages']) == 4
            empty = client.post('/api/conversations').json(); ids.append(empty['id'])
            assert empty['messages'] == []
            with httpx.Client(base_url=base) as other:
                other.post('/api/session').raise_for_status()
                assert other.get(f'/api/conversations/{id}').status_code == 404
            result = {'passed': True, 'routine_answer': answer['content'], 'emergency_followup': followup['content'],
                      'context_messages': 2, 'messages_after_api_restart': 4,
                      'separate_chat_empty': True, 'foreign_session_denied': True,
                      'provider': followup['run']['provider'], 'model': followup['run']['model']}
            for created_id in ids:
                client.delete(f'/api/conversations/{created_id}').raise_for_status()
            ids.clear()
        output = ROOT / 'evaluations/results/relay-conversation-smoke.json'
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result, indent=2))
    finally:
        if ids and client is not None and process is not None and process.poll() is None:
            try:
                with httpx.Client(base_url=base, cookies=client.cookies, timeout=5) as cleanup:
                    for created_id in ids:
                        cleanup.delete(f'/api/conversations/{created_id}')
            except httpx.HTTPError:
                pass  # A hard API/database outage can leave synthetic rows for retention cleanup.
        stop()


if __name__ == '__main__':
    main()
