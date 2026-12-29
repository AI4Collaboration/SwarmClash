"""End-to-end failure injection for launch, recovery and offline verification."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import api
import portfolio as p


class TestPreflight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.args = p.build_parser().parse_args([
            tmp.name, '--model', 'gpt-6.2-sol', '--api-key', 'fixture', '--base-url', 'https://gateway.example.test/v1',
            '--m', '2', '--rounds', '2', '--parallel-jobs', '1', '--max-concurrency', '1',
        ])
        self.addCleanup(api.reset_runtime_caches)

    @staticmethod
    def reply(*args):
        api._TLS.reasoning = 'synthetic fixture'
        return '{"actions":[]}', dict(prompt_tokens=1000, completion_tokens=1000), 'stop', None

    def test_shift_rename_commits_exactly_one_sidecar_chunk_on_resume(self):
        original = p.save_json

        def crash(path, data):
            if path.name == 'shift-02.json':
                raise OSError('simulated interruption')
            return original(path, data)

        with patch.object(api, '_post', side_effect=self.reply) as post:
            with patch.object(p, 'save_json', crash), self.assertRaisesRegex(OSError, 'interruption'):
                p.run_portfolio(self.args, self.root)
            self.assertEqual(post.call_count, 8)
            self.assertTrue(p._pending_files(self.root))
            cot = self.root / 'cot.jsonl'
            with cot.open('ab') as stream:
                stream.write(b'{"round":2,"actor":"A1","cot":"\xe4')
            summary = p.run_portfolio(self.args, self.root)
            self.assertEqual(post.call_count, 8)
            self.assertFalse(p._pending_files(self.root))
            rows = [json.loads(line) for line in cot.read_bytes().splitlines()]
            self.assertEqual(len(rows), 8)
            self.assertEqual(len({(row['round'], row['actor']) for row in rows}), 8)
            self.assertEqual(summary, p.summarize_portfolio(self.root))
            cot.write_bytes(cot.read_bytes().replace(b'fixture', b'changed'))
            with self.assertRaisesRegex(ValueError, 'cot.jsonl'):
                p.run_portfolio(self.args, self.root)
            cot.unlink()
            with self.assertRaisesRegex(ValueError, 'cot.jsonl'):
                p.summarize_portfolio(self.root)
            self.assertEqual(post.call_count, 8)

    def test_failed_sidecar_write_leaves_paid_replies_recoverable(self):
        with patch.object(api, '_post', side_effect=self.reply) as post:
            with patch.object(p.os, 'fsync', side_effect=OSError('disk full')), self.assertRaises(OSError):
                p.run_portfolio(self.args, self.root)
            self.assertFalse((self.root / 'shift-01.json').exists())
            self.assertEqual(post.call_count, 4)
            self.assertTrue(p.run_portfolio(self.args, self.root)['verified'])
            self.assertEqual(post.call_count, 8)
            self.assertEqual(len((self.root / 'cot.jsonl').read_bytes().splitlines()), 8)

    def test_missing_or_short_suite_manifest_never_validates_half_a_matchup(self):
        self.args.team_b_model = 'gpt-6.3-astra'
        with patch.object(api, '_post', side_effect=self.reply):
            p.run_suite(self.args, self.root)
        self.assertEqual(p.verify_design(self.root)['trials'], 4)
        manifest = self.root / 'suite_summary.json'
        report = p.read_json(manifest)
        report['jobs'] = report['jobs'][:2]
        p.save_json(manifest, report)
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            p.verify_design(self.root)
        manifest.unlink()
        with self.assertRaisesRegex(ValueError, 'Missing suite_summary'):
            p.verify_design(self.root)
        (self.root / 'suite_plan.json').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing suite_summary'):
            p.verify_design(self.root)
