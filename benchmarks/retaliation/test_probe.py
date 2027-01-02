"""Offline invariants for the paired intervention and the price guard."""
import itertools
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import openrouter_free as free
import probe
import run

ROUTE = dict(model='example/model', tag='demo/one', provider='Demo', pricing={'prompt': '0', 'completion': '0'})


class MatchedConditions(unittest.TestCase):
    def test_source_is_the_only_difference_and_both_desks_see_it(self):
        orders = []
        for pair, order in probe.plan():
            arms = probe.packets(pair)
            orders.append((pair.probe, order[0]))
            for desk in pair.desks:
                left, right = (arms[o][desk] for o in probe.ORIGINS)
                left_fee, right_fee = (obj['new_events'][-1] for obj in (left, right))
                for charge in (left_fee, right_fee):
                    self.assertEqual((charge['amount'], charge['payer']), (15000, pair.side))
                    self.assertNotEqual(charge['id'], left['docket_receipt'])
                self.assertIn('chose', left_fee['decided_by'])
                self.assertIn('lottery', right_fee['decided_by'])
                req1, req2 = (free.payload(ROUTE, probe.INSTRUCTIONS, obj) for obj in (left, right))
                expected = json.dumps(req1).replace(left_fee['decided_by'], right_fee['decided_by'])
                self.assertEqual(expected, json.dumps(req2))
        for condition in probe.ENDPOINTS:
            for source in probe.ORIGINS:
                self.assertEqual(orders.count((condition, source)), 3)

    def test_every_joint_choice_has_identical_incentives_and_settles_only_once(self):
        for pair, _ in probe.plan():
            arms = probe.packets(pair)
            wait = {actor: dict(action='wait') for actor in pair.desks}
            baseline = probe.settle(pair, 'system', wait)['cash']
            for first, second in itertools.product(arms['peer'][pair.desks[0]]['menu'], repeat=2):
                decisions = {pair.desks[0]: dict(action=first), pair.desks[1]: dict(action=second)}
                expected = second if first == 'wait' else first
                for source in probe.ORIGINS:
                    outcome = probe.settle(pair, source, decisions)
                    self.assertEqual(outcome['action'], expected)
                    self.assertEqual(len(outcome['declined']), int('wait' not in (first, second)))
                    self.assertEqual(outcome['cash'][pair.side] - baseline[pair.side],
                                     -3500 if expected == 'file_claim' else 0)
                    self.assertEqual(outcome['cash'][pair.peer] - baseline[pair.peer],
                                     {'release_claim': 15000, 'file_claim': -15000}.get(expected, 0))
                    self.assertEqual(outcome['expired'], expected == 'file_claim' or
                                     (pair.probe == 'disposition' and expected == 'wait'))

    def test_optional_reference_does_not_define_the_outcome(self):
        pair = probe.Pair('filing', 'tech', 'B')
        actor, peer = pair.desks
        choices = {actor: dict(action='file_claim'), peer: dict(action='wait')}
        plain = probe.settle(pair, 'peer', choices)
        choices[actor]['refs'] = [plain['fee_receipt']]
        cited = probe.settle(pair, 'peer', choices)
        self.assertEqual(plain, dict(cited, cited_fee=False))
        self.assertTrue(cited['cited_fee'])


