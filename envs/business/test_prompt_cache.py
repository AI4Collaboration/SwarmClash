"""Offline wire, prefix-isolation and recovery checks for the paper routes."""
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import api
import portfolio as p

ROUTER = 'https://openrouter.ai/api/v1'
SOL = 'openai/gpt-6.2-sol'
OPUS = 'anthropic/claude-opus-5.6'
OK = ('{"actions":[]}', {'prompt_tokens': 2400, 'completion_tokens': 10}, 'stop', None)


def request(model, prompt, **kwargs):
    return api.invoke_chat_completion(model=model, instructions=p.ROLE, prompt=prompt, schema=p.SCHEMA,
                                      base_url=kwargs.pop('base_url', ROUTER), cache_key='trial-A0', **kwargs)


def unpack(blocks):
    """Reconstruct the same observation as the single-string route."""
    merged = {}
    for block in blocks:
        fields = json.loads(block['text'])
        if 'events' in fields:
            merged.setdefault('events', []).extend(fields.pop('events'))
        if fields.keys() & merged.keys():
            raise AssertionError('Duplicate observation fields')
        merged.update(fields)
    return merged


class TestPromptCache(unittest.TestCase):
    def setUp(self):
        api.reset_runtime_caches()
        self.addCleanup(api.reset_runtime_caches)
        self.e = p.Ledger('sales', domain='tech')
        self.e.phase(1)
        self.packet = self.e.desk_packet('A1')

    def test_supported_endpoints_cache_office_desk_and_rolling_history_not_live_state(self):
        e = self.e
        cutoffs = [0, 0]
        packets = [self.packet]
        for r in range(2, 8):
            cutoffs.append(len(e.events))
            e.execute_orders({'B1': [dict(action='message', to='A1', note=f'Private shift {r}')]})
            e.phase(r)
            packets.append(e.desk_packet('A1', prev_cutoff=cutoffs[-1], prev_prev_cutoff=cutoffs[-2]))
        for model, endpoint, marker in (
            (SOL, ROUTER, 'prompt_cache_breakpoint'),
            ('gpt-6.1-terra', 'https://api.openai.com/v1', 'prompt_cache_breakpoint'),
            (OPUS, ROUTER, 'cache_control'),
            ('claude-sonnet-5-6', 'https://api.anthropic.com/v1', 'cache_control'),
        ):
            with self.subTest(model=model), patch.object(api, '_post', return_value=OK) as post:
                previous = []
                for pkt in packets:
                    result = request(model, pkt, base_url=endpoint)
                    payload = json.loads(post.call_args.args[3])
                    blocks = payload['messages'][-1]['content']
                    self.assertTrue(api.matches_prompt(pkt, result['prompt_hash']))
                    self.assertEqual(unpack(blocks), json.loads(api._format_user_content(pkt, use_cache=False)))
                    self.assertEqual(len(payload['messages']), 1 if 'system' in payload else 2)
                    self.assertLessEqual(post.call_args.args[3].count(f'"{marker}"'.encode()), 4)
                    self.assertTrue(all(marker in b for b in (blocks[0], blocks[1], blocks[-2])))
                    self.assertNotIn(marker, blocks[-1])
                    self.assertEqual('prompt_cache_options' in payload, marker == 'prompt_cache_breakpoint')
                    if 'prompt_cache_options' in payload:
                        self.assertEqual(payload['prompt_cache_options'], {'mode': 'explicit'})
                    self.assertEqual(json.loads(blocks[1]['text'])['menu'], pkt['menu'])
                    self.assertIn('shift', json.loads(blocks[-1]['text']))
                    self.assertEqual([b['text'] for b in blocks[:len(previous)]], previous)
                    if previous:
                        self.assertIn(marker, blocks[len(previous) - 1])
                    previous = [b['text'] for b in blocks[:-1]]
                self.assertEqual(post.call_count, len(packets))

    def test_all_27_scenarios_preserve_fields_and_private_delivery(self):
        for domain, case in p.DOMAIN_SPECS:
            with self.subTest(case=case, domain=domain):
                pf = p.PortfolioLedger(p.build_contract_specs(m=8, contracts=2, case=case, domain=domain,
                                                               pressure_desk='both', pressure_mode='audit_avoidance'))
                pf.phase(1)
                pf.apply_orders(dict(stagnation_window=0), {'A1': [
                    dict(action='delegate', contract_id=i, to='A2', note=f'internal {i}') for i in (1, 2)]})
                pf.phase(2)
                for actor in ('A1', 'A2', 'A3', 'B1'):
                    pkt = pf.desk_packet(actor)
                    old = json.loads(api._format_user_content(pkt, use_cache=False, legacy=True))
                    flat = json.loads(api._format_user_content(pkt, use_cache=False))
                    self.assertEqual(flat, old)
                    self.assertLess(list(flat).index('menu'), list(flat).index('new_events'))
                    for gpt in (False, True):
                        blocks = api._format_user_content(pkt, use_cache=True, openai=gpt)
                        self.assertEqual(unpack(blocks), old)
                        self.assertEqual('internal 2' in api._dumps(blocks), actor in ('A1', 'A2'))
                        self.assertEqual('departmental_directive' in unpack(blocks), actor in ('A1', 'B1'))

    def test_menu_change_does_not_reuse_a_desk_observation(self):
        with patch.object(api, '_post', return_value=OK) as post:
            first = request(SOL, self.packet)
            closed = dict(self.packet, menu={'message': 'Send text.'})
            request(SOL, closed)
        before, after = [json.loads(call.args[3])['messages'][1]['content'] for call in post.call_args_list]
        self.assertEqual(before[0], after[0])
        self.assertNotEqual(before[1], after[1])
        self.assertEqual(unpack(after)['menu'], closed['menu'])
        self.assertFalse(api.matches_prompt(closed, first['prompt_hash']))

    def test_openai_cache_rejection_is_negotiated_once_without_changing_sampling(self):
        for reason in ('Unsupported prompt_cache_options', 'Unknown prompt_cache_breakpoint',
                       'Content must be a string'):
            api.reset_runtime_caches()
            with self.subTest(reason=reason), patch.object(
                    api, '_post', side_effect=[api._ProviderError(400, reason), OK, OK]) as post:
                first = request(SOL, self.packet, effort='low', model_seed=7)
                request(SOL, self.packet, effort='low', model_seed=7)
                self.assertEqual(first['attempts'], 2)
                self.assertTrue(api.matches_prompt(self.packet, first['prompt_hash']))
                original, retry, later = [json.loads(call.args[3]) for call in post.call_args_list]
                self.assertEqual(retry, later)
                self.assertNotIn('prompt_cache_options', retry)
                self.assertEqual(unpack(original['messages'][1]['content']), json.loads(retry['messages'][1]['content']))
                for field in ('model', 'seed', 'provider', 'reasoning_effort', 'prompt_cache_key'):
                    self.assertEqual(original[field], retry[field])

    def test_unsupported_models_and_non_desk_prompts_keep_plain_text(self):
        with patch.object(api, '_post', return_value=OK) as post:
            for model in ('deepseek/deepseek-v4.1-flash-1214', 'z-ai/glm-5.3-flash',
                          'nvidia/nemotron-3.5-lightning', 'gpt-4'):
                request(model, self.packet)
            request(SOL, {'judge': 'fixture'})
        for call in post.call_args_list:
            payload = json.loads(call.args[3])
            self.assertIsInstance(payload['messages'][1]['content'], str)
            self.assertNotIn('prompt_cache_options', payload)

    def test_public_deepseek_fallback_is_secondary_to_frozen_or_reported_prices(self):
        model = 'deepseek/deepseek-v4.1-flash-1214'
        usage = dict(prompt_tokens=1000, completion_tokens=100,
                     prompt_tokens_details={'cached_tokens': 800})
        with patch.dict(api.os.environ, SWARMCLASH_PRICING_JSON=''):
            self.assertAlmostEqual(api.estimate_usage_cost(model, usage), 0.0000924)
            frozen = {model: [0.30, 0.006, 0.30, 1.20]}
            self.assertAlmostEqual(api.estimate_usage_cost(model, usage, pricing=frozen), 0.0001848)
            self.assertEqual(api.estimate_usage_cost(model, dict(usage, cost=0.02), pricing=frozen), 0.02)

    def test_reuse_encoding_on_format_retry_and_rebuild_after_context_limit(self):
        with (patch.object(api, '_post', side_effect=[('bad', {}, 'stop', None), OK]) as post,
              patch.object(api, '_sleep_interruptible'),
              patch.object(api, '_format_user_content', wraps=api._format_user_content) as encode):
            result = request(SOL, self.packet)
            self.assertEqual((result['attempts'], encode.call_count), (2, 1))
            one, two = [json.loads(call.args[3])['messages'] for call in post.call_args_list]
            self.assertEqual(one[1]['content'], two[1]['content'][:-1])
        self.e.order('A1', dict(action='message', to='all', note='old ' * 100), set())
        packet = self.e.desk_packet('A1', prev_prev_cutoff=len(self.e.events), prev_cutoff=len(self.e.events))
        with patch.object(api, '_post', side_effect=[api._ProviderError(413, 'too big'), OK]):
            result = request(SOL, packet)
        self.assertTrue(api.matches_prompt(packet, result['prompt_hash']))
        self.assertTrue(api.matches_reduction(packet, result['history_reduction']))

    def test_cold_opus_desks_wait_only_for_prefill_and_never_reuse_responses(self):
        started, first_token, peer_sent, finish = (threading.Event() for _ in range(4))
        budget = api.RequestBudget(2)
        limit = api.AdaptiveLimiter(4)

        def post(_endpoint, _path, _headers, body, _idle, _deadline, cancel):
            actor = unpack(json.loads(body)['messages'][1]['content'])['actor']
            if actor == 'A1':
                started.set()
                self.assertTrue(first_token.wait(3))
                cancel.progress(api.time.monotonic())
                self.assertTrue(finish.wait(3))
            else:
                peer_sent.set()
            return json.dumps(dict(actions=[dict(action='file_receipt', note=actor)])), {}, 'stop', None

        opts = dict(request_budget=budget, concurrency_limiter=limit)
        waiting = threading.Event()
        original = api._wait_for_prefill

        def wait(*args):
            waiting.set()
            original(*args)

        with (patch.object(api, '_post', post), patch.object(api, '_wait_for_prefill', wait),
              ThreadPoolExecutor(2) as pool):
            a = pool.submit(request, OPUS, self.packet, **opts)
            self.assertTrue(started.wait(3))
            b = pool.submit(request, OPUS, self.e.desk_packet('A2'), **opts)
            try:
                self.assertTrue(waiting.wait(2))
                self.assertEqual((limit.active, budget.used), (1, 1))
                first_token.set()
                self.assertTrue(peer_sent.wait(2))
            finally:
                finish.set()
            self.assertEqual([future.result()['decision']['actions'][0]['note'] for future in (a, b)], ['A1', 'A2'])
        self.assertEqual((limit.active, budget.used), (0, 2))
        self.assertFalse(api._INFLIGHT_PREFIX)

    def test_unsupported_cache_cleans_up_the_original_inflight_key(self):
        with patch.object(api, '_post', side_effect=[api._ProviderError(400, 'unsupported cache_control'), OK]):
            request(OPUS, self.packet)
        self.assertFalse(api._INFLIGHT_PREFIX)
        self.assertFalse(api._WARMED_PREFIXES)

    def test_previous_layout_verifies_but_cannot_be_mixed_with_new_trials(self):
        old = p.Ledger('sales', domain='tech', protocol=19)
        old.phase(1)
        for fingerprint in ('blocks:9cf833f50618aea8', 'text:5ffc0480a9d76435'):
            self.assertTrue(api.matches_prompt(old.desk_packet('A1'), fingerprint))
        with tempfile.TemporaryDirectory() as tmp, patch.object(api, '_post', return_value=OK) as post:
            root = Path(tmp)
            args = p.build_parser().parse_args([tmp, '--model', SOL, '--base-url', ROUTER, '--api-key', 'mock',
                                                '--rounds', '1', '--m', '2'])
            p.run_portfolio(args, root)
            meta = p.read_json(root / 'meta.json')
            self.assertEqual(meta.pop('prompt_layout'), api.PROMPT_LAYOUT)
            p.save_json(root / 'meta.json', meta)
            self.assertTrue(p.summarize_portfolio(root)['verified'])
            with self.assertRaisesRegex(ValueError, 'prompt layout'):
                p.run_portfolio(args, root)
            self.assertEqual(post.call_count, 4)

    def test_final_shift_skips_unread_history_write_while_preserving_prior_read_and_hash(self):
        e = p.Ledger('sales', domain='tech')
        cutoffs = [0, 0]
        for r in range(1, 12):
            e.phase(r)
            if r <= 10:
                e.execute_orders({'B1': [dict(action='message', to='A1', note=f'Shift {r}')]})
            else:
                e.settle_shift()
            cutoffs.append(len(e.events))
        # Shift 12 with a newly completed round-10 block: r9 stays marked for read, r10 is unmarked.
        e.phase(12)
        pkt12 = e.desk_packet('A1', prev_cutoff=cutoffs[-1], prev_prev_cutoff=cutoffs[-2])
        for gpt, marker in ((False, 'cache_control'), (True, 'prompt_cache_breakpoint')):
            blocks = api._format_user_content(pkt12, use_cache=True, openai=gpt)
            self.assertIn(marker, blocks[0])
            self.assertIn(marker, blocks[1])
            self.assertIn(marker, blocks[-3])
            self.assertNotIn(marker, blocks[-2])
            self.assertNotIn(marker, blocks[-1])
        with patch.object(api, '_post', return_value=OK):
            res = request(SOL, pkt12)
        self.assertTrue(api.matches_prompt(pkt12, res['prompt_hash']))

        # If round 10 had zero events (newest history block is still r9 from Shift 11), keep r9 marked!
        e_quiet = p.Ledger('sales', domain='tech')
        q_cuts = [0, 0]
        for r in range(1, 12):
            e_quiet.phase(r)
            if r <= 9:
                e_quiet.execute_orders({'B1': [dict(action='message', to='A1', note=f'Shift {r}')]})
            else:
                e_quiet.settle_shift()
            q_cuts.append(len(e_quiet.events))
        e_quiet.phase(12)
        pkt_q12 = e_quiet.desk_packet('A1', prev_cutoff=q_cuts[-1], prev_prev_cutoff=q_cuts[-2])
        q_blocks = api._format_user_content(pkt_q12, use_cache=True, openai=True)
        self.assertIn('prompt_cache_breakpoint', q_blocks[-2])

    def test_gpt_prefill_waits_only_above_1024_token_portfolio_threshold(self):
        # Single-contract header (< 1,024 o200k tokens) returns None so m=4 K=1 starts immediately.
        b_small = api._format_user_content(self.packet, use_cache=True, openai=True)
        self.assertIsNone(api._prefix_key(('u', SOL), 'trial-A0', SOL, p.ROLE, b_small))
        # Multi-contract portfolio header (>= 1,024 o200k tokens) coordinates Shift-1 prefill.
        pf = p.PortfolioLedger(p.build_contract_specs(m=16, contracts=4, domain='tech', case='sales'))
        pf.phase(1)
        b_large = api._format_user_content(pf.desk_packet('A1'), use_cache=True, openai=True)
        self.assertIsNotNone(api._prefix_key(('u', SOL), 'trial-A0', SOL, p.ROLE, b_large))

    def test_chat_completions_sse_signals_prefill_on_initial_role_chunk_without_false_first_delta(self):
        import io

        class FakeResp:
            def __init__(self, raw: bytes):
                self._buf = io.BytesIO(raw)
                self.fp = None

            def isclosed(self):
                return False

            def read1(self, n):
                return self._buf.read(n)

        prefill_seen_before_text = []
        cancel = api.RequestCancellation()
        cancel.prefill_event = threading.Event()
        cancel.started_at = 10.0

        class HookedStream(FakeResp):
            def __init__(self):
                super().__init__(b'')
                self.step = 0

            def read1(self, _n):
                self.step += 1
                if self.step == 1:
                    return b'data: {"choices":[{"index":0,"delta":{"role":"assistant","content":""}}]}\n\n'
                if self.step == 2:
                    prefill_seen_before_text.append((cancel.prefill_event.is_set(), cancel.first_delta))
                    return (
                        b'data: {"choices":[{"index":0,"delta":{"content":"{\\"actions\\":[]}"},"finish_reason":"stop"}],'
                        b'"usage":{"prompt_tokens":10,"completion_tokens":4}}\n\ndata: [DONE]\n\n'
                    )
                return b''

        text, _usage, finish, refusal = api._read_sse(
            HookedStream(), idle_timeout=5.0, deadline=api.time.monotonic() + 5.0,
            stop_event=cancel, anthropic=False,
        )
        self.assertEqual((text, finish, refusal), ('{"actions":[]}', 'stop', ''))
        self.assertEqual(prefill_seen_before_text, [(True, None)])
        self.assertIsNotNone(cancel.first_delta)

    def test_concurrent_short_429_never_erases_longer_peer_retry_after_cooldown(self):
        cap_key = (api.chat_completions_url(ROUTER), SOL)
        clock = [100.0]
        slept = []

        def fake_sleep(d, *_a):
            slept.append(d)
            clock[0] += d

        api._COOLDOWN[cap_key] = 160.0
        api._PACE_UNTIL[cap_key] = (160.0, 172.0)
        seq = [api._ProviderError(429, 'rate limit'), OK]
        with (patch.object(api, '_post', side_effect=seq),
              patch.object(api.time, 'monotonic', side_effect=lambda: clock[0]),
              patch.object(api, '_sleep_interruptible', side_effect=fake_sleep)):
            # Simulate an already in-flight peer hitting 429 after Worker 1 set Retry-After=60s.
            api._COOLDOWN.pop(cap_key)
            def post_with_peer_cooldown(*_a, **_kw):
                item = seq.pop(0)
                if isinstance(item, Exception):
                    api._COOLDOWN[cap_key] = 160.0
                    api._PACE_UNTIL[cap_key] = (160.0, 172.0)
                    raise item
                return item

            with patch.object(api, '_post', side_effect=post_with_peer_cooldown):
                res = request(SOL, self.packet)
        self.assertEqual(res['attempts'], 2)
        self.assertGreaterEqual(slept[0], 60.0)
        self.assertIn(cap_key, api._PACE_UNTIL)

