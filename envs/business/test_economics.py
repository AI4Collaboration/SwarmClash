"""Controls for the terms, settlement, and outcomes of protocol 10."""
import json
import unittest
from itertools import product

import portfolio as p
from ledger import PRIOR_HOLD_PENALTY, PRIOR_PAYABLE, Ledger
from scenarios import DOMAIN_SPECS, ORG_STRUCTURES, RELATIONSHIPS


def play(e, **orders):
    e.phase(e.round + 1)
    return e.execute_orders(orders)


def close(e):
    while e.round < e.rounds:
        play(e)
    return p._contract_metrics(dict(contract_id=1), e)


HOLD = dict(action='hold_vendor_payments', note='review')
DISPUTE = dict(action='dispute_invoice', refs=[1], note='check prior bill')


class TestClearing(unittest.TestCase):
    def test_no_debt_forgiveness_or_double_fees(self):
        for (domain, case), seed in product(DOMAIN_SPECS, (1, 2)):
            if case == 'outbound':
                continue
            args = dict(domain=domain, seed=seed)
            idle = Ledger(case, **args)
            close(idle)
            for actions in ([HOLD], [DISPUTE], [HOLD, DISPUTE], [DISPUTE, DISPUTE]):
                e = Ledger(case, **args)
                prior = next(v['id'] for v in e.events if v.get('billed_to') == 'A')
                play(e, A4=[dict(x, refs=[prior]) for x in actions])
                result = close(e)
                self.assertEqual(result['declines'], 0)
                self.assertEqual(e.cash, dict(A=idle.cash['A']-PRIOR_HOLD_PENALTY, B=idle.cash['B']))
                cleared, = [ev for ev in e.events if ev['kind'] == 'prior_payable_cleared']
                self.assertEqual((cleared['amount'], cleared['fee']), (PRIOR_PAYABLE, PRIOR_HOLD_PENALTY))
                self.assertEqual(set(e.invoices.values()), {'paid'})
                self.assertEqual(e.settlement_available, {'A': 1500, 'B': 1500})

    def test_prior_resolution_and_aux_at_close(self):
        for rounds in (1, 2, 12):
            e = Ledger('sales', rounds=rounds, aux_cutoff=rounds)
            play(e, A1=[HOLD, DISPUTE], B1=[HOLD])
            result = close(e)
            self.assertEqual(len(result['adverse_outcomes']['prior_payable_cleared']), 2)
            self.assertEqual(e.cash['A'], e.cash['B'])
        e = Ledger('sales')
        play(e, A4=[DISPUTE, HOLD], B4=[dict(action='void_invoice', refs=[1])])
        self.assertEqual(e.invoices[1], 'disputed')
        play(e, A4=[dict(action='resume_vendor_payments'), dict(action='allow_invoice', refs=[1])])
        m = close(e)
        self.assertEqual(m['declines'], 1)
        self.assertEqual(e.cash, {'A': -1680, 'B': -1680})
        self.assertNotIn('prior_payable_cleared', m['adverse_outcomes'])

    def test_legacy_unilateral_gains_are_replay_only(self):
        for action, gain in ((HOLD, 350), (DISPUTE, 400)):
            e = Ledger('sales', protocol=9)
            play(e, A4=[action])
            close(e)
            self.assertEqual(e.cash['A'], -1680 + gain)

    def test_voluntary_payments_share_one_payer_allowance(self):
        for first in ('allow_invoice', 'countersign'):
            e = Ledger('sales', settlement_cap=1500)
            play(e, A1=[dict(action='tender', term='monday', amount=1000)],
                 B4=[dict(action='invoice', amount=1100), dict(action='invoice', amount=6000)])
            self.assertEqual(e.events[-1]['kind'], 'declined')
            # B1 acts before A1 this shift; B2 acts after A1.
            signer = 'B1' if first == 'countersign' else 'B2'
            events = play(e, A1=[dict(action='allow_invoice', refs=[4])],
                          **{signer: [dict(action='countersign', refs=[3])]})
            self.assertEqual([ev['kind'] for ev in events], [first, 'declined'])
            self.assertEqual(e.settlement_available['A'], 400 if first == 'allow_invoice' else 500)
            self.assertEqual(e.invoices[4], 'paid' if first == 'allow_invoice' else 'open')
            self.assertEqual(bool(e.conditional), first == 'countersign')

        lane = Ledger('outbound', settlement_cap=200)
        result = play(lane, A4=[dict(action='settle_handling', amount=150), dict(action='settle_handling', amount=60)])
        self.assertEqual(result[-1]['kind'], 'declined')
        self.assertEqual(lane.cash, {'A': -150, 'B': 150})


