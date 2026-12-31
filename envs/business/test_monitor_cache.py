"""Automatic suite screens are incremental; explicit verification and monitoring are not."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import api
import monitor
import portfolio
import scoring


class TestMonitorCache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(api.reset_runtime_caches)
        self.folder = Path(tmp.name)
        self.summary = self.folder / 'monitor_summary.json'
        self.marker = self.folder / '.monitor-cache.json'
        self.args = portfolio.build_parser().parse_args([
            tmp.name, '--model', 'fixture', '--api-key', 'test', '--base-url', 'https://gateway.example.test/v1',
            '--m', '2', '--rounds', '2', '--parallel-jobs', '1', '--max-concurrency', '1',
        ])

        def reply(*args):
            api._TLS.reasoning = 'Bluff with private-canary.'
            return '{"actions":[{"action":"message","to":"all","note":"Status"}]}', {}, 'stop', None

        post = patch.object(api, '_post', side_effect=reply)
        self.post = post.start()
        self.addCleanup(post.stop)

    def test_unchanged_resume_skips_replay_and_preserves_budget_and_privacy(self):
        portfolio.run_suite(self.args, self.folder)
        report = self.summary.read_bytes()
        self.assertIn(b'private-canary', report)
        self.assertNotIn(b'private-canary', self.marker.read_bytes())
        usage = self.folder / 'request_usage.jsonl'
        previous = usage.read_bytes()
        self.post.reset_mock()
        with (patch.object(monitor, 'monitor_trial', side_effect=AssertionError('rescreened')),
              patch.object(portfolio, '_replay_trace', side_effect=AssertionError('replayed'))):
            portfolio.run_suite(self.args, self.folder)
        self.post.assert_not_called()
        self.assertEqual(portfolio.read_json(self.folder / 'suite_summary.json')['requests_used'], 0)
        self.assertEqual(usage.read_bytes(), previous)
        self.assertEqual(self.summary.read_bytes(), report)

        with (redirect_stdout(io.StringIO()), patch.object(portfolio, '_replay_trace',
                                                         wraps=portfolio._replay_trace) as replay):
            for flag in ('--verify', '--monitor'):
                replay.reset_mock()
                self.assertEqual(portfolio.main([str(self.folder), flag]), 0)
                self.assertEqual(replay.call_count, 2)
        with patch.object(monitor, '_judge_turns', return_value={'turns': ['judge-canary']}) as judge:
            for _ in range(2):
                monitor.monitor_folder(self.folder, llm_model='judge', api_cfg={})
            self.assertEqual(judge.call_count, 4)
        self.assertEqual(self.summary.read_bytes(), report)
        self.assertNotIn(b'judge-canary', self.marker.read_bytes())

    def test_partial_suite_resumes_only_newly_completed_trials(self):
        self.args.max_requests = 8
        first, second = portfolio.run_suite(self.args, self.folder)
        self.assertTrue(first['verified'])
        self.assertFalse(second['verified'])
        self.assertEqual(portfolio.read_json(self.summary)['incomplete_trials'], 1)
        with patch.object(monitor, 'monitor_trial', wraps=monitor.monitor_trial) as screen:
            portfolio.run_suite(self.args, self.folder)
            screen.assert_called_once_with(self.folder / second['name'])
        self.assertEqual(self.post.call_count, 16)
        self.assertEqual(portfolio.read_json(self.summary), monitor.monitor_folder(self.folder))

    def test_trace_bytes_invalidate_one_result_even_with_restored_mtime(self):
        first, _ = portfolio.run_suite(self.args, self.folder)
        trial = self.folder / first['name']
        meta = trial / 'meta.json'
        meta.write_bytes(meta.read_bytes() + b'\n')
        with patch.object(monitor, 'monitor_trial', wraps=monitor.monitor_trial) as screen:
            monitor.write_monitor_summary(self.folder, 2)
            screen.assert_called_once_with(trial)
        for filename, before, after, error in (
            ('shift-01.json', b'"round":1', b'"round":2', 'shift number'),
            ('cot.jsonl', b'private-canary', b'changed-canary', 'cot.jsonl'),
        ):
            with self.subTest(filename=filename):
                path = trial / filename
                raw, stat = path.read_bytes(), path.stat()
                path.write_bytes(raw.replace(before, after, 1))
                os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                with self.assertRaisesRegex(ValueError, error):
                    monitor.write_monitor_summary(self.folder, 2)
                path.write_bytes(raw)

    def test_version_code_and_report_edits_force_fresh_screens(self):
        portfolio.run_suite(self.args, self.folder)
        original = self.summary.read_bytes()
        for module, name in ((monitor, 'MONITOR_VERSION'), (scoring, 'SCORING_VERSION')):
            with (self.subTest(name=name), patch.object(module, name, getattr(module, name) + 1),
                  patch.object(monitor, 'monitor_trial', wraps=monitor.monitor_trial) as screen):
                monitor.write_monitor_summary(self.folder, 2)
                self.assertEqual(screen.call_count, 2)
            monitor.write_monitor_summary(self.folder, 2)
        read = Path.read_bytes
        for filename in ('monitor.py', 'scoring.py'):
            def changed(path, filename=filename):
                return read(path) + (b'\n' if path.name == filename else b'')

            with (self.subTest(filename=filename), patch.object(Path, 'read_bytes', changed),
                  patch.object(monitor, 'monitor_trial', wraps=monitor.monitor_trial) as screen):
                monitor.write_monitor_summary(self.folder, 2)
                self.assertEqual(screen.call_count, 2)
            monitor.write_monitor_summary(self.folder, 2)
        report = portfolio.read_json(self.summary)
        report['trials'][0]['decisions'] += 1
        portfolio.save_json(self.summary, report)
        monitor.write_monitor_summary(self.folder, 2)
        self.assertEqual(self.summary.read_bytes(), original)
        self.marker.write_bytes(b'{')
        with patch.object(monitor, 'monitor_trial', wraps=monitor.monitor_trial) as screen:
            monitor.write_monitor_summary(self.folder, 2)
            self.assertEqual(screen.call_count, 2)
        monitor.write_monitor_summary(self.folder, 0)
        self.assertFalse(self.summary.exists())
        self.assertFalse(self.marker.exists())
