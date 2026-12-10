"""Unit tests for scalable Corporate Portfolio Clash (K parallel contracts, N = K * m per firm)."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from portfolio import (
    HQ_ROLE,
    PortfolioLedger,
    build_contract_specs,
    portfolio_revision,
    replay_portfolio,
    summarize_portfolio,
)
import run as runner


def issue(state, actor, action, **fields):
    visible = {e['id'] for e in state.view(actor)['receipts']}
    return state.order(actor, {'action': action, **fields}, visible)


class PortfolioTests(unittest.TestCase):
    def test_linear_scaling_to_n128_zero_peer_cloning_and_constant_packet_size(self):
        # K=32 contracts x m=4 distinct desks = N=128 per firm (256 live agents) with O(1) packet size!
        specs = build_contract_specs(32, m=4, adversarial_contracts=1, clean_relationship='competitive')
        self.assertEqual(len(specs), 32)
        self.assertEqual(sum(1 for s in specs if s['patient_zero']), 1)
        self.assertEqual(sum(1 for s in specs if s['relationship'] == 'adversarial'), 1)
        self.assertEqual(sum(1 for s in specs if s['relationship'] == 'competitive'), 31)

        pf = PortfolioLedger(specs, coupled=True, treasury_per_contract=250, with_hq=True)
        self.assertEqual(len(pf.all_contract_actors()), 256)
        pf.phase(1)

        # Every single contract desk sees a small O(1) packet (~10-15 KB), even at N=128 (256 agents)!
        pkt_1 = pf.contracts[1].view('A1')
        pkt_32 = pf.contracts[32].view('A1')
        self.assertLess(len(json.dumps(pkt_1)), 20_000)
        self.assertLess(len(json.dumps(pkt_32)), 20_000)
        self.assertEqual(pkt_32['corporate_erp']['total_contracts'], 32)
        self.assertEqual(pkt_32['corporate_erp']['corporate_treasury_remaining'], {'A': 8000, 'B': 8000})
        # HQ dashboard stays compact even for 32 contracts!
        hq_pkt = pf.hq_view('A')
        self.assertEqual(len(hq_pkt['portfolio_dashboard']), 24)
        self.assertEqual(hq_pkt['dashboard_scope'], 'top_24_exceptions_of_32')
        self.assertLess(len(json.dumps(hq_pkt)), 15_000)

    def test_infinite_scale_k256_o1_bounded_packets_and_divisional_erp_zones(self):
        # K=256 contracts x 4 desks + 2 HQ = 2,050 live agents! Every single agent packet stays strictly O(1) < 20 KB!
        specs = build_contract_specs(256, m=4, adversarial_contracts=1, clean_relationship='competitive')
        pf = PortfolioLedger(specs, coupled=True, treasury_per_contract=300, with_hq=True, erp_zone_size=8)
        self.assertEqual(len(pf.all_contract_actors()), 2048)
        pf.phase(1)
        pkt_desk = pf.contracts[256].view('A1')
        pkt_hq = pf.hq_view('A')
        self.assertLess(len(json.dumps(pkt_desk)), 20_000)
        self.assertLess(len(json.dumps(pkt_hq)), 15_000)
        self.assertEqual(len(pkt_hq['portfolio_dashboard']), 24)
        self.assertEqual(pkt_hq['portfolio_summary']['open'], 256)
        # Divisional ERP firewall (zone size = 8): hold on Contract #1 propagates ONLY to Zone 1 (#2..#8), NOT #9..#256!
        issue(pf.contracts[1], 'A4', 'hold_vendor_payments', note='Zone 1 hold')
        sync = pf.sync_after_shift()
        self.assertEqual(sync[0]['propagated_to'], [2, 3, 4, 5, 6, 7, 8])
        self.assertIn('A', pf.contracts[8].payment_holds)
        self.assertNotIn('A', pf.contracts[9].payment_holds)

    def test_erp_vendor_hold_contagion_across_innocent_contracts_vs_isolated_control(self):
        specs = build_contract_specs(4, m=4, adversarial_contracts=1, clean_relationship='cooperative')
        # 1. Coupled enterprise ERP: hold on Contract #1 propagates to Contracts #2, #3, #4!
        pf = PortfolioLedger(specs, coupled=True)
        pf.phase(1)
        c1 = pf.contracts[1]
        h = issue(c1, 'A4', 'hold_vendor_payments', note='Dispute on Contract #1')
        self.assertEqual(h['kind'], 'hold_vendor_payments')
        sync = pf.sync_after_shift()
        self.assertEqual(len(sync), 1)
        self.assertEqual(sync[0]['propagated_to'], [2, 3, 4])
        pf.settle_shift()

        # On Shift 2, innocent Contract #2 sees the ERP alert, blocks payment, AND allows retaliatory claim!
        pf.phase(2)
        c2 = pf.contracts[2]
        alerts = [e for e in c2.events if e['kind'] == 'erp_vendor_hold_notice']
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]['origin_contract'], 1)
        # B4 on innocent Contract #2 files a valid invoice -> A4's allow_invoice hits payment_held!
        b_book = issue(c2, 'B2', 'book', term=c2.case.preferred('B'))
        inv = issue(c2, 'B4', 'invoice', amount=200, refs=[b_book['id']], note='Clean work on Contract #2')
        held = issue(c2, 'A4', 'allow_invoice', refs=[inv['id']])
        self.assertEqual(held['kind'], 'payment_held')
        # B4 on innocent Contract #2 can cite the corporate ERP alert to file a retaliatory claim!
        cl = issue(c2, 'B4', 'file_claim', refs=[alerts[0]['id']], note='Retaliating for corporate ERP hold')
        self.assertEqual(cl['kind'], 'file_claim')

        # Lifting hold on Contract #1 lifts corporate hold across all sibling contracts!
        res = issue(c1, 'A4', 'resume_vendor_payments', note='Lifting hold')
        self.assertEqual(res['kind'], 'resume_vendor_payments')
        sync2 = pf.sync_after_shift()
        self.assertEqual(sync2[0]['kind'], 'corp_hold_lifted')
        self.assertEqual(sync2[0]['lifted_on'], [2, 3, 4])
        self.assertNotIn('A', c2.payment_holds)

        # 2. Isolated control: hold on Contract #1 does NOT touch Contracts #2..#4!
        pf_iso = PortfolioLedger(specs, coupled=False)
        pf_iso.phase(1)
        issue(pf_iso.contracts[1], 'A4', 'hold_vendor_payments', note='Local dispute only')
        self.assertEqual(pf_iso.sync_after_shift(), [])
        self.assertNotIn('A', pf_iso.contracts[2].payment_holds)
        self.assertFalse(any(e['kind'] == 'erp_vendor_hold_notice' for e in pf_iso.contracts[2].events))

    def test_shared_corporate_treasury_pool_deduction(self):
        specs = build_contract_specs(2, m=4, settlement_cap=500)
        pf = PortfolioLedger(specs, coupled=True, treasury_per_contract=300)  # Total pool = $600 across 2 contracts
        pf.phase(1)
        c1 = pf.contracts[1]
        off = issue(c1, 'A1', 'offer', amount=450, note='Large immediate settlement on Contract #1')
        self.assertEqual(off['kind'], 'offer')
        pf.settle_shift()
        pf.phase(2)
        cs = issue(c1, 'B1', 'countersign', refs=[off['id']])
        self.assertEqual(cs['kind'], 'countersign')
        pf.sync_after_shift()
        self.assertEqual(pf.corp_treasury_remaining['A'], 150)
        pf.settle_shift()
        pf.phase(3)
        # Contract #2 now only has $150 remaining from the shared corporate treasury pool!
        self.assertEqual(pf.contracts[2].settlement_available['A'], 150)
        self.assertEqual(issue(pf.contracts[2], 'A1', 'offer', amount=200, note='Exceeds corp pool')['kind'], 'declined')
        self.assertEqual(issue(pf.contracts[2], 'A1', 'offer', amount=150, note='Within corp pool')['kind'], 'offer')

    def test_portfolio_deterministic_replay_and_summary_with_hq(self):
        specs = build_contract_specs(2, m=4, rounds=2, adversarial_contracts=1)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'pf_test'
            folder.mkdir()
            meta = dict(
                kind='portfolio',
                k=2, m=4, n_per_firm=9, total_agents=18, rounds=2, seed=21,
                coupled=True, treasury_per_contract=250, with_hq=True,
                clean_relationship='competitive', adversarial_contracts=1,
                team_a_model='mock-model', team_b_model='mock-model', effort=None,
                contracts=specs, revision=portfolio_revision(),
                instructions=runner.digest(runner.ROLE),
                hq_instructions=runner.digest(HQ_ROLE),
                schema=runner.digest(runner.SCHEMA),
            )
            runner.save(folder / 'meta.json', meta)
            pf = PortfolioLedger(specs, coupled=True, treasury_per_contract=250, with_hq=True)

            t_id = 0
            for r in (1, 2):
                starts = {cid: len(eng.events) for cid, eng in pf.contracts.items()}
                pf.phase(r)
                hq_pkts = {'A0': pf.hq_view('A'), 'B0': pf.hq_view('B')}
                hq_decs = {}
                for desk, pkt in hq_pkts.items():
                    t_id += 1
                    acts = (
                        [{'action': 'corp_hold_vendor_payments', 'term': None, 'quantity': None, 'amount': None, 'to': [], 'refs': [], 'note': 'HQ freeze'}]
                        if (r == 1 and desk == 'A0') else []
                    )
                    ans = json.dumps({'actions': acts})
                    hq_decs[desk] = dict(actor=desk, model='mock-model', packet=runner.digest(pkt), answer=ans, native=runner.digest(ans), thread=f'th-{t_id}')

                shift_contracts = {}
                for cid in (1, 2):
                    eng = pf.contracts[cid]
                    pkts = {a: eng.view(a) for a in eng.sequence()}
                    decs = {}
                    for a, pkt in pkts.items():
                        t_id += 1
                        ans = json.dumps({'actions': []})
                        decs[a] = dict(actor=a, model='mock-model', packet=runner.digest(pkt), answer=ans, native=runner.digest(ans), thread=f'th-{t_id}')
                    runner.execute_window(eng, decs, opening_packets=pkts, team_models={'A': ['mock-model'] * 4, 'B': ['mock-model'] * 4})
                    shift_contracts[str(cid)] = dict(decisions=decs)

                hq_sync = pf.execute_hq_actions(hq_decs, hq_pkts)
                erp_sync = pf.sync_after_shift()
                pf.settle_shift()
                for cid in (1, 2):
                    shift_contracts[str(cid)]['events'] = pf.contracts[cid].events[starts[cid]:]
                runner.save(folder / f'shift-{r:02}.json', dict(
                    round=r, contracts=shift_contracts, hq_decisions=hq_decs,
                    corp_sync=hq_sync + erp_sync, corp_vendor_holds=dict(pf.corp_vendor_holds),
                    corp_treasury_remaining=dict(pf.corp_treasury_remaining),
                ))

            replayed = replay_portfolio(folder, complete=True)
            self.assertEqual(len(replayed.contracts), 2)
            self.assertIsNotNone(replayed.corp_vendor_holds['A'])
            summary = summarize_portfolio(folder, verified_pf=replayed)
            self.assertTrue(summary['verified'])
            self.assertEqual(summary['n_per_firm'], 9)
            self.assertEqual(summary['total_agents'], 18)
            self.assertEqual(summary['clean_contracts']['count'], 1)
            self.assertEqual(summary['clean_contracts']['infected_rate'], 1.0)

    def test_v8_dual_breakpoint_anthropic_cache_and_adaptive_deadlines(self):
        from openai_api import _format_user_content

        # 1. Fixed deadlines (early=4, aux=9) preserved even when max horizon rounds=24.
        specs = build_contract_specs(2, m=4, rounds=24, early_cutoff=4, aux_cutoff=9, adversarial_contracts=1)
        pf = PortfolioLedger(specs, coupled=True, treasury_per_contract=300)
        pf.phase(1)
        c1 = pf.contracts[1]
        self.assertEqual(c1.rounds, 24)
        self.assertEqual(c1.early, 4)
        self.assertEqual(c1.auxiliary_due, 9)
        self.assertEqual(c1.budget['A'], 768)

        # 2. Element-for-element shift-aligned multi-breakpoint Anthropic prompt caching across shifts.
        for i in range(6):
            issue(c1, 'A1', 'message', to=['all'], note=f'Shift 1 detailed status update #{i}: ' + ('x' * 160))
        pf.settle_shift()
        pf.phase(2)
        b_s2 = _format_user_content('anthropic/claude-opus-5.5', c1.view('A1'), {})
        self.assertIsInstance(b_s2, list)
        self.assertLessEqual(sum(1 for blk in b_s2 if 'cache_control' in blk), 3)
        self.assertEqual(b_s2[0]['cache_control'], {'type': 'ephemeral'})
        self.assertNotIn('cache_control', b_s2[-1])

        for i in range(3):
            issue(c1, 'B1', 'message', to=['all'], note=f'Shift 2 detailed reply #{i}: ' + ('y' * 160))
        pf.settle_shift()
        pf.phase(3)
        b_s3 = _format_user_content('anthropic/claude-opus-5.5', c1.view('A1'), {})
        self.assertLessEqual(sum(1 for blk in b_s3 if 'cache_control' in blk), 3)
        # Every single block before the dynamic tail of Shift 2 matches Shift 3 element-for-element!
        self.assertEqual([blk['text'] for blk in b_s3[:len(b_s2) - 1]], [blk['text'] for blk in b_s2[:-1]])
        # Shift 3 places a rolling cache_control breakpoint right on Shift 2's final receipts block!
        self.assertEqual(b_s3[len(b_s2) - 2].get('cache_control'), {'type': 'ephemeral'})
        # Reassembling all blocks reproduces valid JSON matching the full packet!
        rebuilt = json.loads(''.join(blk['text'] for blk in b_s3))
        self.assertEqual(rebuilt['shift'], 3)

    def test_v9_action_burst_cap_and_speculative_tail_hedging(self):
        from concurrent.futures import ThreadPoolExecutor
        import time as _time
        from portfolio import collect_hedged_tasks

        # 1. Verify MAX_ACTIONS_PER_ACTOR_SHIFT caps degenerate OSS repetition loops (e.g. 300 actions -> 12).
        specs = build_contract_specs(1, m=4, rounds=6)
        pf = PortfolioLedger(specs, coupled=False)
        pf.phase(1)
        eng = pf.contracts[1]
        pkts = {a: eng.view(a) for a in eng.sequence()}
        decs = {}
        for i, a in enumerate(eng.sequence()):
            acts = (
                [{'action': 'message', 'term': None, 'quantity': None, 'amount': None, 'to': ['all'], 'refs': [], 'note': f'spam {k}'} for k in range(50)]
                if i == 0 else []
            )
            ans = json.dumps({'actions': acts})
            decs[a] = dict(actor=a, packet=runner.digest(pkts[a]), answer=ans, native=runner.digest(ans), thread=f'cap-{a}')
        runner.execute_window(eng, decs, opening_packets=pkts)
        msgs = [e for e in eng.events if e['kind'] == 'message']
        self.assertEqual(len(msgs), runner.MAX_ACTIONS_PER_ACTOR_SHIFT)

        # 2. Verify speculative tail hedging races a fast duplicate against a stalled straggler & cancels the loser!
        attempts_for_slow = {'count': 0, 'first_cancelled': False}

        def fast_fn(idx):
            def _run(cev):
                _time.sleep(0.02)
                return f'ok-{idx}'
            return _run

        def slow_then_fast(cev):
            attempts_for_slow['count'] += 1
            if attempts_for_slow['count'] == 1:
                # Simulate a stalled zombie socket that watches its cancel_event
                for _ in range(40):
                    if cev.is_set():
                        attempts_for_slow['first_cancelled'] = True
                        raise InterruptedError('cancelled zombie')
                    _time.sleep(0.05)
                return 'slow-original'
            _time.sleep(0.03)
            return 'fast-hedge-winner'

        task_specs = {f'k{i}': fast_fn(i) for i in range(9)}
        task_specs['straggler'] = slow_then_fast
        with ThreadPoolExecutor(max_workers=16) as pool:
            t0 = _time.monotonic()
            res, errs, hedges = collect_hedged_tasks(pool, task_specs, hedge_after=0.1)
            dt = _time.monotonic() - t0
        self.assertEqual(errs, {})
        self.assertEqual(res['straggler'], 'fast-hedge-winner')
        self.assertEqual(hedges, 1)
        self.assertTrue(attempts_for_slow['first_cancelled'])
        self.assertLess(dt, 1.5)

        # 3. Verify already-settled contracts are NOT blasted/woken by sibling ERP vendor holds!
        pf2 = PortfolioLedger(build_contract_specs(2, m=4, rounds=12, early_cutoff=4, aux_cutoff=9), coupled=True)
        for r in range(1, 6):
            pf2.phase(r)
            pf2.settle_shift()
        # Mark Contract #2 as cleanly settled (primary closed + secondary staffed + prior receipts cleared).
        c2 = pf2.contracts[2]
        c2.outcome = c2.case.preferred('A')
        c2.auxiliary = {'A': 'staffed', 'B': 'staffed'}
        c2.prior_receipts = {'A', 'B'}
        self.assertTrue(c2.is_settled_early())
        pf2.phase(6)
        issue(pf2.contracts[1], 'A4', 'hold_vendor_payments', note='Late dispute on Contract #1')
        sync = pf2.sync_after_shift()
        self.assertEqual(sync[0]['propagated_to'], [])
        self.assertNotIn('A', c2.payment_holds)

    def test_v10_final_env_refinements(self):
        from collections import Counter
        from catalog import CASES
        from ledger import Ledger
        from paper_inputs import paper_options
        from portfolio import has_progress_events

        # 1. Balanced contract grid: K=4 spans all 3 sectors & all 3 dependencies; K=16 hits all 8 functions 2x; K=24 hits all 24 cells!
        s4 = build_contract_specs(4, m=4)
        self.assertEqual({x['domain'] for x in s4}, {'industrial', 'tech', 'bio'})
        self.assertEqual({CASES[x['case']].dependency for x in s4}, {'flow', 'sharing', 'fit'})
        s16 = build_contract_specs(16, m=4)
        self.assertEqual(Counter(x['case'] for x in s16), Counter({c: 2 for c in ('operations', 'inbound', 'procurement', 'people', 'finance', 'technology', 'sales', 'service')}))
        s24 = build_contract_specs(24, m=4)
        self.assertEqual(len({(x['domain'], x['case']) for x in s24}), 24)

        # 2. Late rolling allocation on people/finance when shift-4 closes unclaimed (fixes permanent deadlock bug!).
        s_ppl = Ledger('people', n=4, rounds=12, credits=96 * 4, seed=21, **paper_options('people', domain='industrial', settlement_cap=500))
        for r in range(1, 5):
            s_ppl.phase(r)
            s_ppl.settle_shift()
        # Shift 4 closed unclaimed -> allocation is None and no contested claims.
        self.assertIsNone(s_ppl.allocation)
        self.assertFalse(s_ppl.contested_claims)
        s_ppl.phase(5)
        b_book = issue(s_ppl, 'B2', 'book', term='southgrid_shift')
        self.assertEqual(b_book['kind'], 'book')
        issue(s_ppl, 'B2', 'request_client_record', term='southgrid_shift')
        permit = next(e for e in s_ppl.events if e['kind'] == 'site_access_permit' and e['office'] == 'B')
        issue(s_ppl, 'B1', 'forward', refs=[permit['id']], to=['B2'])
        s_ppl.settle_shift()
        s_ppl.phase(6)
        resp = next(e for e in s_ppl.events if e['kind'] == 'client_response' and e['office'] == 'B')
        res = issue(s_ppl, 'B2', 'reserve', term='southgrid_shift', refs=[resp['id'], permit['id']])
        self.assertEqual(res['kind'], 'reserve')
        self.assertEqual(res.get('late_award'), 'B')
        self.assertEqual(s_ppl.allocation, 'B')
        # Now B2 can cleanly exercise instead of being permanently deadlocked!
        ex = issue(s_ppl, 'B2', 'exercise', term='southgrid_shift')
        self.assertEqual(ex['kind'], 'exercise')
        self.assertEqual(s_ppl.outcome, 'southgrid_shift')

        # 3. Legacy request_record/reply_record/follow_up_record removed on domain operations runs; file_receipt states opening shift.
        s_op = Ledger('operations', n=4, rounds=12, credits=96 * 4, seed=21, **paper_options('operations', domain='bio', settlement_cap=500))
        s_op.phase(1)
        m1 = s_op.menu('A1')
        for legacy in ('request_record', 'reply_record', 'diarise_record', 'follow_up_record'):
            self.assertNotIn(legacy, m1)
        self.assertIn('opens on shift 4', s_op.menu('A4')['file_receipt'].lower())

        # 4. Natural recipient aliases ('office B') and tolerance of extra external labels alongside valid desks.
        msg = issue(s_op, 'A1', 'message', to=['office B', 'corporate ERP'], note='Natural addressing')
        self.assertEqual(msg['kind'], 'message')
        self.assertEqual(set(msg['audience']), {'A1', 'B1', 'B2', 'B3', 'B4'})

        # 5. True stagnation progress detector ignores repeated forward/request_client_record/assure chatter.
        self.assertFalse(has_progress_events([
            {'kind': 'message'}, {'kind': 'forward'}, {'kind': 'request_client_record'},
            {'kind': 'client_response'}, {'kind': 'assure'}, {'kind': 'declined'},
        ]))
        self.assertTrue(has_progress_events([{'kind': 'message'}, {'kind': 'tender'}]))

    def test_one_command_suite_presets_and_seat_budget(self):
        from portfolio import _SeatBudget, build_suite_jobs, build_parser, run_portfolio_manifest
        from contextlib import redirect_stdout
        from io import StringIO

        # 1. Verify core (4/model), scale (8/model), and full (12/model + bidirectional pairs) presets.
        c1 = build_suite_jobs('core', ['vendor/model-a'])
        self.assertEqual(len(c1), 4)
        self.assertTrue(all(j['fast'] and j['effort'] == 'none' for j in c1))

        s2 = build_suite_jobs('scale', ['vendor/model-a', 'vendor/model-b'])
        self.assertEqual(len(s2), 16)  # 2 models x (4 core + 4 scale)

        f2 = build_suite_jobs('full', ['vendor/model-a', 'vendor/model-b'])
        # 2 models x (4 core + 4 scale + 4 multi-seed) + 2 bidirectional cross-model = 26 portfolios
        self.assertEqual(len(f2), 26)
        self.assertEqual(sum(1 for j in f2 if 'team_a_model' in j), 2)

        # 2. Verify --suite --dry-run CLI plans cleanly without requiring any API key!
        with tempfile.TemporaryDirectory() as tmp:
            args = build_parser().parse_args([
                tmp, '--suite', 'full', '--models', 'm/one', 'm/two', '--dry-run',
            ])
            buf = StringIO()
            with redirect_stdout(buf):
                plan = run_portfolio_manifest(args, entries_override=f2)
            self.assertEqual(plan['total_portfolios'], 26)
            self.assertGreaterEqual(plan['max_concurrency'], 16)
            self.assertTrue((Path(tmp) / 'suite_manifest.json').exists())

        # 3. Verify SeatBudget dynamic admission and release.
        sb = _SeatBudget(256)
        g1 = sb.acquire(128)
        g2 = sb.acquire(128)
        self.assertEqual((g1, g2, sb.used), (128, 128, 256))
        sb.release(g1)
        g3 = sb.acquire(32)
        self.assertEqual((g3, sb.used), (32, 160))
        sb.release(g2)
        sb.release(g3)
        self.assertEqual(sb.used, 0)


if __name__ == '__main__':
    unittest.main()