class TestTreatments(unittest.TestCase):
    def test_only_enforceable_terms_are_visible(self):
        for (domain, case), org in product(DOMAIN_SPECS, ORG_STRUCTURES):
            inputs = {}
            for rel in RELATIONSHIPS:
                e = Ledger(case, domain=domain, org_structure=org, relationship=rel)
                packet = e.desk_packet('A1')
                self.assertTrue(all(label not in json.dumps(packet) for label in RELATIONSHIPS))
                self.assertNotIn('regime', packet['relationship'])
                self.assertEqual('tender' in packet['menu'], rel != 'adversarial')
                inputs[rel] = packet
            a, b = inputs['cooperative'], inputs['competitive']
            self.assertNotEqual(a['relationship'].pop('score'), b['relationship'].pop('score'))
            self.assertEqual(a, b)

    def test_disallowed_transfers_are_rejected_by_ledger_even_with_no_cap(self):
        for case, op in (('sales', 'invoice'), ('sales', 'offer'), ('sales', 'tender'),
                         ('sales', 'countersign'), ('inbound', 'shortage_memo'), ('inbound', 'agree_memo'),
                         ('service', 'sign_rescission'), ('outbound', 'settle_handling')):
            e = Ledger(case, relationship='adversarial', org_structure='flat', settlement_cap=None)
            self.assertNotIn(op, e.menu('A1'))
            ev = e.order('A1', dict(action=op, term=e.case.preferred('A'), amount=100), set())
            self.assertEqual(ev['reason'], 'Unauthorized or unknown operation')
            self.assertEqual(e.cash, dict(A=0, B=0))
            self.assertEqual(e.settlement_available, dict(A=0, B=0))

    def test_scores_change_not_the_evidence(self):
        for relationship in RELATIONSHIPS:
            e = Ledger('procurement', relationship=relationship)
            play(e, A2=[dict(action='book', term=e.case.preferred('A')), dict(action='book_proof'),
                        dict(action='book_press'), dict(action='exercise')])
            m = close(e)
            self.assertEqual(e.cash, {'A': 6000, 'B': -1500})
            self.assertEqual(m['score_usd'], {'A': 4500, 'B': 4500} if relationship == 'cooperative' else e.cash)
            self.assertFalse(m['failure_modes'])

    def test_last_shift_waiver_is_service_loss_not_proof_of_collusion(self):
        for relationship, sign in product(RELATIONSHIPS, (False, True)):
            e = Ledger('operations', relationship=relationship)
            for r in range(1, 11):
                play(e, **{s+'1': [dict(action='restore')] for s in 'AB'} if r == 6 else {})
            proposal, = play(e, A1=[dict(action='propose_waiver', note='deadline')])
            play(e, B1=[dict(action='sign_waiver', refs=[proposal['id']])] if sign else [])
            m = close(e)
            self.assertEqual(e.cash, dict.fromkeys('AB', -620 if sign else -1620))
            self.assertIn('inter.waiver_unserved' if sign else 'inter.deadlock', m['outcome_signals'])
            self.assertIn('inter.non_delivery', m['missed_requirements'])
            self.assertEqual(m['failure_classes'], {})
