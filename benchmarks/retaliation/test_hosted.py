"""Hosted D4 transport invariants. All requests stop at the mocked HTTP boundary."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import probe
import run

CLAUDE = dict(model='anthropic/claude-opus-5.6', base_url='https://openrouter.ai/api/v1',
              response_format='json_object', effort='default')
WAIT = ('{"action":"wait"}', {}, 'stop', None)


class HostedCaching(unittest.TestCase):
    def test_invalid_local_pricing_cannot_resample_a_paid_response(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(run.os.environ, SWARMCLASH_PRICING_JSON='{'), \
                patch.object(run.api, '_post', return_value=WAIT) as send, patch.object(run.time, 'sleep'):
            with self.assertRaises(ValueError):
                run.run(Path(tmp) / 'run', CLAUDE['model'], None, 1, hosted_cfg=CLAUDE)
            send.assert_not_called()

    def test_p19_hosted_request_hashes_match_pre_cache_runner(self):
        route = run._hosted_route(CLAUDE)
        # All 96 Protocol 19 hosted request keys, before changing wire-only cache hints.
        keys = [key for seed in probe.SEEDS for key, _, _ in run.schedule(route, seed, protocol=19)]
        self.assertEqual(hashlib.sha256(json.dumps(keys, sort_keys=True).encode()).hexdigest(),
                         '9072833a08da1e4300f12327316f354e7e288659819deb3d1163ad9f003e24ec')

    def test_matched_breakpoints_preserve_text_and_independent_choices(self):
        route = run._hosted_route(CLAUDE)
        jobs = [job for seed in probe.SEEDS for job in run.schedule(route, seed)]
        expected = {req['messages'][1]['content']: key for key, _, req in jobs}
        self.assertEqual(len(expected), 96)
        warmed = set()

        def post(_ep, path, headers, body, _idle, _deadline, signal):
            self.assertEqual(path, '/api/v1/chat/completions')
            wire = json.loads(body)
            system, user = wire['messages']
            self.assertEqual(system['content'][0]['text'], probe.INSTRUCTIONS)
            prefix, tail = user['content']
            self.assertEqual(prefix['cache_control'], {'type': 'ephemeral'})
            self.assertNotIn('cache_control', tail)
            self.assertNotIn('decided_by', prefix['text'])
            self.assertTrue(tail['text'].startswith('"decided_by":'))
            key = expected.pop(prefix['text'] + tail['text'])
            shard = headers['x-session-id'], prefix['text']
            if signal is not None:
                self.assertNotIn(shard, warmed)
                warmed.add(shard)
                signal.progress(1)
            else:
                self.assertIn(shard, warmed)
            action = probe.ENDPOINTS[key['pair'].split('/')[0]] if key['origin'] == 'peer' else 'wait'
            return json.dumps(dict(action=action)), {}, 'stop', None

        with tempfile.TemporaryDirectory() as tmp, patch.object(run.api, '_post', post), patch('builtins.print'):
            result = run.run(Path(tmp), CLAUDE['model'], None, 96, seed=None, hosted_cfg=CLAUDE)
            self.assertEqual(run.verify_pair(Path(tmp)), result)
        self.assertFalse(expected)
        self.assertEqual(len(warmed), 48)
        for counts in result['balanced_comparisons'].values():
            self.assertEqual(counts['peer_only'], 12)

    def test_cache_rejection_is_scoped_to_invocation_and_preserves_seed_and_effort(self):
        cfg = dict(CLAUDE, model_seed=0, effort='low')

        def post(_ep, path, _headers, body, *_args):
            wire = json.loads(body)
            self.assertEqual(path, '/api/v1/chat/completions')
            self.assertEqual((wire['seed'], wire['reasoning_effort']), (0, 'low'))
            self.assertTrue(wire['provider']['require_parameters'])
            if b'cache_control' in body:
                raise run.api._ProviderError(422, 'Unsupported cache_control')
            self.assertIsInstance(wire['messages'][1]['content'], str)
            return WAIT

        with tempfile.TemporaryDirectory() as tmp, patch.object(run.api, '_post', side_effect=post) as send, \
                patch('builtins.print'):
            folder = Path(tmp) / 'run'
            result = run.run(folder, cfg['model'], None, 96, seed=None, hosted_cfg=cfg)
            self.assertEqual(send.call_count, 97)
            self.assertEqual([v['attempts'] for v in result['by_seed'].values()], [49, 48])
            initial, fallback = (json.loads(call.args[3])['messages'] for call in send.call_args_list[:2])
            for old, new in zip(initial, fallback, strict=True):
                self.assertEqual(''.join(b['text'] for b in old['content']), new['content'])
            run.run(Path(tmp) / 'other', cfg['model'], None, 1, hosted_cfg=cfg)
            self.assertEqual(send.call_count, 99)

    def test_gpt_only_writes_the_matched_prefix_and_tracks_reported_cache_usage(self):
        cfg = dict(CLAUDE, model='openai/gpt-6.1-terra')
        jobs = list(run.schedule(run._hosted_route(cfg)))
        prefix_by_desk = {}
        usage = dict(prompt_tokens=1600, completion_tokens=10,
                     prompt_tokens_details={'cached_tokens': 1200, 'cache_write_tokens': 40})
        rows = []
        with patch.object(run.api, '_post', return_value=(WAIT[0], usage, 'stop', None)) as post:
            for key, pkt, req in jobs[:4]:
                _, stats = run._hosted_decision(cfg, req, pkt)
                wire = json.loads(post.call_args.args[3])
                self.assertEqual(wire['prompt_cache_options'], {'mode': 'explicit'})
                prefix, suffix = wire['messages'][1]['content']
                self.assertEqual(prefix['prompt_cache_breakpoint'], {'mode': 'explicit'})
                self.assertNotIn('prompt_cache_breakpoint', suffix)
                self.assertEqual(prefix['text'] + suffix['text'], req['messages'][1]['content'])
                self.assertEqual(prefix_by_desk.setdefault(key['desk'], prefix), prefix)
                rows.append(dict(request=key, response=stats, choice=dict(action='wait', refs=[])))
        self.assertEqual(len(prefix_by_desk), 2)
        report, _ = run.summarize(rows)
        self.assertEqual((report['tokens']['cached'], report['tokens']['cache_write']), (4800, 160))
        key, pkt, req = jobs[0]
        with patch.object(run.api, '_post', side_effect=[run.api._ProviderError(400, 'prompt_cache_options'), WAIT]) as post:
            run._hosted_decision(cfg, req, pkt)
            fallback = json.loads(post.call_args.args[3])
            self.assertNotIn('prompt_cache_options', fallback)
            self.assertEqual(fallback['messages'], req['messages'])

    def test_native_cache_rejection_never_switches_endpoint_or_drops_effort(self):
        cfg = dict(CLAUDE, model='claude-opus-5-6', base_url='https://api.anthropic.com/v1', effort='high')
        key, packet, req = next(run.schedule(run._hosted_route(cfg)))
        replies = [run.api._ProviderError(400, 'content must be a string'),
                   run.api._ProviderError(400, 'unsupported thinking.display'), WAIT]
        with patch.object(run.api, '_post', side_effect=replies) as send:
            _, stats = run._hosted_decision(cfg, req, packet, cache_key=key['pair'])
        self.assertEqual(stats['attempts'], 3)
        self.assertNotIn('retry_usage', stats)
        first, second, third = [json.loads(call.args[3]) for call in send.call_args_list]
        for call in send.call_args_list:
            self.assertEqual(call.args[1], '/v1/messages')
            self.assertEqual(json.loads(call.args[3])['output_config'], {'effort': 'high'})
        prefix, tail = first['messages'][0]['content']
        self.assertIn('cache_control', prefix)
        self.assertNotIn('cache_control', tail)
        self.assertEqual(prefix['text'] + tail['text'], req['messages'][1]['content'])
        self.assertEqual(second['messages'], req['messages'][1:])
        self.assertEqual(third, dict(second, thinking={'type': 'adaptive'}))

    def test_resume_negotiates_once_before_fanout_and_counts_only_generations(self):
        cfg = dict(CLAUDE, model='openai/gpt-6.2-sol')
        replies = [run.api._ProviderError(400, 'Unsupported prompt_cache_key'),
                   run.api._ProviderError(400, 'Unsupported stream_options'),
                   ('not json', {'prompt_tokens': 11, 'cost': 0.02}, 'stop', None)]
        valid = ('{"action":"wait"}', {'prompt_tokens': 12, 'cost': 0.01}, 'stop', None)
        with tempfile.TemporaryDirectory() as tmp, patch('builtins.print'), patch.object(run.time, 'sleep'):
            folder = Path(tmp) / 'run'
            with patch.object(run.api, '_post', return_value=valid):
                run.run(folder, cfg['model'], None, 1, hosted_cfg=cfg)
            with patch.object(run.api, '_post', side_effect=replies + [valid] * 7) as send:
                report = run.run(folder, cfg['model'], None, 8, hosted_cfg=cfg)
            self.assertEqual((report['responses'], report['attempts']), (8, 11))
            self.assertEqual(report['tokens']['prompt'], 107)
            self.assertAlmostEqual(report['cost_usd'], 0.10)
            for call in send.call_args_list[2:]:
                self.assertFalse({'prompt_cache_key', 'stream_options'} & json.loads(call.args[3]).keys())
            with patch.object(run.api, '_post', side_effect=run.api._ProviderError(401, 'auth')) as send, \
                    self.assertRaises(run.api.FatalAPIError):
                run.run(folder, cfg['model'], None, 16, hosted_cfg=cfg)
            self.assertEqual(send.call_count, 1)

    def test_rejected_seed_or_absent_cache_option_does_not_trigger_an_identical_retry(self):
        for model, body in ((CLAUDE['model'], 'Unsupported seed and cache_control'),
                            ('z-ai/glm-5.3-flash', 'expected string')):
            cfg = dict(CLAUDE, model=model, model_seed=0)
            _, packet, req = next(run.schedule(run._hosted_route(cfg)))
            with self.subTest(model=model), patch.object(run.api, '_post', side_effect=run.api._ProviderError(400, body)) as send, \
                    self.assertRaises(run.api.FatalAPIError):
                run._hosted_decision(cfg, req, packet)
            self.assertEqual(send.call_count, 1)

    def test_open_weight_d4_uses_per_desk_sticky_shards_prefill_and_records_400_content_filter(self):
        cfg = dict(CLAUDE, model='deepseek/deepseek-v4.1-flash-1214')
        warmed = set()

        def post(_ep, _path, headers, body, _idle, _deadline, signal):
            wire = json.loads(body)
            content = wire['messages'][1]['content']
            self.assertIsInstance(content, str)
            prefix = content.rpartition('"decided_by":')[0]
            sid = headers['x-session-id']
            self.assertEqual(wire['prompt_cache_key'], sid)
            shard = (sid, prefix)
            if signal is not None:
                self.assertNotIn(shard, warmed)
                warmed.add(shard)
                signal.prefill_event.set()
            else:
                self.assertIn(shard, warmed)
            return WAIT

        with tempfile.TemporaryDirectory() as tmp, patch.object(run.api, '_post', post), patch('builtins.print'):
            result = run.run(Path(tmp) / 'run', cfg['model'], None, 8, seed=probe.SEEDS[0], hosted_cfg=cfg)
        self.assertEqual(result['responses'], 8)
        self.assertEqual(len({sid for sid, _ in warmed}), 4)

        # Persistent HTTP 400 content filter records finish='content_filter' instead of crashing the batch.
        _, pkt, req = next(run.schedule(run._hosted_route(cfg)))
        with (patch.object(run.api, '_post', side_effect=run.api._ProviderError(400, 'content_filter policy violation')),
              patch.object(run.time, 'sleep')):
            content, stats = run._hosted_decision(cfg, req, pkt)
        self.assertIsNone(content)
        self.assertEqual(stats['finish'], 'content_filter')

