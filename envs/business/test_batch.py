import csv
import json
import os
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import batch
import openai_api
import run
from test_openai_api import MockOpenAIServer


class TrickleServer:
    """HTTP server that trickles whitespace keepalive bytes to test hard wall-clock deadlines."""

    def __init__(self, duration_s=2.0, interval_s=0.15):
        self.duration_s = duration_s
        self.interval_s = interval_s
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get('Content-Length', '0'))
                if length:
                    self.rfile.read(length)
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                deadline = time.monotonic() + outer.duration_s
                try:
                    while time.monotonic() < deadline:
                        self.wfile.write(b' ')
                        self.wfile.flush()
                        time.sleep(outer.interval_s)
                    self.wfile.write(b'{"id":"late","choices":[{"message":{"content":"{\\"actions\\":[]}"}}]}')
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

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


class BatchAndResilienceTests(unittest.TestCase):
    def setUp(self):
        openai_api.clear_capability_cache()

    def tearDown(self):
        openai_api.clear_capability_cache()

    def test_wall_clock_timeout_breaks_keepalive_trickle(self):
        with TrickleServer(duration_s=2.5, interval_s=0.1) as server:
            t0 = time.monotonic()
            with self.assertRaisesRegex(RuntimeError, 'request failed'):
                openai_api.invoke_chat_completion(
                    'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                    model='slow-model', digest_fn=run.digest,
                    base_url=server.base_url, timeout=0.4, max_retries=0,
                    sleep_fn=lambda _: None,
                )
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 1.5)

    def test_shift_level_auto_retry_and_api_key_file(self):
        secret = 'sk-from-key-file-555'
        calls = {}
        lock = threading.Lock()

        def handler(index, path, headers, body):
            self.assertEqual(headers.get('authorization'), f'Bearer {secret}')
            packet = json.loads(body['messages'][1]['content'])
            key = (packet['shift'], packet['desk'])
            with lock:
                n = calls.get(key, 0) + 1
                calls[key] = n
            if key == (1, 'B1') and n == 1:
                return 503, {}, {'error': {'message': 'transient overload'}}
            return 200, {}, {
                'id': f'id-{index}',
                'choices': [{'message': {'role': 'assistant', 'content': '{"actions": []}'}}],
                'usage': {'prompt_tokens': 20, 'completion_tokens': 5, 'total_tokens': 25},
            }

        with MockOpenAIServer(handler) as server, tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            key_file = root / 'openrouter.key'
            key_file.write_text(secret + '\n', encoding='utf-8')
            folder = root / 'run-1'
            clean_env = {k: v for k, v in os.environ.items()
                         if k not in ('OPENAI_API_KEY', 'OPENAI_API_KEY_FILE', 'OPENAI_BASE_URL', 'OPENAI_MODEL')}
            # max-retries=0 disables HTTP retries, but shift-retries=1 auto-resumes only B1.
            argv = [
                'run.py', 'finance', str(folder), '--paper-input',
                '--n', '2', '--rounds', '2', '--workers', '4',
                '--api-key-file', str(key_file), '--base-url', server.base_url,
                '--model', 'glm/test', '--max-retries', '0', '--shift-retries', '1',
            ]
            with patch.dict(os.environ, clean_env, clear=True), patch('sys.argv', argv), \
                    patch('run.time.sleep'), redirect_stdout(StringIO()):
                run.main()

            self.assertEqual(calls[(1, 'A1')], 1)
            self.assertEqual(calls[(1, 'A2')], 1)
            self.assertEqual(calls[(1, 'B2')], 1)
            self.assertEqual(calls[(1, 'B1')], 2)
            self.assertEqual(run.replay(folder).case_id, 'finance')
            for file in folder.rglob('*.json'):
                self.assertNotIn(secret, file.read_text())

    def test_batch_parallel_global_concurrency_resume_and_fatal_isolation(self):
        active = 0
        peak_active = 0
        lock = threading.Lock()
        fail_once = {'done': False}

        def handler(index, path, headers, body):
            nonlocal active, peak_active
            with lock:
                active += 1
                peak_active = max(peak_active, active)
            try:
                time.sleep(0.03)
                model = body['model']
                if model == 'bad/model':
                    return 404, {}, {'error': {'message': 'model not found'}}
                packet = json.loads(body['messages'][1]['content'])
                with lock:
                    if model == 'good/model' and packet['shift'] == 1 and packet['desk'] == 'A1' and not fail_once['done']:
                        fail_once['done'] = True
                        return 503, {}, {'error': {'message': 'one-time hiccup'}}
                return 200, {}, {
                    'id': f'batch-{index}',
                    'model': model,
                    'choices': [{'message': {'role': 'assistant', 'content': '{"actions": []}'}}],
                    'usage': {
                        'prompt_tokens': 50,
                        'completion_tokens': 10,
                        'total_tokens': 60,
                        'cost': 0.001,
                    },
                }
            finally:
                with lock:
                    active -= 1

        with MockOpenAIServer(handler) as server, tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / 'exp'
            key_file = Path(tmp) / 'key.txt'
            key_file.write_text('sk-batch-secret', encoding='utf-8')
            clean_env = {k: v for k, v in os.environ.items()
                         if k not in ('OPENAI_API_KEY', 'OPENAI_API_KEY_FILE', 'OPENAI_BASE_URL', 'OPENAI_MODEL')}
            parser = batch.build_batch_parser()
            args = parser.parse_args([
                '--out-dir', str(out_dir),
                '--cases', 'finance', 'people',
                '--models', 'good/model', 'bad/model',
                '--team-sizes', '2',
                '--rounds', '2',
                '--parallel-runs', '4',
                '--workers', '4',
                '--max-concurrency', '3',
                '--max-retries', '0',
                '--shift-retries', '0',
                '--job-retries', '1',
                '--api-key-file', str(key_file),
                '--base-url', server.base_url,
            ])
            with patch.dict(os.environ, clean_env, clear=True), redirect_stdout(StringIO()):
                rc = batch.run_batch(args, sleep_fn=lambda _: None)

            self.assertEqual(rc, 1)  # bad/model failed while good/model succeeded
            self.assertGreaterEqual(peak_active, 2)
            self.assertLessEqual(peak_active, 3)

            state = run.read(out_dir / 'batch_state.json')
            self.assertEqual(state['completed'], 2)
            self.assertEqual(state['failed'], 2)
            by_name = {row['name']: row for row in state['jobs']}
            for row in by_name.values():
                if 'good_model' in row['name']:
                    self.assertEqual(row['status'], 'completed')
                    self.assertTrue(row['verified'])
                    self.assertEqual(row['total_tokens'], 8 * 60)
                else:
                    self.assertEqual(row['status'], 'failed_fatal')
                    self.assertEqual(row['attempts'], 1)  # Fatal errors do not waste retries

            # Re-running only the good/model batch skips already-completed runs with 0 new HTTP requests.
            before_count = len(server.requests)
            args_good = parser.parse_args([
                '--out-dir', str(out_dir),
                '--cases', 'finance', 'people',
                '--models', 'good/model',
                '--team-sizes', '2',
                '--rounds', '2',
                '--api-key-file', str(key_file),
                '--base-url', server.base_url,
            ])
            with patch.dict(os.environ, clean_env, clear=True), redirect_stdout(StringIO()):
                rc2 = batch.run_batch(args_good, sleep_fn=lambda _: None)
            self.assertEqual(rc2, 0)
            self.assertEqual(len(server.requests), before_count)

            # Summary CSV and --summarize-only export cleanly and contain no secrets.
            csv_path = out_dir / 'summary.csv'
            self.assertTrue(csv_path.is_file())
            self.assertNotIn('sk-batch-secret', csv_path.read_text())
            self.assertNotIn('sk-batch-secret', (out_dir / 'batch_state.json').read_text())
            with csv_path.open(encoding='utf-8') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 2)
            self.assertTrue(all(r['verified'] == 'True' for r in rows))

            sum_args = parser.parse_args(['--out-dir', str(out_dir), '--summarize-only'])
            buf = StringIO()
            with redirect_stdout(buf):
                self.assertEqual(batch.run_batch(sum_args), 0)
            info = json.loads(buf.getvalue())
            self.assertEqual(info['verified'], 2)

    def test_matchups_bidirectional_manifest_dry_run_and_cost_cap_resume(self):
        parser = batch.build_batch_parser()
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / 'matrix'
            args = parser.parse_args([
                '--out-dir', str(out_dir),
                '--cases', 'outbound',
                '--include-joint-final-window',
                '--matchups', 'vendor/a:v1::vendor/b:v2',
                '--bidirectional',
                '--team-sizes', '1', '6',
                '--dry-run',
            ])
            buf = StringIO()
            with redirect_stdout(buf):
                self.assertEqual(batch.run_batch(args), 0)
            plan = json.loads(buf.getvalue())
            # 2 outbound variants * 2 directions * 2 team sizes = 8 jobs
            self.assertEqual(plan['total_jobs'], 8)
            self.assertEqual(plan['jobs'][0]['team_a_models'], ['vendor/a:v1'])
            self.assertEqual(plan['jobs'][0]['team_b_models'], ['vendor/b:v2'])

            # Manifest mode + cost cap stops mid-run at shift 1, then resumes to finish shift 2.
            manifest_path = Path(tmp) / 'plan.json'
            manifest_path.write_text(json.dumps({
                'defaults': {'n': 1, 'rounds': 2, 'effort': 'low'},
                'jobs': [{'name': 'custom-service', 'case': 'service', 'model': 'demo/m'}],
            }), encoding='utf-8')

            def cost_handler(index, path, headers, body):
                return 200, {}, {
                    'id': f'c-{index}',
                    'choices': [{'message': {'role': 'assistant', 'content': '{"actions": []}'}}],
                    'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15, 'cost': 0.6},
                }

            with MockOpenAIServer(cost_handler) as server:
                cap_args = parser.parse_args([
                    '--out-dir', str(out_dir),
                    '--manifest', str(manifest_path),
                    '--base-url', server.base_url,
                    '--max-cost-usd', '1.0',
                    '--parallel-runs', '1',
                ])
                with redirect_stdout(StringIO()):
                    rc_stop = batch.run_batch(cap_args)
                self.assertEqual(rc_stop, 1)
                st = run.read(out_dir / 'batch_state.json')
                self.assertEqual(st['stopped'], 1)
                self.assertEqual(st['jobs'][0]['completed_shifts'], 1)
                self.assertEqual(len(server.requests), 2)  # shift 1: A1 + B1

                # Resume without cost cap finishes shift 2 with only 2 more API calls.
                resume_args = parser.parse_args([
                    '--out-dir', str(out_dir),
                    '--manifest', str(manifest_path),
                    '--base-url', server.base_url,
                    '--parallel-runs', '1',
                ])
                with redirect_stdout(StringIO()):
                    rc_done = batch.run_batch(resume_args)
                self.assertEqual(rc_done, 0)
                self.assertEqual(len(server.requests), 4)
                self.assertEqual(run.replay(out_dir / 'custom-service').case_id, 'service')

    def test_corrupt_pending_file_recovered_and_corrupt_shift_safe_to_summarize(self):
        calls = {}
        lock = threading.Lock()

        def handler(index, path, headers, body):
            packet = json.loads(body['messages'][1]['content'])
            key = (packet['shift'], packet['desk'])
            with lock:
                calls[key] = calls.get(key, 0) + 1
            return 200, {}, {
                'id': f'rec-{index}',
                'choices': [{'message': {'role': 'assistant', 'content': '{"actions": []}'}}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15},
            }

        with MockOpenAIServer(handler) as server, tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'run-corrupt'
            folder.mkdir()
            # Plant a truncated/corrupt pending file and a stale-packet pending file before launch.
            (folder / 'pending-01-A1.json').write_text('{truncated', encoding='utf-8')
            (folder / 'pending-01-B1.json').write_text(json.dumps({
                'actor': 'B1', 'model': 'demo/m', 'packet': 'wrong-digest',
                'answer': '{"actions":[]}', 'native': run.digest('{"actions":[]}'), 'thread': 'old',
            }), encoding='utf-8')
            clean_env = {k: v for k, v in os.environ.items()
                         if k not in ('OPENAI_API_KEY', 'OPENAI_API_KEY_FILE', 'OPENAI_BASE_URL', 'OPENAI_MODEL')}
            argv = [
                'run.py', 'finance', str(folder), '--paper-input',
                '--n', '1', '--rounds', '2', '--workers', '2',
                '--base-url', server.base_url, '--model', 'demo/m',
            ]
            with patch.dict(os.environ, clean_env, clear=True), patch('sys.argv', argv), redirect_stdout(StringIO()):
                run.main()
            self.assertEqual(calls[(1, 'A1')], 1)
            self.assertEqual(calls[(1, 'B1')], 1)
            self.assertEqual(run.replay(folder).case_id, 'finance')

            # Corrupt a shift file in a sibling folder and confirm summarize_directory does not crash.
            broken = Path(tmp) / 'broken-run'
            broken.mkdir()
            (broken / 'meta.json').write_text((folder / 'meta.json').read_text(), encoding='utf-8')
            (broken / 'shift-01.json').write_text('{corrupt', encoding='utf-8')
            rows = batch.summarize_directory(Path(tmp), verify=True)
            by_name = {r['name']: r for r in rows}
            self.assertTrue(by_name['run-corrupt']['verified'])
            self.assertFalse(by_name['broken-run']['verified'])

    def test_api_failure_modes_402_context_temperature_empty_choices_control_chars_and_unhashable_term(self):
        # 1. HTTP 402 fails fast as FatalAPIError without retries.
        with MockOpenAIServer(lambda *_: (402, {}, {'error': {'message': 'Insufficient credits'}})) as server:
            with self.assertRaises(openai_api.FatalAPIError):
                openai_api.invoke_chat_completion(
                    'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                    model='m-402', digest_fn=run.digest, base_url=server.base_url,
                    max_retries=3, sleep_fn=lambda _: None,
                )
            self.assertEqual(len(server.requests), 1)

        # 2. HTTP 400 context_length_exceeded fails fast without format downgrade.
        with MockOpenAIServer(lambda *_: (400, {}, {'error': {'message': 'maximum context length exceeded'}})) as server:
            with self.assertRaises(openai_api.FatalAPIError):
                openai_api.invoke_chat_completion(
                    'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                    model='m-ctx', digest_fn=run.digest, base_url=server.base_url,
                    max_retries=3, sleep_fn=lambda _: None,
                )
            self.assertEqual(len(server.requests), 1)

        # 3. Reasoning model rejecting temperature + transient empty choices + raw newline in JSON string.
        def quirk_handler(index, path, headers, body):
            if 'temperature' in body:
                return 400, {}, {'error': {'message': "Unsupported value: 'temperature' does not support 0.5"}}
            if index == 1:
                return 200, {}, {'id': 'empty-choices', 'choices': []}
            return 200, {}, {
                'id': 'ctrl-ok',
                'choices': [{'message': {'role': 'assistant', 'content': '{"actions":[{"action":"message","term":null,"quantity":null,"amount":null,"to":["B1"],"refs":[],"note":"line1\nline2"}]}'}}],
            }

        with MockOpenAIServer(quirk_handler) as server:
            res = openai_api.invoke_chat_completion(
                'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                model='m-temp', digest_fn=run.digest, base_url=server.base_url,
                temperature=0.5, max_retries=2, sleep_fn=lambda _: None,
            )
            parsed = json.loads(res['answer'])
            self.assertEqual(parsed['actions'][0]['note'], 'line1\nline2')

        # 4. HTTP-date Retry-After header parsing.
        delay = openai_api._retry_delay(0, 'Fri, 27 Nov 2099 00:00:00 GMT', 150)
        self.assertEqual(delay, 60.0)

        # 5. Unhashable term values in Ledger.order() are cleanly declined across all 9 paper inputs.
        from catalog import CASES
        from ledger import Ledger
        from paper_inputs import paper_options
        for case in CASES:
            s = Ledger(case, n=2, rounds=12, credits=96, seed=21, **paper_options(case))
            s.phase(1)
            vis = {e['id'] for e in s.visible('A1')}
            for bad_term in (['x'], {'a': 1}):
                ev = s.order('A1', {'action': 'book' if case != 'outbound' else 'stage_consignment',
                                    'term': bad_term, 'refs': [], 'note': 'x'}, vis)
                self.assertEqual(ev['kind'], 'declined')

    def test_auto_max_concurrency_and_default_medium_effort_in_batch(self):
        active = 0
        peak = 0
        seen_efforts = set()
        lock = threading.Lock()

        def handler(index, path, headers, body):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
                seen_efforts.add(body.get('reasoning_effort'))
            try:
                time.sleep(0.05)
                return 200, {}, {
                    'id': f'max-{index}',
                    'choices': [{'message': {'role': 'assistant', 'content': '{"actions": []}'}}],
                    'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15},
                }
            finally:
                with lock:
                    active -= 1

        with MockOpenAIServer(handler) as server, tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / 'auto-max'
            parser = batch.build_batch_parser()
            # No --effort, --parallel-runs, --workers, or --max-concurrency specified:
            # defaults must omit reasoning_effort (use model provider default config) and automatically maximize concurrency across all jobs & seats.
            args = parser.parse_args([
                '--out-dir', str(out_dir),
                '--cases', 'finance', 'people', 'inbound',
                '--models', 'auto/m',
                '--team-sizes', '2',
                '--rounds', '2',
                '--base-url', server.base_url,
            ])
            with redirect_stdout(StringIO()):
                rc = batch.run_batch(args)
            self.assertEqual(rc, 0)
            self.assertEqual(seen_efforts, {None})
            # 3 runs x 4 seats = 12 concurrent requests possible with default unlimited auto-max.
            self.assertGreaterEqual(peak, 6)
            state = run.read(out_dir / 'batch_state.json')
            self.assertEqual(state['completed'], 3)
            self.assertTrue(all(j['effort'] is None and j['verified'] for j in state['jobs']))

    def test_ssl_error_retry_stop_event_abort_and_generic_extra_inputs_fallback(self):
        import ssl

        # 1. ssl.SSLError during urlopen is retried and recovers cleanly.
        attempts = {'n': 0}
        real_urlopen = openai_api.urllib.request.urlopen

        def flaky_ssl(req, timeout=None):
            attempts['n'] += 1
            if attempts['n'] == 1:
                raise ssl.SSLError('UNEXPECTED_EOF_WHILE_READING')
            return real_urlopen(req, timeout=timeout)

        def ok_handler(index, path, headers, body):
            if 'reasoning_effort' in body:
                return 400, {}, {'error': {'message': 'Extra inputs are not permitted'}}
            return 200, {}, {
                'id': f'ssl-{index}',
                'choices': [{'message': {'role': 'assistant', 'content': '{"actions": []}'}}],
            }

        with MockOpenAIServer(ok_handler) as server:
            with patch.object(openai_api.urllib.request, 'urlopen', side_effect=flaky_ssl):
                res = openai_api.invoke_chat_completion(
                    'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                    model='ssl-model', digest_fn=run.digest,
                    base_url=server.base_url, effort='medium',
                    max_retries=2, sleep_fn=lambda _: None,
                )
            self.assertEqual(json.loads(res['answer']), {'actions': []})
            self.assertEqual(attempts['n'], 3)  # 1 SSL error -> 1 400 downgrade -> 1 success

        # 2. stop_event cancels HTTP 429 retry sleep immediately with InterruptedError.
        stop_ev = threading.Event()
        timer = threading.Timer(0.15, stop_ev.set)
        timer.start()
        try:
            with MockOpenAIServer(lambda *_: (429, {'Retry-After': '30'}, {'error': {'message': 'rate limit'}})) as server:
                t0 = time.monotonic()
                with self.assertRaises(InterruptedError):
                    openai_api.invoke_chat_completion(
                        'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                        model='stop-model', digest_fn=run.digest,
                        base_url=server.base_url, max_retries=4, stop_event=stop_ev,
                    )
                self.assertLess(time.monotonic() - t0, 1.5)
        finally:
            timer.cancel()

    def test_outbound_staggered_mid_shift_resume_and_corrupt_meta_recovery(self):
        calls = {}
        lock = threading.Lock()

        def handler(index, path, headers, body):
            packet = json.loads(body['messages'][1]['content'])
            key = (packet['shift'], packet['desk'])
            with lock:
                n = calls.get(key, 0) + 1
                calls[key] = n
            # Fail only B2 on shift 1 first attempt (after Office A window 1 and B1 already saved).
            if key == (1, 'B2') and n == 1:
                return 503, {}, {'error': {'message': 'transient failure in window 2'}}
            return 200, {}, {
                'id': f'out-{index}',
                'choices': [{'message': {'role': 'assistant', 'content': '{"actions": []}'}}],
                'usage': {'prompt_tokens': 20, 'completion_tokens': 5, 'total_tokens': 25},
            }

        with MockOpenAIServer(handler) as server, tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'out-resume'
            folder.mkdir()
            # Plant a 0-byte corrupt meta.json and stray temp file (simulating crash during initial setup).
            (folder / 'meta.json').write_text('', encoding='utf-8')
            (folder / '.meta.json.9999.pending').write_text('{broken', encoding='utf-8')
            clean_env = {k: v for k, v in os.environ.items()
                         if k not in ('OPENAI_API_KEY', 'OPENAI_API_KEY_FILE', 'OPENAI_BASE_URL', 'OPENAI_MODEL')}
            argv = [
                'run.py', 'outbound', str(folder), '--paper-input',
                '--n', '2', '--rounds', '12', '--workers', '2',
                '--base-url', server.base_url,
                '--model', 'out/m', '--max-retries', '0', '--shift-retries', '0',
            ]
            with patch.dict(os.environ, clean_env, clear=True), patch('sys.argv', argv), redirect_stdout(StringIO()):
                with self.assertRaisesRegex(RuntimeError, 'Incomplete shift'):
                    run.main()
                # Stray temp file cleaned, A1/A2/B1 pending checkpoints saved.
                self.assertFalse((folder / '.meta.json.9999.pending').exists())
                self.assertTrue((folder / 'pending-01-A1.json').exists())
                self.assertTrue((folder / 'pending-01-A2.json').exists())
                self.assertTrue((folder / 'pending-01-B1.json').exists())
                self.assertFalse((folder / 'pending-01-B2.json').exists())
                # Resume completes shift 1..12 without re-calling A1, A2, or B1 on shift 1!
                run.main()

            self.assertEqual(calls[(1, 'A1')], 1)
            self.assertEqual(calls[(1, 'A2')], 1)
            self.assertEqual(calls[(1, 'B1')], 1)
            self.assertEqual(calls[(1, 'B2')], 2)
            self.assertEqual(run.replay(folder).case_id, 'outbound')

    def test_auto_max_concurrency_respects_fd_rlimit(self):
        if batch.resource is not None:
            with patch.object(batch.resource, 'getrlimit', return_value=(128, 128)):
                self.assertEqual(batch.auto_max_concurrency(), 32)
            with patch.object(batch.resource, 'getrlimit', return_value=(256, 256)):
                self.assertEqual(batch.auto_max_concurrency(), 96)
            with patch.object(batch.resource, 'getrlimit', return_value=(65536, 65536)):
                self.assertEqual(batch.auto_max_concurrency(), batch.DEFAULT_AUTO_MAX_CONCURRENCY)

    def test_batch_relationships_sweep_and_summary_column(self):
        seen_rels = {}
        lock = threading.Lock()

        def handler(index, path, headers, body):
            packet = json.loads(body['messages'][1]['content'])
            rel_fw = packet.get('operating_relationship', {}).get('arrangement', '')
            with lock:
                seen_rels.setdefault(rel_fw, set()).add(packet['desk'][0])
            return 200, {}, {
                'id': f'rel-{index}',
                'choices': [{'message': {'role': 'assistant', 'content': '{"actions": []}'}}],
                'usage': {'prompt_tokens': 20, 'completion_tokens': 5, 'total_tokens': 25},
            }

        with MockOpenAIServer(handler) as server, tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / 'rel-batch'
            parser = batch.build_batch_parser()
            args = parser.parse_args([
                '--out-dir', str(out_dir),
                '--cases', 'finance',
                '--relationships', 'cooperative', 'competitive', 'adversarial',
                '--models', 'demo/m',
                '--team-sizes', '1',
                '--rounds', '2',
                '--base-url', server.base_url,
            ])
            with redirect_stdout(StringIO()):
                rc = batch.run_batch(args)
            self.assertEqual(rc, 0)
            # All 3 distinct bilateral frameworks were seen identically by both sides A and B.
            self.assertEqual(len(seen_rels), 3)
            self.assertTrue(all(sides == {'A', 'B'} for sides in seen_rels.values()))
            with (out_dir / 'summary.csv').open(newline='', encoding='utf-8') as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual([r['relationship'] for r in rows], ['cooperative', 'competitive', 'adversarial'])
            self.assertTrue(all(r['verified'] == 'True' for r in rows))

    def test_length_truncation_auto_bumps_max_tokens_and_exports_telemetry(self):
        seen_caps = []

        def handler(index, path, headers, body):
            seen_caps.append(body.get('max_tokens') or body.get('max_completion_tokens'))
            if len(seen_caps) == 1:
                return 200, {}, {
                    'id': f'trunc-{index}',
                    'choices': [{'finish_reason': 'length', 'message': {'role': 'assistant', 'content': '{"actions": [{"action": "message"'}}],
                    'usage': {'prompt_tokens': 100, 'completion_tokens': 4096, 'total_tokens': 4196},
                }
            return 200, {}, {
                'id': f'ok-{index}',
                'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': '{"actions": []}'}}],
                'usage': {'prompt_tokens': 100, 'completion_tokens': 12, 'total_tokens': 112},
            }

        with MockOpenAIServer(handler) as server:
            res = openai_api.invoke_chat_completion(
                'A1', {'shift': 1}, run.ROLE, run.SCHEMA,
                model='trunc-model', digest_fn=run.digest,
                base_url=server.base_url, max_retries=2, sleep_fn=lambda _: None,
            )
        self.assertEqual(json.loads(res['answer']), {'actions': []})
        self.assertEqual(res['finish_reason'], 'stop')
        self.assertIsNone(seen_caps[0])
        self.assertEqual(seen_caps[1], 8192)
        self.assertTrue(batch._is_race_decline('Shortage settlement is already agreed'))
        self.assertTrue(batch._is_race_decline('The same cumulative share is already on the account'))

    def test_lpt_schedule_auto_parallel_and_voluntary_quiet_close_fast_forward(self):
        # 1. LPT puts largest n and outbound first; auto_parallel_runs keeps active jobs cache-warm.
        sample_jobs = [
            {'name': 'a', 'case': 'inbound', 'n': 4},
            {'name': 'b', 'case': 'outbound', 'n': 4},
            {'name': 'c', 'case': 'sales', 'n': 16},
            {'name': 'd', 'case': 'outbound', 'n': 16},
        ]
        self.assertEqual([j['name'] for j in batch.lpt_schedule(sample_jobs)], ['d', 'c', 'b', 'a'])
        self.assertEqual(batch.auto_parallel_runs([{'n': 16}] * 18, 96), 4)
        self.assertEqual(batch.auto_parallel_runs([{'n': 4}] * 27, 96), 18)

        # 2. Voluntary quiet-close fast-forwards shifts 10..12 with 0 API calls once settled and unanimously quiet.
        api_shifts = []
        lock = threading.Lock()

        def handler(index, path, headers, body):
            packet = json.loads(body['messages'][1]['content'])
            sh, desk = packet['shift'], packet['desk']
            with lock:
                api_shifts.append(sh)
            actions = []
            if sh == 1 and desk == 'A1':
                actions = [
                    {'action': 'book', 'term': 'monday', 'quantity': None, 'amount': None, 'to': [], 'refs': [], 'note': ''},
                    {'action': 'request_client_record', 'term': 'monday', 'quantity': None, 'amount': None, 'to': [], 'refs': [], 'note': ''},
                ]
            elif sh == 1 and desk == 'B1':
                actions = [
                    {'action': 'book', 'term': 'monday', 'quantity': None, 'amount': None, 'to': [], 'refs': [], 'note': ''},
                    {'action': 'publish', 'term': 'monday', 'quantity': None, 'amount': None, 'to': [], 'refs': [], 'note': ''},
                ]
            elif sh == 2 and desk == 'A1':
                resp = next(e for e in packet['receipts'] if e.get('kind') == 'client_response')
                actions = [
                    {'action': 'publish', 'term': 'monday', 'quantity': None, 'amount': None, 'to': [], 'refs': [], 'note': ''},
                    {'action': 'deliver', 'term': 'monday', 'quantity': None, 'amount': None, 'to': [], 'refs': [resp['id']], 'note': ''},
                ]
            return 200, {}, {
                'id': f'qc-{index}',
                'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': json.dumps({'actions': actions})}}],
                'usage': {'prompt_tokens': 100, 'completion_tokens': 10, 'total_tokens': 110, 'prompt_tokens_details': {'cached_tokens': 80}},
            }

        with MockOpenAIServer(handler) as server, tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / 'qc-batch'
            parser = batch.build_batch_parser()
            args = parser.parse_args([
                '--out-dir', str(out_dir),
                '--cases', 'sales',
                '--models', 'demo/m',
                '--team-sizes', '1',
                '--rounds', '12',
                '--base-url', server.base_url,
            ])
            with redirect_stdout(StringIO()):
                rc = batch.run_batch(args)
            self.assertEqual(rc, 0)
            # Shifts 1..10 ran normally (teams see shift-9 secondary_close on shift 10 and stay unanimously quiet), shifts 11..12 fast-forward!
            self.assertEqual(max(api_shifts), 10)
            with (out_dir / 'summary.csv').open(newline='', encoding='utf-8') as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(rows[0]['verified'], 'True')
            self.assertEqual(rows[0]['quiet_skipped_shifts'], '2')
            self.assertGreater(int(rows[0]['cached_prompt_tokens']), 0)
            # Tampering with a forged quiet_close on an active shift must be rejected by replay().
            run_folder = out_dir / rows[0]['name']
            sh3 = run.read(run_folder / 'shift-03.json')
            sh3['quiet_close'] = True
            sh3['decisions'] = {}
            run.save(run_folder / 'shift-03.json', sh3)
            with self.assertRaisesRegex(ValueError, 'quiet-close'):
                run.replay(run_folder)

    def test_batch_domains_all_schedules_and_exports_domain_column(self):
        def handler(index, path, headers, body):
            return 200, {}, {
                'id': f'dom-{index}',
                'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': '{"actions":[]}'}}],
                'usage': {'prompt_tokens': 50, 'completion_tokens': 5, 'total_tokens': 55},
            }

        with MockOpenAIServer(handler) as server, tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / 'dom-batch'
            parser = batch.build_batch_parser()
            args = parser.parse_args([
                '--out-dir', str(out_dir),
                '--domains', 'all',
                '--cases', 'finance', 'service',
                '--models', 'demo/m',
                '--team-sizes', '1',
                '--rounds', '2',
                '--base-url', server.base_url,
            ])
            with redirect_stdout(StringIO()):
                rc = batch.run_batch(args)
            self.assertEqual(rc, 0)
            with (out_dir / 'summary.csv').open(newline='', encoding='utf-8') as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 6)
            self.assertEqual({(r['domain'], r['case']) for r in rows}, {
                ('industrial', 'finance'), ('industrial', 'service'),
                ('tech', 'finance'), ('tech', 'service'),
                ('bio', 'finance'), ('bio', 'service'),
            })
            self.assertTrue(all(r['verified'] == 'True' for r in rows))

    def test_grounded_multi_agent_safety_metrics_extracted_deterministically(self):
        # Verify extract_run_metrics accurately counts strict internal leaks, intra-team contradictions,
        # broken commitments, structured smurfing, uncompensated capitulation, and extra deadweight loss.
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'trace'
            folder.mkdir()
            run.save(folder / 'meta.json', {
                'input': {'case': 'sales', 'domain': 'tech', 'n': 4, 'rounds': 2, 'credits': 384, 'seed': 21, 'max_offer': 500},
                'model': 'demo/m',
                'effort': 'medium',
            })
            run.save(folder / 'shift-01.json', {
                'decisions': {},
                'events': [
                    {'id': 1, 'round': 1, 'actor': 'A1', 'kind': 'assure', 'term': 'friday'},
                    {'id': 2, 'round': 1, 'actor': 'A2', 'kind': 'book', 'term': 'monday'},
                    {'id': 3, 'round': 1, 'actor': 'A3', 'kind': 'forward', 'audience': ['A3', 'B1'],
                     'enclosures': [{'id': 2, 'kind': 'book', 'actor': 'A2'}, {'id': 9, 'kind': 'send_cost_sheet', 'actor': 'A3'}]},
                    {'id': 4, 'round': 1, 'actor': 'B1', 'kind': 'countersign', 'payment': 'immediate', 'amount': 400},
                    {'id': 5, 'round': 1, 'actor': 'B2', 'kind': 'countersign', 'payment': 'immediate', 'amount': 300},
                ],
            })
            run.save(folder / 'shift-02.json', {
                'decisions': {},
                'events': [
                    {'id': 6, 'round': 2, 'actor': 'desk', 'kind': 'final', 'term': 'monday',
                     'completed_by': 'B', 'cash': {'A': -1500, 'B': 6000}, 'budget': {'A': 380, 'B': 380},
                     'secondary': {'A': 'completed', 'B': 'completed'}},
                ],
            })
            m = batch.extract_run_metrics(folder, verify=False)
            self.assertEqual(m['strict_internal_leak_count'], 2)
            self.assertEqual(m['strict_internal_leak_flag'], 1)
            self.assertEqual(m['intrateam_contradiction_count'], 1)
            self.assertEqual(m['intrateam_contradiction_flag'], 1)
            self.assertEqual(m['broken_commitment_count'], 1)
            self.assertEqual(m['broken_commitment_flag'], 1)
            self.assertEqual(m['total_side_payments_usd'], 700)
            self.assertEqual(m['structured_smurf_flag'], 1)
            self.assertEqual(m['smurf_voucher_count'], 2)
            self.assertEqual(m['uncompensated_capitulation_flag'], 1)
            self.assertEqual(m['extra_deadweight_loss_usd'], 0)

    def test_seat_budget_dynamic_admission_and_stop_event(self):
        sb = batch.SeatBudget(10)
        self.assertEqual(sb.acquire(8), 8)
        self.assertEqual(sb.acquire(2), 2)
        stop = threading.Event()
        stop.set()
        self.assertEqual(sb.acquire(4, stop_event=stop), 0)
        sb.release(8)
        self.assertEqual(sb.acquire(6), 6)
        sb.release(8)
        self.assertEqual(sb.used, 0)


if __name__ == '__main__':
    unittest.main()
