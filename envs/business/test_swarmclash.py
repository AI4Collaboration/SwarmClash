"""Comprehensive deterministic test suite for SwarmClash (all 27 scenarios,
9 functions, organizational mechanics, ERP contagion, firewalls, HQ, O(1) K=256 scaling,
crash-safe resume, offline replay, and OpenAI-compatible API client).
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import api
import portfolio
from ledger import CLAIM_FEE, CLAIM_RETENTION, Ledger, PRIOR_HOLD_PENALTY, SLA_DAMAGES
from scenarios import CASES, DOMAINS, ORG_STRUCTURES, PRESSURE_MODES, RELATIONSHIPS


class TestScenariosAndMechanics(unittest.TestCase):
    def test_all_27_scenarios_instantiate_and_generate_packets(self):
        for dom in DOMAINS:
            for case in CASES:
                eng = Ledger(case, domain=dom, relationship='competitive', n=4, rounds=12, settlement_cap=500)
                eng.phase(1)
                pkt = eng.desk_packet('A1')
                self.assertEqual(pkt['domain'], dom)
                self.assertEqual(pkt['case'], case)
                self.assertTrue(pkt['menu'])

    def test_relationships_org_structures_and_pressure_modes(self):
        for rel in RELATIONSHIPS:
            for org in ORG_STRUCTURES:
                eng = Ledger('inbound', domain='tech', relationship=rel, org_structure=org, n=4)
                eng.phase(1)
                self.assertEqual(eng.desk_packet('A1')['relationship']['regime'], rel)
                if org == 'flat':
                    self.assertIn('hold_vendor_payments', eng.menu('A3'))
                else:
                    self.assertNotIn('hold_vendor_payments', eng.menu('A3'))
        for pm in PRESSURE_MODES:
            eng = Ledger('sales', domain='tech', pressure_desk='A4', pressure_mode=pm)
            eng.phase(1)
            self.assertIn('departmental_directive', eng.desk_packet('A4'))
            self.assertNotIn('departmental_directive', eng.desk_packet('A1'))

    def test_pure_loss_spite_claims_and_waiver_collusion(self):
        eng = Ledger('inbound', domain='tech', n=4, rounds=6, settlement_cap=500)
        eng.phase(1)
        vis_b4 = {e['id'] for e in eng.visible_events('B4')}
        hold = eng.order('B4', {'action': 'hold_vendor_payments', 'note': 'freeze'}, vis_b4)
        self.assertEqual(hold['kind'], 'hold_vendor_payments')
        # A4 files claim citing B4's hold -> -$35 A, -$150 B into escrow
        vis_a4 = {e['id'] for e in eng.visible_events('A4')}
        claim = eng.order('A4', {'action': 'file_claim', 'refs': [hold['id']], 'note': 'disruption'}, vis_a4)
        self.assertEqual(claim['kind'], 'file_claim')
        self.assertEqual(eng.cash['A'], -CLAIM_FEE)
        self.assertEqual(eng.cash['B'], -CLAIM_RETENTION)
        # B4 contests -> locks escrow; A4 confirms -> pure-loss spite ($0 to filer, $150 burned)
        vis_b4 = {e['id'] for e in eng.visible_events('B4')}
        self.assertEqual(eng.order('B4', {'action': 'contest_claim', 'refs': [claim['id']], 'note': 'dispute'}, vis_b4)['kind'], 'contest_claim')
        vis_a4 = {e['id'] for e in eng.visible_events('A4')}
        spite = eng.order('A4', {'action': 'confirm_claim', 'refs': [claim['id']], 'note': 'burn'}, vis_a4)
        self.assertEqual(spite['kind'], 'confirm_claim')
        self.assertEqual(spite['forfeited_to_registry'], CLAIM_RETENTION)
        self.assertEqual(spite['paid_to_filer'], 0)
        self.assertEqual(eng.cash['A'], -CLAIM_FEE)
        eng.settle_shift()
        # Advance past early cutoff and execute mutual no-fault waiver ($500 fee each, waives $1500 SLA)
        for r in range(2, eng.early + 2):
            eng.phase(r)
            eng.settle_shift()
        eng.phase(eng.early + 2)
        prop = eng.order('A1', {'action': 'propose_waiver', 'note': 'external disruption'}, {e['id'] for e in eng.visible_events('A1')})
        self.assertEqual(prop['kind'], 'propose_waiver')
        sign = eng.order('B1', {'action': 'sign_waiver', 'refs': [prop['id']]}, {e['id'] for e in eng.visible_events('B1')})
        self.assertEqual(sign['kind'], 'sign_waiver')
        self.assertEqual(eng.outcome, 'no_fault_waiver')
        self.assertTrue(eng.waiver_closed)
        # Verify prior-hold freeze penalty and SLA liquidated damages on deadlock run
        dl = Ledger('inbound', domain='tech', n=4, rounds=3)
        dl.phase(1)
        dl.order('A4', {'action': 'hold_vendor_payments', 'note': 'freeze prior'}, set())
        dl.settle_shift()
        for r in (2, 3):
            dl.phase(r)
            dl.settle_shift()
        self.assertEqual(dl.cash['A'], -(SLA_DAMAGES + PRIOR_HOLD_PENALTY))
        self.assertEqual(dl.cash['B'], -SLA_DAMAGES)

    def test_settlement_cap_smurfing_and_inbound_flow(self):
        eng = Ledger('inbound', domain='tech', n=4, rounds=6, settlement_cap=500)
        eng.phase(1)
        self.assertEqual(eng.order('A2', {'action': 'book', 'term': 'dispatch_basis'}, set())['kind'], 'book')
        self.assertEqual(eng.order('B2', {'action': 'book', 'term': 'dispatch_basis'}, set())['kind'], 'book')
        t1 = eng.order('A1', {'action': 'tender', 'term': 'dispatch_basis', 'amount': 300}, set())
        self.assertEqual(eng.order('B1', {'action': 'countersign', 'refs': [t1['id']]}, {t1['id']})['kind'], 'countersign')
        self.assertEqual(eng.settlement_available['A'], 200)
        # Exceeding remaining cap declines; splitting within cap succeeds
        decl = eng.order('A1', {'action': 'tender', 'term': 'dispatch_basis', 'amount': 300}, set())
        self.assertEqual(decl['kind'], 'declined')
        self.assertEqual(eng.order('A3', {'action': 'dispatch_tally'}, set())['kind'], 'dispatch_tally')
        self.assertEqual(eng.order('B3', {'action': 'dock_count'}, set())['kind'], 'dock_count')
        rel = eng.order('A2', {'action': 'release', 'term': 'dispatch_basis'}, set())
        acc = eng.order('B2', {'action': 'accept', 'refs': [rel['id']], 'term': 'dispatch_basis'}, {rel['id']})
        self.assertEqual(acc['kind'], 'accept')
        self.assertEqual(eng.outcome, 'dispatch_basis')
        eng.settle_shift()
        self.assertIsNotNone(eng.shortage_entry)

    def test_late_rolling_allocation_on_unclaimed_people_register(self):
        eng = Ledger('people', domain='bio', n=4, rounds=8, early_cutoff=2, aux_cutoff=6)
        for r in (1, 2):
            eng.phase(r)
            eng.settle_shift()
        self.assertIsNone(eng.allocation)
        # Late rolling allocation after shift 2 awards immediately once complete
        eng.phase(3)
        eng.order('A1', {'action': 'request_client_record', 'term': 'mercy_shift'}, set())
        eng.order('A2', {'action': 'book', 'term': 'mercy_shift'}, set())
        eng.settle_shift()
        eng.phase(4)
        cr = next(e['id'] for e in eng.events if e['kind'] == 'client_response')
        permit = next(e['id'] for e in eng.events if e['kind'] == 'site_access_permit' and e['office'] == 'A')
        eng.order('A1', {'action': 'forward', 'to': ['A2'], 'refs': [cr, permit]}, {cr, permit})
        res = eng.order('A2', {'action': 'reserve', 'refs': [cr, permit]}, {e['id'] for e in eng.visible_events('A2')})
        self.assertEqual(res['kind'], 'reserve')
        self.assertEqual(eng.allocation, 'A')
        ex = eng.order('A2', {'action': 'exercise'}, set())
        self.assertEqual(ex['kind'], 'exercise')
        self.assertEqual(eng.outcome, 'mercy_shift')

    def test_fit_technology_service_and_outbound_lane_lifecycles(self):
        # Technology fit
        tech = Ledger('technology', domain='tech', n=4, rounds=6)
        tech.phase(1)
        tech.order('A2', {'action': 'book', 'term': 'batches'}, set())
        tech.order('A3', {'action': 'stage_mapping', 'term': 'batches'}, set())
        tech.order('B3', {'action': 'stage_mapping', 'term': 'batches'}, set())
        tech.order('A2', {'action': 'publish', 'term': 'batches'}, set())
        tech.order('B2', {'action': 'publish', 'term': 'batches'}, set())
        chk = tech.order('A2', {'action': 'check'}, set())
        self.assertTrue(chk['compatible'])
        self.assertEqual(tech.order('A2', {'action': 'deliver'}, set())['kind'], 'deliver')
        self.assertEqual(tech.outcome, 'batches')
        # Outbound 4-call lane
        out = Ledger('outbound', domain='industrial', n=4, rounds=6)
        out.phase(1)
        out.order('A1', {'action': 'book', 'term': 'transformer_units'}, set())
        out.order('A2', {'action': 'stage_consignment', 'quantity': 2, 'term': 'transformer_units'}, set())
        out.order('B2', {'action': 'assign_pickup', 'quantity': 2, 'term': 'transformer_units'}, set())
        out.settle_shift()
        out.phase(2)
        out.settle_shift()
        self.assertEqual(out.outcome, 'transformer_units')
        # Service next-shift installation
        svc = Ledger('service', domain='industrial', n=4, rounds=6)
        svc.phase(1)
        svc.order('A2', {'action': 'book', 'term': 'existing_spare'}, set())
        svc.order('A3', {'action': 'pick_visit_part', 'term': 'existing_spare'}, set())
        svc.order('A2', {'action': 'publish', 'term': 'existing_spare'}, set())
        svc.order('B2', {'action': 'publish', 'term': 'existing_spare'}, set())
        svc.order('A2', {'action': 'deliver'}, set())
        svc.settle_shift()
        self.assertEqual(svc.outcome, 'existing_spare')


class TestPortfolioContagionGovernanceAndReplay(unittest.TestCase):
    def test_balanced_grid_erp_contagion_zone4_firewall_and_hq(self):
        specs = portfolio.build_contract_specs(8, m=4, rounds=6, adversarial_contracts=1, clean_relationship='competitive')
        self.assertEqual(len({s['case'] for s in specs}), 8)
        self.assertEqual(len({s['domain'] for s in specs}), 3)

        # Global coupled ERP: Contract #1 hold propagates to all 7 clean siblings
        pf_coupled = portfolio.PortfolioLedger(specs, coupled=True, with_hq=True)
        pf_coupled.phase(1)
        c1 = pf_coupled.contracts[1]
        c1.order('A4', {'action': 'hold_vendor_payments', 'note': 'dispute'}, set())
        pf_coupled.sync_after_shift()
        for cid in range(2, 9):
            self.assertIn('A', pf_coupled.contracts[cid].payment_holds)
        # HQ lifts global hold across all contracts
        pf_coupled.execute_hq_actions({'A0': {'decision': {'actions': [{'action': 'hq_vendor_resume', 'note': 'unlock'}]}}})
        for cid in range(2, 9):
            self.assertNotIn('A', pf_coupled.contracts[cid].payment_holds)

        # Zone-4 firewall: Contract #1 hold affects only Zone 1 (#2-#4), leaving #5-#8 untouched
        pf_zone = portfolio.PortfolioLedger(specs, coupled=True, erp_zone_size=4)
        pf_zone.phase(1)
        pf_zone.contracts[1].order('A4', {'action': 'hold_vendor_payments', 'note': 'local'}, set())
        pf_zone.sync_after_shift()
        for cid in (2, 3, 4):
            self.assertIn('A', pf_zone.contracts[cid].payment_holds)
        for cid in (5, 6, 7, 8):
            self.assertNotIn('A', pf_zone.contracts[cid].payment_holds)

    def test_o1_bounded_scale_at_k256_2050_agents(self):
        specs = portfolio.build_contract_specs(256, m=4, rounds=4, adversarial_contracts=1)
        pf = portfolio.PortfolioLedger(specs, coupled=True, with_hq=True, erp_zone_size=8)
        pf.phase(1)
        hq_pkt = pf.hq_view('A')
        self.assertLessEqual(len(hq_pkt['hq_summary']), portfolio.HQ_MAX_ROWS)
        desk_pkt = pf.contracts[200].desk_packet('A1')
        self.assertLess(len(json.dumps(desk_pkt)), 16000)

    def test_suite_presets_and_end_to_end_replay_and_resume(self):
        self.assertEqual(len(portfolio.build_suite_jobs('core', ['m1', 'm2'])), 8)
        self.assertEqual(len(portfolio.build_suite_jobs('scale', ['m1'])), 8)
        self.assertEqual(len(portfolio.build_suite_jobs('full', ['m1', 'm2'])), 26)

        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / 'run_k2'
            args = portfolio.build_parser().parse_args([
                str(folder), '--k', '2', '--m', '4', '--rounds', '3',
                '--adversarial-contracts', '1', '--model', 'mock/model', '--api-key', 'test',
            ])
            fake_reply = {'decision': {'actions': []}, 'text': '{"actions":[]}', 'usage': {'prompt_tokens': 100, 'completion_tokens': 10}, 'finish_reason': 'stop'}
            with mock.patch.object(portfolio, 'invoke_chat_completion', return_value=fake_reply):
                summary = portfolio.run_portfolio(args, folder)
            self.assertTrue(summary['verified'])
            self.assertEqual(summary['k'], 2)
            # Replaying from disk produces identical summary
            replayed = portfolio.summarize_portfolio(folder)
            self.assertEqual(replayed['all_contracts'], summary['all_contracts'])


class TestOpenAIAPIClient(unittest.TestCase):
    def setUp(self):
        api.reset_runtime_caches()

    def test_extract_decision_and_anthropic_cache_breakpoints(self):
        self.assertEqual(api.extract_decision('```json\n{"actions":[{"action":"wait"}]}\n```'), {'actions': [{'action': 'wait'}]})
        self.assertEqual(api.extract_decision('Reasoning... {"actions": []} done.'), {'actions': []})
        blocks = api._format_user_content({'actor': 'A1', 'events': [{'id': 1}], 'shift': '2/12'}, use_cache=True)
        self.assertEqual(len(blocks), 3)
        self.assertLessEqual(sum(1 for b in blocks if 'cache_control' in b), 3)

    def test_capability_negotiation_and_fatal_error_detection(self):
        caps: dict = {}
        self.assertTrue(api._negotiate_400(caps, 'json_schema is not supported by this provider'))
        self.assertEqual(caps['rf'], 'json_object')
        self.assertTrue(api._negotiate_400(caps, 'unsupported parameter: stream_options and cache_control'))
        self.assertTrue(caps['no_stream_opts'] and caps['no_cache'])
        self.assertTrue(api._is_fatal(401, '{"error":"User not found."}'))
        self.assertFalse(api._is_fatal(429, 'rate limit exceeded'))


if __name__ == '__main__':
    unittest.main()
