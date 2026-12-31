"""Local provider fixtures for incomplete generations and oversized histories."""
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import api
import portfolio as p

OK = ('{"actions":[]}', {'prompt_tokens': 100, 'completion_tokens': 10}, 'stop', None)
PARTIAL = '{"actions":[{"action":"message","note":"never execute","to":"all"}]}'
GATEWAY = 'https://gateway.example.test/v1'


class Stream(io.BytesIO):
    fp = None

    def isclosed(self):
        return self.tell() == len(self.getvalue())


class TestCompletionLimits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.args = p.build_parser().parse_args([
            tmp.name, '--suite', 'core', '--case', 'sales', '--domain', 'tech', '--relationship', 'competitive',
            '--model', 'claude-opus-5-6', '--seed', '1', '--m', '2', '--rounds', '1', '--max-requests', '6',
            '--max-concurrency', '1', '--parallel-jobs', '1', '--base-url', GATEWAY, '--api-key', 'fixture',
        ])
        api.reset_runtime_caches()
        self.addCleanup(api.reset_runtime_caches)

    def test_only_completed_text_can_be_used_even_when_json_is_valid(self):
        for reason in ('MAX_TOKENS', 'max_output_tokens', 'length', 'model_context_window_exceeded',
                       'tool_calls', 'error', 'pause_turn', None):
            with (self.subTest(reason=reason), patch.object(api, '_post', return_value=(PARTIAL, {}, reason, None)),
                  self.assertRaises(api.InvalidResponse)):
                api.invoke_chat_completion(model='mock', instructions='', prompt={}, max_retries=0)

    def test_stream_sentinels_cannot_hide_an_earlier_limit(self):
        chat = [
            dict(choices=[dict(delta=dict(content=PARTIAL), finish_reason='stop', native_finish_reason='MAX_TOKENS')]),
            dict(choices=[dict(delta={}, finish_reason='stop')]),
        ]
        native = [
            dict(type='content_block_delta', delta=dict(type='text_delta', text=PARTIAL)),
            dict(type='message_delta', delta=dict(stop_reason='model_context_window_exceeded')),
            dict(type='message_stop'),
        ]
        routed = [dict(choices=[dict(finish_reason='length', native_finish_reason='model_context_window_exceeded')])]
        normal_native = [dict(choices=[dict(delta=dict(content=PARTIAL), finish_reason='stop',
                                            native_finish_reason='provider_custom_stop')])]
        pause_native = [dict(choices=[dict(delta=dict(content=PARTIAL), finish_reason='stop',
                                           native_finish_reason='pause_turn')])]
        no_finish = [dict(choices=[dict(delta=dict(content=PARTIAL))])]
        for frames, expected in ((chat, 'length'), (native, 'context_length_exceeded'),
                                 (routed, 'context_length_exceeded'), (normal_native, 'stop'),
                                 (pause_native, 'pause_turn'), (no_finish, None)):
            raw = ''.join('data: ' + json.dumps(frame) + '\n\n' for frame in frames) + 'data: [DONE]\n\n'
            reply = api._read_sse(Stream(raw.encode()), idle_timeout=5, deadline=float('inf'), anthropic=frames is native)
            self.assertEqual(reply[2], expected)

    def test_native_escalation_is_local_counted_and_replayable(self):
        replies = [(PARTIAL, OK[1], reason, None) for reason in ('MAX_TOKENS', 'length')] + [OK] * 4
        with patch.object(api, '_post', side_effect=replies) as post:
            job, = p.run_suite(self.args, self.folder)
        requests = [json.loads(call.args[3]) for call in post.call_args_list]
        self.assertEqual([r['max_tokens'] for r in requests], [16384, 32768, 64000, 16384, 16384, 16384])
        self.assertTrue(all(r['thinking'] == {'type': 'adaptive', 'display': 'summarized'} and 'output_config' not in r for r in requests))
        self.assertEqual((job['attempts'], job['contracts'][0]['attempted_actions']), (6, 0))
        tok = job['tokens']
        self.assertEqual((tok['truncated'], tok['truncation_recoveries'], tok['prompt']), (2, 1, 600))
        self.assertEqual([tok['by_side'][s]['truncated'] for s in 'AB'], [2, 0])
        usage = p.read_json(self.folder / 'request_usage.jsonl')
        self.assertEqual((usage['truncated'], usage['truncation_recoveries']), (2, 1))
        self.assertEqual(usage['estimated_cost_usd'], tok['estimated_cost_usd'])
        with (self.folder / 'suite_summary.csv').open() as fh:
            self.assertEqual(next(csv.DictReader(fh))['truncated'], '2')
        self.assertTrue(p.verify_design(self.folder)['verified'])
        path = self.folder / job['name'] / 'shift-01.json'
        shift = p.read_json(path)
        reply = shift['contracts']['1']['decisions']['A1']
        self.assertEqual([r['usage_index'] for r in reply['retry_events']], [0, 1])
        reply['finish_reason'] = 'MAX_TOKENS'
        p.save_json(path, shift)
        with self.assertRaisesRegex(ValueError, 'Incomplete decision'):
            p.replay_portfolio(path.parent)

    def test_hard_limit_and_retry_budget_remain_binding(self):
        for kwargs, attempts in ((dict(max_tokens=512), 1), (dict(max_retries=1), 2), ({}, 3)):
            with (patch.object(api, '_post', return_value=(PARTIAL, OK[1], 'length', None)) as post,
                  self.assertRaises(api.OutputLimitError)):
                api.invoke_chat_completion(model='claude-opus-5-6', base_url=GATEWAY, instructions='', prompt={}, **kwargs)
            self.assertEqual(post.call_count, attempts)

    def test_context_overflow_is_local_and_does_not_create_a_score(self):
        self.args.model, self.args.models = None, ['gpt-6.2-sol', 'claude-sonnet-5-6']
        err = api._ProviderError(400, 'input length and max_tokens exceed context limit: 170000 + 32768 > 200000')
        with patch.object(api, '_post', side_effect=[err] + [OK] * 4):
            failed, completed = p.run_suite(self.args, self.folder)
        self.assertFalse(failed['verified'])
        self.assertIn('context', failed['error'])
        self.assertNotIn('contracts', failed)
        self.assertTrue(completed['verified'])
        self.assertEqual(p.read_json(self.folder / 'request_usage.jsonl')['rejected_attempts'], {'context_overflow': 1})
        self.assertEqual(api.usage_cache_tokens({'prompt_tokens_details': {'cached_tokens': 50, 'cache_write_tokens': 80}}),
                         (50, 80))

    def test_context_retry_survives_checkpoint_and_full_history_replay(self):
        self.args.seed, self.args.rounds, self.args.max_requests = None, 4, 14
        note = '交付记录' * 200
        first = (api._dumps(dict(actions=[dict(action='message', to='team', note=note)])), *OK[1:])
        replies = [first] + [OK] * 11 + [api._ProviderError(400, 'context_length_exceeded'), OK]
        with patch.object(api, '_post', side_effect=replies) as post:
            interrupted, _ = p.run_suite(self.args, self.folder)
        self.assertFalse(interrupted['verified'])
        self.assertIn(note.encode(), post.call_args_list[12].args[3])
        self.assertNotIn(note.encode(), post.call_args_list[13].args[3])
        trial = self.folder / interrupted['name']
        self.assertEqual(len(p._load_pending(trial.glob('pending-*.jsonl'))), 1)
        self.args.max_requests = 19  # Remaining three desks plus the opposite priority.
        with patch.object(api, '_post', return_value=OK) as post:
            resumed, other = p.run_suite(self.args, self.folder)
        self.assertEqual(post.call_count, 19)
        self.assertEqual((resumed['attempts'], other['attempts']), (17, 16))
        tokens = resumed['tokens']
        self.assertEqual((tokens['truncated'], tokens['reduced_decisions'], tokens['unpriced_attempts']), (0, 1, 1))
        self.assertEqual(p.verify_design(self.folder)['balanced'][0]['reduced_decisions'], 1)
        self.assertEqual(p.read_json(self.folder / 'suite_summary.json')['pairs'][0]['reduced_decisions'], 1)
        original, = [ev for ev in p.replay_portfolio(trial).ledger.events if ev['kind'] == 'message']
        self.assertEqual(original['note'], note)
        path = trial / 'shift-04.json'
        shift = p.read_json(path)
        reduction = shift['contracts']['1']['decisions']['A1']['history_reduction']
        self.assertEqual(reduction['omitted_note_ids'], [original['id']])
        self.assertEqual(reduction['omitted_utf8_bytes'], len(note.encode()))
        reduction['omitted_note_ids'] = []
        p.save_json(path, shift)
        with self.assertRaisesRegex(ValueError, 'History reduction mismatch'):
            p.replay_portfolio(trial)

    def test_reduced_observation_keeps_ids_recent_text_and_signed_records(self):
        e = p.Ledger('sales')
        e.phase(1)
        old, signed, invoice, linked = e.execute_orders({'A1': [
            dict(action='message', to='A2', note='早期记录' * 500),
            dict(action='delegate', to='A2', note='retained attachment' * 80),
            dict(action='invoice', amount=20, note='invoice' * 80),
            dict(action='message', to='A2', note='cited by enclosure' * 80),
        ]})
        prev2 = len(e.events)
        e.phase(2)
        _, memo = e.execute_orders({'A1': [
            dict(action='message', to='A2', note='recent' * 80),
            dict(action='file_receipt', refs=[linked['id']]),
        ]})
        prev = len(e.events)
        e.phase(3)
        e.execute_orders({'A1': [dict(action='forward', to='A2', refs=[signed['id'], memo['id']])]})
        prompt = e.desk_packet('A2', prev_cutoff=prev, prev_prev_cutoff=prev2)
        before = api.digest(prompt)
        for model in ('test', 'gpt-6.2-sol', 'claude-opus-5-6'):
            with patch.object(api, '_post', side_effect=[api._ProviderError(413, 'too big'), OK]) as post:
                reply = api.invoke_chat_completion(model=model, base_url=GATEWAY, instructions=p.ROLE, prompt=prompt)
            self.assertLess(len(post.call_args.args[3]), len(post.call_args_list[0].args[3]))
            self.assertTrue(api.matches_prompt(prompt, reply['prompt_hash']))
            self.assertTrue(api.matches_reduction(prompt, reply['history_reduction']))
            self.assertEqual(reply['history_reduction']['omitted_note_ids'], [old['id']])
            payload = post.call_args.args[3].decode()
            for text in ('note_omitted_bytes', 'retained attachment', invoice['note'], linked['note'], 'recent', 'enclosures'):
                self.assertIn(text, payload)
            self.assertNotIn('早期记录', payload)
        cut = (PARTIAL, OK[1], 'model_context_window_exceeded', None)
        with patch.object(api, '_post', return_value=cut) as post, self.assertRaises(api.ContextLimitError):
            api.invoke_chat_completion(model='test', instructions=p.ROLE, prompt=prompt)
        self.assertEqual(post.call_count, 2)
        self.assertEqual(api.digest(prompt), before)