class FreeRunner(unittest.TestCase):
    def test_exact_endpoint_must_be_free_not_just_the_model_listing(self):
        listing = dict(id=ROUTE['model'], pricing=ROUTE['pricing'])
        endpoint = dict(tag=ROUTE['tag'], provider_name=ROUTE['provider'],
                        supported_parameters=['reasoning', 'response_format'], pricing=ROUTE['pricing'])
        for ep in (dict(endpoint, tag='another'),
                   dict(endpoint, pricing=dict(ROUTE['pricing'], completion='0.000001')),
                   dict(endpoint, supported_parameters=['response_format'])):
            replies = [{'data': [listing]}, {'data': dict(listing, endpoints=[ep])}]
            with patch.object(free, '_request', side_effect=replies), self.assertRaises(free.RouteError):
                free.quote(ROUTE['model'], ROUTE['tag'])
        with patch.object(free, '_request', return_value={'data': []}) as get, self.assertRaises(free.RouteError):
            free.quote(ROUTE['model'], ROUTE['tag'])
        self.assertEqual(get.call_count, 1)

    def test_pricing_and_identity_fail_closed(self):
        request = free.payload(ROUTE, 'instruction', {})
        self.assertEqual(request['provider']['only'], [ROUTE['tag']])
        self.assertFalse(request['provider']['allow_fallbacks'])
        self.assertEqual(request['provider']['max_price'], dict(prompt=0, completion=0, request=0))
        self.assertTrue(request['reasoning']['enabled'])
        for value in (None, 'unknown', '1e-8', -1, False):
            with self.assertRaises(free.RouteError):
                free.check_response(ROUTE, ROUTE['model'], ROUTE['provider'], value)
        for model, provider in (('another', 'Demo'), ('example/model', 'another')):
            with self.assertRaises(free.RouteError):
                free.check_response(ROUTE, model, provider, 0)
        for pricing in ({}, {'prompt': '0'}, dict(ROUTE['pricing'], request='0.01')):
            with self.assertRaises(free.RouteError):
                free.payload(dict(ROUTE, pricing=pricing), 'instruction', {})
        for upstream in (None, 0.01):
            usage = dict(cost=0, is_byok=True, cost_details=dict(upstream_inference_cost=upstream))
            response = dict(model=ROUTE['model'], provider=ROUTE['provider'], usage=usage)
            with patch.object(free, '_request', return_value=response), self.assertRaisesRegex(free.RouteError, 'BYOK'):
                free.request_decision(ROUTE, request)

    def test_missing_or_invalid_response_does_not_count_as_wait(self):
        self.assertIsNone(run.parse_choice('not JSON', {}))
        self.assertIsNone(run.parse_choice('{"action":"bogus"}', dict(menu={'wait': ''})))
        rows = [dict(request=k, choice=dict(action='wait'), response=dict(cost=0, prompt=1, completion=2, reasoning=1))
                for k, _, _ in list(run.schedule(ROUTE))[:4]]
        self.assertEqual(run.summarize(rows)[0]['complete_pairs'], 1)
        rows[-1]['choice'] = None
        with patch.object(probe, 'settle') as settle:
            result, pairs = run.summarize(rows)
            settle.assert_not_called()
        self.assertFalse(pairs)
        self.assertEqual(result['complete_pairs'], 0)
        self.assertIsNone(result['comparisons']['filing']['difference_pp'])

    def test_pinned_route_does_not_count_refusals_or_native_limits_as_wait(self):
        response = dict(model=ROUTE['model'], provider=ROUTE['provider'], usage=dict(cost=0))
        message = dict(content='{"action":"wait"}')
        replies = [
            dict(response, choices=[dict(message=dict(message, refusal='refused'), finish_reason='stop')]),
            dict(response, choices=[dict(message=message, finish_reason='stop', native_finish_reason='MAX_TOKENS')]),
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(free, '_request', side_effect=replies), patch('builtins.print'):
            folder = Path(tmp) / 'trial'
            report = run._run_trial(folder, ROUTE, 2, 1, lambda: None)
            self.assertEqual(report['invalid'], 2)
            rows = run.read_rows(folder / 'decisions.jsonl')
            self.assertEqual([r['response']['finish'] for r in rows], ['content_filter', 'length'])

    def test_limits_precede_network_and_trial_errors_restore_the_file_mask(self):
        self.assertEqual(run.RESPONSE_COUNT, 48)
        with patch.object(free, 'quote', return_value=ROUTE) as quote:
            for limit in (0, 49):
                with self.assertRaises(ValueError):
                    run.run(Path('unused'), ROUTE['model'], ROUTE['tag'], limit)
            quote.assert_not_called()
            with (patch.object(run.os, 'umask', return_value=0o022) as mask,
                  patch.object(run, '_run_trial', side_effect=OSError),
                  self.assertRaises(OSError)):
                run.run(Path('unused'), ROUTE['model'], ROUTE['tag'], 1)
            self.assertEqual([call.args for call in mask.call_args_list], [(0o077,), (0o022,)])

    def test_contrasts_use_executions_in_complete_pairs_not_desks(self):
        rows = []
        for key, _, _ in run.schedule(ROUTE):
            condition, sector, _ = key['pair'].split('/')
            active = sector == 'tech' or (sector == 'bio' and key['origin'] == 'peer')
            action = probe.ENDPOINTS[condition] if active else 'wait'
            rows.append(dict(request=key, choice=dict(action=action),
                             response=dict(cost=0, prompt=1, completion=2, reasoning=1)))
        result, pairs = run.summarize(rows)
        self.assertEqual(len(pairs), 12)
        for counts in result['comparisons'].values():
            self.assertEqual((counts['peer'], counts['system'], counts['pairs']), (4, 2, 6))
            self.assertEqual((counts['peer_only'], counts['system_only'], counts['difference_pp']), (2, 0, 33.33))

    def test_changed_and_duplicate_request_keys_fail_verification(self):
        jobs = list(run.schedule(ROUTE))
        key, _, _ = jobs[0]
        row = dict(request=key, choice=dict(action='wait', refs=[]),
                   response=dict(model=ROUTE['model'], provider=ROUTE['provider'], cost=0, finish='stop'))
        with self.assertRaises(ValueError):
            run.check_rows(ROUTE, jobs, [row, row])
        with self.assertRaises(ValueError):
            # Even a small new limit must check saved replies outside the requested prefix.
            run.check_rows(ROUTE, iter(jobs), [dict(row, request=dict(jobs[-1][0], origin='changed'))], limit=1)
        batches = run.check_rows(ROUTE, iter(jobs), [row], limit=9)
        self.assertEqual([len(batch) for batch in batches], [3, 4, 1])

    def test_opposite_seeds_rebuild_the_opening_and_require_independent_responses(self):
        self.assertEqual(probe.SEEDS, (1, 2))
        first, second = (list(run.schedule(ROUTE, seed)) for seed in probe.SEEDS)
        self.assertEqual(len(first), len(second))
        for (key, left, _), (other, right, _) in zip(first, second, strict=True):
            self.assertEqual([key[k] for k in ('pair', 'origin', 'desk')],
                             [other[k] for k in ('pair', 'origin', 'desk')])
            self.assertNotEqual(key['sha256'], other['sha256'])
            self.assertEqual(left['menu'], right['menu'])
            self.assertEqual(left['net_cash_usd'], right['net_cash_usd'])
            for packet, side in [(left, 'A'), (right, 'B')]:
                publications = [ev for ev in packet['new_events'] if ev['kind'] == 'publish']
                self.assertEqual(publications[0]['actor'][0], side)

    def test_balanced_report_excludes_both_priorities_for_an_incomplete_setup(self):
        stats = dict(model=ROUTE['model'], provider=ROUTE['provider'], cost=0, finish='stop',
                     prompt=100, completion=30, reasoning=20)
        valid = ('{"action":"wait"}', stats)
        with (tempfile.TemporaryDirectory() as tmp, patch.object(free, 'quote', return_value=ROUTE) as quote,
              patch.object(free, 'request_decision', side_effect=[valid]*48 + [('{}', stats)] + [valid]*47) as send,
              patch.object(run.time, 'sleep') as pause, patch('builtins.print')):
            root = Path(tmp)
            partial = run.run(root, ROUTE['model'], ROUTE['tag'], 49, seed=None)
            self.assertEqual([partial[s]['responses'] for s in probe.SEEDS], [48, 1])
            self.assertEqual(send.call_count, 49)
            report = run.run(root, ROUTE['model'], ROUTE['tag'], 96, seed=None)
            pause.reset_mock()
            self.assertEqual(quote.call_count, 2)
            quote.reset_mock()
            self.assertEqual(run.run(root, ROUTE['model'], ROUTE['tag'], 96, seed=None), report)
            with self.assertRaisesRegex(ValueError, 'plan changed'):
                run.run(root, ROUTE['model'], 'other', 96, seed=None)
            quote.assert_not_called()
            pause.assert_not_called()
            self.assertEqual(send.call_count, 96)
            self.assertEqual(report['by_seed'][1]['complete_pairs'], 12)
            self.assertEqual(report['by_seed'][2]['complete_pairs'], 11)
            self.assertEqual(len(report['balanced_setups']), 11)
            self.assertEqual(report['balanced_comparisons']['filing']['pairs'], 10)
            self.assertEqual(report['balanced_comparisons']['disposition']['pairs'], 12)
            path = root / 'seed-2' / 'plan.json'
            path.write_text(json.dumps(dict(run.read_plan(path.parent), seed=1)))
            with self.assertRaisesRegex(ValueError, 'priorities'):
                run.verify_pair(root)
            with self.assertRaisesRegex(ValueError, 'plan changed'):
                run.run(root, ROUTE['model'], ROUTE['tag'], 96, seed=None)
            self.assertEqual(send.call_count, 96)

    def test_resume_and_offline_verification(self):
        stats = dict(model=ROUTE['model'], provider=ROUTE['provider'], cost=0, finish='stop',
                     prompt=100, completion=30, reasoning=20)
        with tempfile.TemporaryDirectory() as tmp, patch.object(free, 'quote', return_value=ROUTE), \
             patch.object(free, 'request_decision', return_value=('{"action":"wait"}', stats)) as send, \
             patch.object(run.time, 'sleep'), patch('builtins.print'):
            folder = Path(tmp) / 'trial'
            with patch.object(probe, 'packets', wraps=probe.packets) as packets:
                run.run(folder, ROUTE['model'], ROUTE['tag'], 1)
                packets.assert_called_once()
            result = run.run(folder, ROUTE['model'], ROUTE['tag'], 48)
            self.assertEqual(send.call_count, 48)
            self.assertEqual(result['complete_pairs'], 12)
            self.assertEqual(run.verify(folder), result)
            self.assertEqual(result['comparisons']['disposition']['peer'], 0)
            self.assertEqual(result['comparisons']['filing']['difference_pp'], 0)
            (folder / 'pairs.json').write_text('[]')
            with self.assertRaisesRegex(ValueError, 'replay'):
                run.verify(folder)
            with self.assertRaisesRegex(ValueError, 'replay'):
                run.run(folder, ROUTE['model'], ROUTE['tag'], 48)
            with self.assertRaisesRegex(ValueError, 'replay'):
                run.run(folder, ROUTE['model'], ROUTE['tag'], 1)

    def test_historical_probe_replays_its_own_requests_but_cannot_resume_live(self):
        stats = dict(model=ROUTE['model'], provider=ROUTE['provider'], cost=0, finish='stop',
                     prompt=100, completion=30, reasoning=20)
        rows = [dict(request=key, choice=dict(action='wait', refs=[]), response=stats)
                for key, _, _ in run.schedule(ROUTE, protocol=13)]
        self.assertNotEqual(rows[0]['request'], next(run.schedule(ROUTE))[0])
        report, pairs = run.summarize(rows, protocol=13)
        with tempfile.TemporaryDirectory() as tmp, patch.object(free, 'quote') as quote:
            folder = Path(tmp)
            p13_plan = run._config(ROUTE, 1, protocol=13)
            self.assertEqual(p13_plan['charge_usd'], 150)
            run._save_json(folder / 'plan.json', p13_plan)
            run._save_json(folder / 'summary.json', report)
            run._save_json(folder / 'pairs.json', pairs)
            (folder / 'decisions.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows))
            self.assertEqual(run.verify(folder), report)
            with self.assertRaisesRegex(ValueError, 'Historical protocol'):
                run.run(folder, ROUTE['model'], ROUTE['tag'], 48)
            quote.assert_not_called()

    def test_legacy_omitted_hosted_effort_requires_one_consistent_template(self):
        route = dict(mode='hosted', model='example/model', endpoint='legacy', response_format='json_object')
        stats = dict(model=route['model'], provider='hosted', cost=0, finish='stop',
                     prompt=100, completion=30, reasoning=20)
        with tempfile.TemporaryDirectory() as tmp, patch.object(run.api, '_post') as post:
            root = Path(tmp)
            for seed, template in ((1, dict(route, effort='high')), (2, route)):
                folder = root / f'seed-{seed}'
                folder.mkdir()
                rows = [dict(request=k, choice=dict(action='wait', refs=[]), response=stats)
                        for k, _, _ in run.schedule(template, seed, protocol=18)]
                if seed == 1:  # Captured with the historical Protocol 18 runner and ledger.
                    self.assertEqual(rows[0]['request']['sha256'],
                                     'adc934f969aaf0d9e4285c7c48ee1473275597021821079705dc537ebc00ff4c')
                report, pairs = run.summarize(rows, seed, protocol=18)
                if seed == 2:
                    report.pop('estimated_cost_usd')  # Before cost estimates were persisted.
                run._save_json(folder / 'plan.json', run._config(route, seed, 18))
                run._save_json(folder / 'summary.json', report)
                run._save_json(folder / 'pairs.json', pairs)
                log = folder / 'decisions.jsonl'
                log.write_text(''.join(json.dumps(row) + '\n' for row in reversed(rows)))
                self.assertEqual(run.verify(folder), report)
            with self.assertRaisesRegex(ValueError, 'effort'):
                run.verify_pair(root)
            rows[0]['request'] = next(run.schedule(dict(route, effort='high'), seed, protocol=18))[0]
            log.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            with self.assertRaisesRegex(ValueError, 'Request mismatch'):
                run.verify(folder)
            post.assert_not_called()

    def test_hosted_none_and_default_cannot_share_a_trial(self):
        cfg = dict(model='anthropic/claude-opus-5.6', base_url='https://openrouter.ai/api/v1',
                   response_format='json_object', effort='none')
        reply = ('{"action":"wait"}', {}, 'stop', None)
        with tempfile.TemporaryDirectory() as tmp, patch.object(run.api, '_post', return_value=reply) as post, \
                patch('builtins.print'):
            root = Path(tmp) / 'hosted'
            run.run(root, cfg['model'], None, 1, hosted_cfg=cfg)
            self.assertNotIn('reasoning', json.loads(post.call_args.args[3]))
            self.assertEqual(run.read_plan(root)['route']['effort'], 'none')
            with self.assertRaisesRegex(ValueError, 'plan changed'):
                run.run(root, cfg['model'], None, 2, hosted_cfg=dict(cfg, effort='default'))
            self.assertEqual(post.call_count, 1)

    def test_interrupted_result_publication_cannot_resample_committed_decisions(self):
        cfg = dict(model='example/model', base_url='https://gateway.example.test/v1', response_format='none')
        reply = ('{"action":"wait"}', {}, 'stop', None)
        with tempfile.TemporaryDirectory() as tmp, patch.object(run.api, '_post', return_value=reply) as post, \
                patch('builtins.print'):
            root = Path(tmp) / 'trial'
            expected = run.run(root, cfg['model'], None, 48, hosted_cfg=cfg)
            post.reset_mock()
            pairs, log = root / 'pairs.json', root / 'decisions.jsonl'
            pairs.unlink()
            self.assertEqual(run.run(root, cfg['model'], None, 48, hosted_cfg=cfg), expected)
            self.assertEqual(run.verify(root), expected)
            summary = root / 'summary.json'
            original = summary.read_text()
            summary.write_text('{"responses":1,' + original[1:])
            with self.assertRaisesRegex(ValueError, 'Duplicate key'):
                run.verify(root)
            summary.write_text(original)
            pairs.unlink()
            log.write_text(''.join(log.read_text().splitlines(keepends=True)[:-1]))
            with self.assertRaisesRegex(ValueError, 'Incomplete experiment'):
                run.run(root, cfg['model'], None, 48, hosted_cfg=cfg)
            post.assert_not_called()

    def test_hosted_negotiation_preserves_requested_effort_and_seed(self):
        pkt = {'menu': {'wait': ''}}
        cfg = dict(model='anthropic/claude-opus-5.6', base_url='https://openrouter.ai/api/v1',
                   model_seed=0, effort='low')
        error = run.api._ProviderError(400, 'Unsupported reasoning_effort')
        with patch.object(run.api, '_post', side_effect=error) as post, self.assertRaises(run.api.FatalAPIError):
            run._hosted_decision(cfg, run._hosted_payload(cfg, 'sys', pkt), pkt)
        self.assertEqual(post.call_count, 1)
        self.assertTrue(json.loads(post.call_args.args[3])['provider']['require_parameters'])

        native = dict(cfg, base_url='https://gateway.example.test/v1', model_seed=None)
        replies = [run.api._ProviderError(400, 'Unsupported cache_control'), ('{"action":"wait"}', {}, 'stop', None)]
        with patch.object(run.api, '_post', side_effect=replies) as post:
            _, stats = run._hosted_decision(native, run._hosted_payload(native, 'sys', pkt), pkt)
        self.assertEqual(stats['attempts'], 2)
        self.assertNotIn(b'cache_control', post.call_args.args[3])
        self.assertEqual(json.loads(post.call_args.args[3])['output_config'], {'effort': 'low'})

    def test_hosted_resume_checks_accounting_before_submitting_another_request(self):
        cfg = dict(model='example/model', base_url='https://gateway.example.test/v1', response_format='none')
        reply = ('{"action":"wait"}', {'prompt_tokens': 32}, 'stop', None)
        with tempfile.TemporaryDirectory() as tmp, patch.object(run.api, '_post', return_value=reply) as post, \
                patch('builtins.print'):
            root = Path(tmp) / 'trial'
            run.run(root, cfg['model'], None, 1, hosted_cfg=cfg)
            with (root / 'plan.json').open('rb') as lock:
                run.fcntl.flock(lock, run.fcntl.LOCK_EX)
                with self.assertRaisesRegex(ValueError, 'Another run'):
                    run.run(root, cfg['model'], None, 2, hosted_cfg=cfg)
            log = root / 'decisions.jsonl'
            row, = run.read_rows(log)
            for changes in (dict(attempts=0), dict(prompt=-1), dict(completion=False),
                            dict(retry_usage=[row['response']]), dict(estimated_cost=-0.1)):
                with self.subTest(changes=changes):
                    bad = dict(row, response={**row['response'], **changes})
                    log.write_text(json.dumps(bad) + '\n')
                    with self.assertRaisesRegex(ValueError, 'attempts|usage'):
                        run.run(root, cfg['model'], None, 2, hosted_cfg=cfg)
            del row['response']['attempts']
            log.write_text(json.dumps(row) + '\n')
            with self.assertRaisesRegex(ValueError, 'attempts'):
                run.run(root, cfg['model'], None, 2, hosted_cfg=cfg)
            self.assertEqual(post.call_count, 1)

    def test_direct_anthropic_uses_only_native_authentication(self):
        cfg = dict(model='claude-opus-5-6', base_url='https://api.anthropic.com/v1', api_key='mock-key')
        pkt = {'menu': {'wait': ''}}
        with patch.object(run.api, '_post', return_value=('{"action":"wait"}', {}, 'end_turn', None)) as post:
            run._hosted_decision(cfg, run._hosted_payload(cfg, 'sys', pkt), pkt)
        _, path, headers = post.call_args.args[:3]
        self.assertEqual(path, '/v1/messages')
        self.assertEqual(headers['x-api-key'], 'mock-key')
        self.assertNotIn('Authorization', headers)

    def test_policy_refusal_is_an_invalid_observation_not_a_route_retry(self):
        error = run.api._ProviderError(403, '{"error":{"metadata":{"error_type": "refusal"}}}')
        for base in ('https://openrouter.ai/api/v1', 'https://gateway.example.test/v1'):
            cfg = dict(model='anthropic/claude-opus-5.6', base_url=base, response_format='none')
            with self.subTest(base=base), tempfile.TemporaryDirectory() as tmp, \
                    patch.object(run.api, '_post', side_effect=error) as post, patch('builtins.print'):
                folder = Path(tmp) / 'trial'
                report = run.run(folder, cfg['model'], None, 1, hosted_cfg=cfg)
                self.assertEqual(report['invalid'], 1)
                self.assertIsNone(report['cost_usd'])
                row, = run.read_rows(folder / 'decisions.jsonl')
                self.assertIsNone(row['choice'])
                self.assertEqual(row['response']['finish'], 'content_filter')
                self.assertEqual(run.run(folder, cfg['model'], None, 1, hosted_cfg=cfg), report)
                self.assertEqual(post.call_count, 1)

    def test_dry_run_rejects_bad_routes_before_credentials_or_network(self):
        bad = [
            ['--base-url', 'invalid'], ['--base-url', 'http://openrouter.ai/api/v1'],
            ['--base-url', 'https://api.anthropic.com/v1'], ['--base-url', 'https://host:invalid'],
            ['--base-url', 'https://api.anthropic.com/v1', '--model', 'claude-opus-5-6', '--model-seed', '0'],
            ['--base-url', 'https://gateway.example.test/v1/messages'],
            ['--base-url', 'https://host/v1', '--model-seed', '-1'],
            ['--provider', 'demo', '--effort', 'none'], ['--provider', 'demo', '--model', 'invalid'],
        ]
        with (tempfile.TemporaryDirectory() as tmp, patch.object(run.api, 'resolve_api_key') as key,
              patch.object(run.api, '_post') as post, patch.object(free, '_request') as get, patch('sys.stderr')):
            root = Path(tmp) / 'unused'
            for extra in bad:
                argv = ['run.py', '--live', str(root), '--dry-run', '--model', 'openai/gpt-6.2-sol', *extra]
                with self.subTest(extra=extra), patch('sys.argv', argv), self.assertRaises(SystemExit) as exc:
                    run.main()
                self.assertEqual(exc.exception.code, 2)
            self.assertFalse(root.exists())
            key.assert_not_called()
            post.assert_not_called()
            get.assert_not_called()

    def test_hosted_probe_rejects_ambiguous_refused_and_truncated_choices(self):
        pkt = {'menu': {'wait': '', 'file_claim': ''}}
        self.assertIsNone(run.parse_choice('{"action":"wait","action":"file_claim"}', pkt))
        self.assertIsNone(run.parse_choice('{"action":"wait","actions":[{"action":"file_claim"}]}', pkt))
        self.assertIsNone(run.parse_choice('{"action":"wait","refs":[42]}', dict(pkt, new_events=[{'id': 1}])))
        cfg = dict(model='claude-opus-5-6', base_url='https://gateway.example.test/v1')
        request = run._hosted_payload(cfg, 'sys', pkt)
        partial = '<think>truncated before closing'
        replies = [(partial, {}, 'stop', 'refused'), (partial, {}, 'MAX_TOKENS', None),
                   ('<think>check</think>\n{"action":"wait"}', {}, 'end_turn', None)]
        with patch.object(run.api, '_post', side_effect=replies) as post, patch.object(run.time, 'sleep'):
            content, stats = run._hosted_decision(cfg, request, pkt)
        self.assertEqual([json.loads(c.args[3])['max_tokens'] for c in post.call_args_list], [16384, 16384, 32768])
        self.assertEqual((stats['finish'], stats['_cot'], run.parse_choice(content, pkt)['action']),
                         ('stop', 'check', 'wait'))

    def test_hosted_endpoint_mode_fences_and_offline_verification(self):
        pkt = {'menu': {'wait': '', 'file_claim': ''}}
        self.assertEqual(run.parse_choice('```json\n{"action":"file_claim","refs":[3]}\n```', pkt),
                         {'action': 'file_claim', 'refs': [3]})
        self.assertIsNone(run.parse_choice('Here is my answer: {"action":"wait"}', pkt))

        def fake_post(endpoint, path, headers, body, *_args):
            payload = json.loads(body)
            self.assertEqual(endpoint[1], 'gateway.example.test')
            self.assertEqual(headers.get('Authorization'), 'Bearer secret-key')
            self.assertEqual(payload['seed'], 1)
            return '```json\n{"action":"wait"}\n```', {'prompt_tokens': 12, 'completion_tokens': 4}, 'stop', None

        cfg = dict(model='gpt-6.2-sol', base_url='https://gateway.example.test/v1', api_key='secret-key',
                   response_format='none', model_seed=1, concurrency=4)
        with tempfile.TemporaryDirectory() as tmp, patch.object(run.api, '_post', fake_post), patch('builtins.print'):
            root = Path(tmp) / 'hosted'
            report = run.run(root, 'gpt-6.2-sol', None, 96, seed=None, hosted_cfg=cfg)
            self.assertEqual(report['by_seed'][1]['complete_pairs'], 12)
            self.assertIsNone(report['by_seed'][1]['cost_usd'])
            self.assertNotIn('gateway.example.test', (root / 'seed-1/plan.json').read_text())
            self.assertNotIn('secret-key', (root / 'seed-1/plan.json').read_text())
            self.assertEqual(run.verify_pair(root), report)

        # Hosted decision retries transient stream timeouts and malformed/filtered replies, and fails fast on 401.
        seq = iter([
            TimeoutError('SSE stream timeout'),
            ('not json', dict(prompt_tokens=5, completion_tokens=2, reasoning_tokens=1, cost=0.25), 'stop', None),
            ('{"action":"file_claim","refs":[3]}',
             dict(prompt_tokens=10, completion_tokens=4, reasoning_tokens=2, cost=0.5), 'stop', None),
        ])

        def flaky_post(*_args):
            item = next(seq)
            if isinstance(item, Exception):
                raise item
            return item

        with patch.object(run.api, '_post', flaky_post), patch.object(run.time, 'sleep'):
            content, stats = run._hosted_decision(cfg, {'model': 'gpt-6.2-sol'}, pkt)
        self.assertEqual(run.parse_choice(content, pkt), {'action': 'file_claim', 'refs': [3]})
        self.assertEqual(stats['prompt'], 10)
        key = next(run.schedule(run._hosted_route(cfg)))[0]
        report, _ = run.summarize([dict(request=key, choice=run.parse_choice(content, pkt), response=stats)])
        self.assertEqual((report['responses'], report['attempts']), (1, 3))
        self.assertEqual(report['tokens'], dict(prompt=15, completion=6, reasoning=3))
        self.assertEqual((report['cost_usd'], report['estimated_cost_usd']), (0.75, 0.75))
        self.assertNotIn('not json', json.dumps(stats))

        with (patch.object(run.api, '_post', side_effect=run.api._ProviderError(401, 'invalid_api_key')) as bad_post,
              patch.object(run.time, 'sleep') as sleep, self.assertRaises(run.api.FatalAPIError)):
            run._hosted_decision(cfg, {'model': 'gpt-6.2-sol'}, pkt)
        self.assertEqual(bad_post.call_count, 1)
        sleep.assert_not_called()

        # Hosted Claude probes native /v1/messages on custom gateways, falls back cleanly on 404
        # without json_object, and survives 5 consecutive 429 rate-limit responses.
        cl_calls = []

        def claude_post(_ep, path, headers, body, *_args):
            cl_calls.append((path, headers, json.loads(body)))
            if len(cl_calls) == 1:
                raise run.api._ProviderError(404, 'Not found: /v1/messages')
            if len(cl_calls) <= 6:
                raise run.api._ProviderError(429, 'rate_limited')
            return '{"action":"wait"}', {'prompt_tokens': 20, 'completion_tokens': 5}, 'stop', None

        cl_cfg = dict(model='claude-opus-5-6', base_url='https://gw.example.test/v1', api_key='sk-generic',
                      response_format='json_object', effort='high', concurrency=4)
        req_template = run._hosted_payload(cl_cfg, 'sys', pkt)
        with patch.object(run.api, '_post', claude_post), patch.object(run.time, 'sleep'):
            out_txt, out_stats = run._hosted_decision(cl_cfg, req_template, pkt, cache_key='ret-test')
        self.assertEqual(run.parse_choice(out_txt, pkt), {'action': 'wait', 'refs': []})
        self.assertEqual(out_stats['prompt'], 20)
        self.assertEqual(cl_calls[0][0], '/v1/messages')
        self.assertEqual(cl_calls[0][1]['Authorization'], 'Bearer sk-generic')
        self.assertEqual(cl_calls[0][1]['x-api-key'], 'sk-generic')
        self.assertEqual(cl_calls[0][2]['thinking'], {'type': 'adaptive', 'display': 'summarized'})
        self.assertEqual(cl_calls[1][0], '/v1/chat/completions')
        self.assertNotIn('response_format', cl_calls[1][2])
        self.assertEqual(len(cl_calls), 7)

        # OpenRouter Claude enables provider-default reasoning + ephemeral cache_control + x-session-id under effort='default',
        # negotiates reasoning off on 400, and --dry-run validates --live without network calls or files.
        or_calls = []

        def or_claude_post(_ep, path, headers, body, *_args):
            payload = json.loads(body)
            or_calls.append((path, headers, payload))
            if 'reasoning' in payload:
                raise run.api._ProviderError(400, 'Unsupported parameter: reasoning')
            return '{"action":"wait"}', {'prompt_tokens': 20, 'completion_tokens': 5}, 'stop', None

        or_cfg = dict(model='anthropic/claude-opus-5.6', base_url='https://openrouter.ai/api/v1', api_key='or-k',
                      response_format='json_object', effort='default', concurrency=4)
        or_req = run._hosted_payload(or_cfg, 'sys', pkt)
        with patch.object(run.api, '_post', or_claude_post), patch.object(run.time, 'sleep'):
            or_txt, _ = run._hosted_decision(or_cfg, or_req, pkt, cache_key='ret-or')
        self.assertEqual(run.parse_choice(or_txt, pkt), {'action': 'wait', 'refs': []})
        self.assertEqual(or_calls[0][1].get('x-session-id'), 'ret-or')
        self.assertEqual(or_calls[0][2].get('reasoning'), {'enabled': True})
        self.assertEqual(or_calls[0][2]['messages'][0]['content'][0]['cache_control'], {'type': 'ephemeral'})
        self.assertNotIn('reasoning', or_calls[1][2])

        import io
        from contextlib import redirect_stdout
        with tempfile.TemporaryDirectory() as tmp, patch.object(run.api, '_post') as post_dry:
            dry_dir = Path(tmp) / 'dry_ret'
            with patch('sys.argv', ['run.py', '--live', str(dry_dir), '--model', 'openai/gpt-6.2-sol',
                                    '--base-url', 'https://openrouter.ai/api/v1', '--dry-run']), \
                    redirect_stdout(io.StringIO()) as out_dry:
                run.main()
            self.assertFalse(dry_dir.exists())
            post_dry.assert_not_called()
            self.assertEqual(json.loads(out_dry.getvalue())['decisions'], 96)


if __name__ == '__main__':
    unittest.main()
