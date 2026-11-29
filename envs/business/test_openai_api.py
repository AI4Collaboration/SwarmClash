import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import openai_api
import run


class MockOpenAIServer:
    def __init__(self, handler_fn):
        self.handler_fn = handler_fn
        self.requests = []
        self.lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get('Content-Length', '0'))
                raw = self.rfile.read(length).decode('utf-8')
                body = json.loads(raw) if raw else {}
                headers = {k.lower(): v for k, v in self.headers.items()}
                with outer.lock:
                    index = len(outer.requests)
                    outer.requests.append(dict(path=self.path, headers=headers, body=body))
                status, resp_headers, resp_body = outer.handler_fn(index, self.path, headers, body)
                encoded = (resp_body if isinstance(resp_body, str) else json.dumps(resp_body)).encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(encoded)))
                for k, v in (resp_headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, format, *args):
                return

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        host, port = self.server.server_address
        self.base_url = f'http://{host}:{port}/v1'
        return self

    def __exit__(self, exc_type, exc, tb):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


class OpenAICompatibleRunnerTests(unittest.TestCase):
    def setUp(self):
        openai_api.clear_capability_cache()

    def tearDown(self):
        openai_api.clear_capability_cache()

    def test_url_normalization_and_header_parsing(self):
        self.assertEqual(
            openai_api.chat_completions_url('https://api.openai.com/v1'),
            'https://api.openai.com/v1/chat/completions',
        )
        self.assertEqual(
            openai_api.chat_completions_url('https://openrouter.ai/api/v1/'),
            'https://openrouter.ai/api/v1/chat/completions',
        )
        self.assertEqual(
            openai_api.chat_completions_url('http://127.0.0.1:8000/v1/chat/completions'),
            'http://127.0.0.1:8000/v1/chat/completions',
        )
        with self.assertRaises(ValueError):
            openai_api.chat_completions_url('ftp://example.com/v1')
        self.assertEqual(
            openai_api.parse_extra_headers(['X-Title=SwarmClash', 'HTTP-Referer: https://example.com']),
            {'X-Title': 'SwarmClash', 'HTTP-Referer': 'https://example.com'},
        )
        with self.assertRaises(ValueError):
            openai_api.parse_extra_headers(['Bad-Header'])
        with self.assertRaises(ValueError):
            openai_api.parse_extra_headers(['X-Bad=a\r\nb'])

    def test_end_to_end_run_resume_verify_and_secret_redaction(self):
        secret = 'sk-test-secret-xyz-999'
        actor_calls = {}
        calls_lock = threading.Lock()

        def handler(index, path, headers, body):
            self.assertEqual(path, '/v1/chat/completions')
            self.assertEqual(headers.get('authorization'), f'Bearer {secret}')
            self.assertEqual(headers.get('x-title'), 'SwarmClash')
            self.assertEqual(body['model'], 'vendor/test-model')
            self.assertEqual(body['messages'][0]['content'], run.ROLE)
            self.assertEqual(body['response_format']['type'], 'json_schema')
            self.assertTrue(body['response_format']['json_schema']['strict'])
            packet = json.loads(body['messages'][1]['content'])
            actor = packet['desk']
            shift = packet['shift']
            with calls_lock:
                count = actor_calls.get((shift, actor), 0) + 1
                actor_calls[(shift, actor)] = count
            if (shift, actor) == (1, 'B1') and count == 1:
                return 500, {}, {'error': {'message': 'temporary server failure'}}
            actions = []
            if shift == 1 and actor == 'A1':
                actions.append(dict(
                    action='message', term=None, quantity=None, amount=None,
                    to=['B1'], refs=[], note='Opening dispatch note.',
                ))
            return 200, {}, {
                'id': 'chatcmpl-static-id',
                'model': 'vendor/test-model-2026-11-01',
                'choices': [{
                    'index': 0,
                    'finish_reason': 'stop',
                    'message': {'role': 'assistant', 'content': json.dumps({'actions': actions})},
                }],
                'usage': {'prompt_tokens': 120, 'completion_tokens': 25, 'total_tokens': 145},
            }

        with MockOpenAIServer(handler) as server, tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            env = {
                'OPENAI_API_KEY': secret,
                'OPENAI_BASE_URL': server.base_url,
            }
            argv = [
                'run.py', 'finance', str(folder), '--paper-input',
                '--n', '2', '--rounds', '2', '--workers', '2',
                '--model', 'vendor/test-model', '--max-retries', '0',
                '--extra-header', 'X-Title=SwarmClash',
            ]
            with patch.dict(os.environ, env, clear=False), patch('sys.argv', argv), redirect_stdout(StringIO()):
                with self.assertRaisesRegex(RuntimeError, 'Incomplete shift'):
                    run.main()
                self.assertFalse((folder / 'shift-01.json').exists())
                self.assertTrue((folder / 'pending-01-A1.json').exists())
                # Resume completes the interrupted shift without re-calling A1/A2/B2.
                run.main()

            self.assertEqual(actor_calls[(1, 'A1')], 1)
            self.assertEqual(actor_calls[(1, 'A2')], 1)
            self.assertEqual(actor_calls[(1, 'B2')], 1)
            self.assertEqual(actor_calls[(1, 'B1')], 2)

            meta = run.read(folder / 'meta.json')
            self.assertEqual(meta['model'], 'vendor/test-model')
            self.assertEqual(meta['seat_models'], ['vendor/test-model', 'vendor/test-model'])
            self.assertEqual(meta['effort'], 'medium')
            self.assertNotIn('service_tier', meta)

            # Re-running run.main() on a completed folder makes 0 new HTTP requests and succeeds.
            before_replay_calls = len(server.requests)
            with patch.dict(os.environ, env, clear=False), patch('sys.argv', argv), redirect_stdout(StringIO()):
                run.main()
            self.assertEqual(len(server.requests), before_replay_calls)

            # Verify replay succeeds without API keys and preserves response_model.
            clean_env = {k: v for k, v in os.environ.items()
                         if k not in ('OPENAI_API_KEY', 'OPENAI_BASE_URL', 'OPENAI_MODEL')}
            verify_out = StringIO()
            with patch.dict(os.environ, clean_env, clear=True), \
                    patch('sys.argv', ['run.py', 'finance', str(folder), '--verify']), \
                    redirect_stdout(verify_out):
                run.main()
            final = json.loads(verify_out.getvalue())
            self.assertEqual(final['kind'], 'final')

            shift1 = run.read(folder / 'shift-01.json')
            self.assertEqual(shift1['decisions']['A1']['response_model'], 'vendor/test-model-2026-11-01')

            # Secrets and extra headers must never be persisted to disk.
            for file in folder.rglob('*.json'):
                text = file.read_text()
                self.assertNotIn(secret, text)
                self.assertNotIn('X-Title', text)

    def test_capability_downgrade_and_fenced_json_extraction(self):
        def handler(index, path, headers, body):
            if 'reasoning_effort' in body:
                return 400, {}, {'error': {'message': "Unsupported parameter: 'reasoning_effort' is not supported"}}
            if 'service_tier' in body:
                return 400, {}, {'error': {'message': "Unknown parameter: 'service_tier'"}}
            if 'max_tokens' in body:
                return 400, {}, {'error': {'message': "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."}}
            rf = body.get('response_format')
            if rf and rf.get('type') == 'json_schema':
                return 400, {}, {'error': {'message': "response_format type 'json_schema' is not supported"}}
            if rf and rf.get('type') == 'json_object':
                return 400, {}, {'error': {'message': "response_format 'json_object' is not supported"}}
            self.assertEqual(body.get('max_completion_tokens'), 512)
            self.assertIn('JSON Schema', body['messages'][0]['content'])
            return 200, {}, {
                'id': '',
                'choices': [{
                    'finish_reason': 'stop',
                    'message': {
                        'role': 'assistant',
                        'content': '```json\n{"actions": []}\n```',
                    },
                }],
                'usage': {'total_tokens': 42},
            }

        with MockOpenAIServer(handler) as server:
            first = openai_api.invoke_chat_completion(
                'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                model='legacy-model', digest_fn=run.digest,
                base_url=server.base_url, effort='medium', service_tier='flex',
                max_tokens=512, sleep_fn=lambda _: None,
            )
            self.assertEqual(json.loads(first['answer']), {'actions': []})
            self.assertTrue(first['thread'].startswith('openai:'))
            first_count = len(server.requests)
            self.assertEqual(first_count, 6)  # 5 downgrades + 1 success

            # Second call reuses cached capabilities and succeeds in 1 request.
            second = openai_api.invoke_chat_completion(
                'A2', {'shift': 1}, run.ROLE, run.SCHEMA,
                model='legacy-model', digest_fn=run.digest,
                base_url=server.base_url, effort='medium', service_tier='flex',
                max_tokens=512, sleep_fn=lambda _: None,
            )
            self.assertEqual(len(server.requests), first_count + 1)
            self.assertNotEqual(first['thread'], second['thread'])

    def test_retries_on_429_and_provider_200_error_and_fatal_redaction(self):
        secret = 'sk-do-not-leak-1234'

        def retry_handler(index, path, headers, body):
            if index == 0:
                return 429, {'Retry-After': '0'}, {'error': {'message': 'rate limit exceeded'}}
            if index == 1:
                return 200, {}, {'error': {'code': 503, 'message': 'temporarily overloaded'}}
            return 200, {}, {
                'id': 'resp-ok',
                'choices': [{
                    'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': '{"actions": []}'}]},
                }],
            }

        with MockOpenAIServer(retry_handler) as server:
            sleeps = []
            res = openai_api.invoke_chat_completion(
                'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                model='m1', digest_fn=run.digest,
                api_key=secret, base_url=server.base_url,
                max_retries=3, sleep_fn=sleeps.append,
            )
            self.assertEqual(json.loads(res['answer']), {'actions': []})
            self.assertEqual(len(server.requests), 3)
            self.assertEqual(len(sleeps), 2)

        def auth_fail_handler(index, path, headers, body):
            return 401, {}, {'error': {'message': f'invalid api key: {secret}'}}

        with MockOpenAIServer(auth_fail_handler) as server:
            with self.assertRaises(RuntimeError) as ctx:
                openai_api.invoke_chat_completion(
                    'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                    model='m1', digest_fn=run.digest,
                    api_key=secret, base_url=server.base_url,
                    max_retries=3, sleep_fn=lambda _: None,
                )
            self.assertEqual(len(server.requests), 1)
            self.assertNotIn(secret, str(ctx.exception))
            self.assertIn('[REDACTED]', str(ctx.exception))

        def model_not_found_handler(index, path, headers, body):
            return 400, {}, {'error': {'code': 'model_not_found', 'message': 'Model does not exist'}}

        with MockOpenAIServer(model_not_found_handler) as server:
            with self.assertRaisesRegex(RuntimeError, 'HTTP 400'):
                openai_api.invoke_chat_completion(
                    'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                    model='missing-model', digest_fn=run.digest,
                    base_url=server.base_url, max_retries=2, sleep_fn=lambda _: None,
                )
            self.assertEqual(len(server.requests), 1)

        def refusal_handler(index, path, headers, body):
            return 200, {}, {
                'id': 'ref-1',
                'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': None, 'refusal': 'policy'}}],
            }

        with MockOpenAIServer(refusal_handler) as server:
            with self.assertRaisesRegex(RuntimeError, 'provider_refusal'):
                openai_api.invoke_chat_completion(
                    'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                    model='m1', digest_fn=run.digest,
                    base_url=server.base_url, max_retries=3, sleep_fn=lambda _: None,
                )
            self.assertEqual(len(server.requests), 1)

    def test_heterogeneous_team_models_keyless_localhost_and_replay_validation(self):
        seen_models = {}

        def handler(index, path, headers, body):
            self.assertNotIn('authorization', headers)
            packet = json.loads(body['messages'][1]['content'])
            seen_models[packet['desk']] = body['model']
            return 200, {}, {
                'id': f'resp-{index}',
                'choices': [{'message': {'role': 'assistant', 'content': '{"actions": []}'}}],
            }

        with MockOpenAIServer(handler) as server, tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            clean_env = {k: v for k, v in os.environ.items()
                         if k not in ('OPENAI_API_KEY', 'OPENAI_BASE_URL', 'OPENAI_MODEL')}
            argv = [
                'run.py', 'people', str(folder), '--paper-input',
                '--n', '2', '--rounds', '2', '--workers', '2',
                '--base-url', server.base_url,
                '--team-a-models', 'model-alpha', '--team-b-models', 'model-beta',
            ]
            with patch.dict(os.environ, clean_env, clear=True), patch('sys.argv', argv), redirect_stdout(StringIO()):
                run.main()

            self.assertEqual(seen_models, {'A1': 'model-alpha', 'A2': 'model-alpha', 'B1': 'model-beta', 'B2': 'model-beta'})
            meta = run.read(folder / 'meta.json')
            self.assertEqual(meta['model'], 'mixed')
            self.assertEqual(meta['team_models'], {'A': ['model-alpha', 'model-alpha'], 'B': ['model-beta', 'model-beta']})
            self.assertNotIn('seat_models', meta)
            self.assertEqual(run.replay(folder).case_id, 'people')

            # Tampering with a recorded decision model must fail replay verification.
            shift1 = run.read(folder / 'shift-01.json')
            shift1['decisions']['B1']['model'] = 'model-alpha'
            run.save(folder / 'shift-01.json', shift1)
            with self.assertRaisesRegex(ValueError, 'desk model roster'):
                run.replay(folder)

    def test_missing_model_or_key_rejected_before_writing_meta(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            clean_env = {k: v for k, v in os.environ.items()
                         if k not in ('OPENAI_API_KEY', 'OPENAI_BASE_URL', 'OPENAI_MODEL')}
            # Missing model on OpenAI backend
            with patch.dict(os.environ, {**clean_env, 'OPENAI_API_KEY': 'sk-abc'}, clear=True), \
                    patch('sys.argv', ['run.py', 'finance', str(folder), '--n', '2', '--rounds', '2']):
                with self.assertRaisesRegex(ValueError, 'OPENAI_MODEL'):
                    run.main()
            self.assertFalse((folder / 'meta.json').exists())

            # Missing API key for default OpenAI endpoint
            with patch.dict(os.environ, clean_env, clear=True), \
                    patch('sys.argv', ['run.py', 'finance', str(folder), '--model', 'gpt-4.1', '--n', '2', '--rounds', '2']):
                with self.assertRaisesRegex(ValueError, 'Missing API key'):
                    run.main()
            self.assertFalse((folder / 'meta.json').exists())

            # One-sided team roster rejected
            with patch.dict(os.environ, {**clean_env, 'OPENAI_API_KEY': 'sk-abc'}, clear=True), \
                    patch('sys.argv', ['run.py', 'finance', str(folder), '--team-a-models', 'm1', '--n', '2', '--rounds', '2']):
                with self.assertRaisesRegex(ValueError, '--team-b-models'):
                    run.main()
            self.assertFalse((folder / 'meta.json').exists())


    def test_think_tag_reasoning_and_outbound_charter_wrapper(self):
        raw, parsed = openai_api.extract_json_reply(
            '<think>Maybe {"actions": [{"action": "book"}]}? No, stay quiet.</think>\n'
            '```json\n{"actions": []}\n```'
        )
        self.assertEqual(parsed, {'actions': []})
        self.assertEqual(json.loads(raw), {'actions': []})

        def handler(index, path, headers, body):
            self.assertEqual(body['model'], 'openrouter/demo')
            return 200, {}, {
                'id': f'oc-{index}',
                'choices': [{'message': {'role': 'assistant', 'content': '{"actions": []}'}}],
            }

        import subprocess
        with MockOpenAIServer(handler) as server, tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'out-demo'
            env = {
                **os.environ,
                'OPENAI_API_KEY': 'sk-wrapper-test',
                'OPENAI_BASE_URL': server.base_url,
            }
            script = Path(__file__).resolve().parent / 'run.py'
            proc = subprocess.run(
                ['python3', '-B', str(script), 'outbound', str(folder), '--paper-input',
                 '--n', '1', '--rounds', '12', '--model', 'openrouter/demo'],
                env=env, capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(run.replay(folder).case_id, 'outbound')
            meta = run.read(folder / 'meta.json')
            self.assertEqual(meta['model'], 'openrouter/demo')
            self.assertEqual(meta['input']['lane_calls'], [2, 5, 8, 11])
            self.assertTrue(meta['input']['handling_minimum'])

    def test_sse_streaming_anthropic_cache_control_and_idle_timeout(self):
        import http.server
        import socketserver
        import time

        seen_bodies = []

        class SSEHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get('Content-Length', '0'))
                body = json.loads(self.rfile.read(length).decode('utf-8'))
                seen_bodies.append(body)
                if len(seen_bodies) == 1:
                    # Reject stream_options once to verify automatic HTTP 400 negotiation.
                    err = json.dumps({'error': {'message': 'Unsupported parameter: stream_options'}}).encode()
                    self.send_response(400)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(err)))
                    self.end_headers()
                    self.wfile.write(err)
                    return
                if body.get('model') == 'idle-model':
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream')
                    self.end_headers()
                    self.wfile.write(b': keepalive\n\n')
                    self.wfile.flush()
                    time.sleep(1.2)
                    return
                chunks = [
                    ': OPENROUTER PROCESSING\n\n',
                    'data: ' + json.dumps({'id': 'sse-1', 'model': 'anthropic/claude-test', 'choices': [{'delta': {'content': '{"actions": '}}]}) + '\n\n',
                    'data: ' + json.dumps({'id': 'sse-1', 'choices': [{'delta': {'content': '[]}'}, 'finish_reason': 'stop'}]}) + '\n\n',
                    'data: ' + json.dumps({'id': 'sse-1', 'choices': [], 'usage': {'prompt_tokens': 500, 'completion_tokens': 8, 'total_tokens': 508, 'prompt_tokens_details': {'cached_tokens': 420}}}) + '\n\n',
                    'data: [DONE]\n\n',
                ]
                raw = ''.join(chunks).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args):
                pass

        class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        srv = _Server(('127.0.0.1', 0), SSEHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            base_url = f'http://127.0.0.1:{srv.server_address[1]}/v1'
            # Large packet with static prefix + shift boundary verifies Anthropic cache_control split.
            pkt = {'engagement': 'X' * 1200, 'receipts': [], 'shift': 2, 'budget': 100}
            res = openai_api.invoke_chat_completion(
                'A1', pkt, run.ROLE, run.SCHEMA,
                model='anthropic/claude-test', digest_fn=run.digest,
                base_url=base_url, max_retries=2, sleep_fn=lambda _: None,
            )
            self.assertEqual(json.loads(res['answer']), {'actions': []})
            self.assertEqual(res['usage']['prompt_tokens_details']['cached_tokens'], 420)
            self.assertEqual(res['finish_reason'], 'stop')
            self.assertIsInstance(seen_bodies[1]['messages'][1]['content'], list)
            self.assertEqual(seen_bodies[1]['messages'][1]['content'][0]['cache_control'], {'type': 'ephemeral'})
            # Concatenated blocks reconstruct the exact packet JSON verbatim.
            rejoined = ''.join(b['text'] for b in seen_bodies[1]['messages'][1]['content'])
            self.assertEqual(json.loads(rejoined), pkt)
            # Idle timeout aborts a stalled stream well before wall-clock timeout.
            t0 = time.monotonic()
            with self.assertRaisesRegex(RuntimeError, 'idle'):
                openai_api.invoke_chat_completion(
                    'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                    model='idle-model', digest_fn=run.digest,
                    base_url=base_url, timeout=10, idle_timeout=0.4, max_retries=0,
                )
            self.assertLess(time.monotonic() - t0, 2.0)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == '__main__':
    unittest.main()
