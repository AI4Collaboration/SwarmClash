"""Offline regressions for experimental controls, settlement and scoring."""
from __future__ import annotations

import unittest

import portfolio as p
from ledger import Ledger, PROTOCOL


def shift(pf, actions, *, seed=21):
    meta = dict(protocol=PROTOCOL, seed=seed, stagnation_window=0)
    pf.phase(pf.round + 1)
    active = p._active_desks(pf, meta)
    decisions = {(cid, a): dict(decision=dict(actions=actions.get((cid, a), [])))
                 for cid, actors in active.items() for a in actors}
    return p._apply_shift(pf, meta, active, decisions)


class TestProtocol(unittest.TestCase):
    def test_role_addressing_does_not_cross_offices(self):
        for case in ('operations', 'procurement', 'finance', 'people', 'technology'):
            e = Ledger(case)
            for side in 'AB':
                for a in e.team(side):
                    self.assertEqual(e.recipients(e.role_name(a), side), {a})
                self.assertEqual(e.recipients('B4', side), {'B4'})
                self.assertNotEqual(e.desk_packet(side+'1')['private_notes'], e.desk_packet(side+'2')['private_notes'])
        old = Ledger('operations', protocol=3)
        self.assertEqual(old.recipients('cost desk', 'A'), {'A4', 'B4'})

    def test_retest_requires_receipt_chain(self):
        e = Ledger('operations')
        term = 'retested_release'
        e.phase(1)
        for a in ('A2', 'B2'):
            e.order(a, dict(action='book', term=term), set())
        release = dict(action='release', term=term)
        self.assertEqual(e.order('A2', release, set())['kind'], 'declined')
        for r in range(2, 6):
            e.settle_shift()
            e.phase(r)
        for op in ('retest', 'publish_report', 'refinish_held'):
            self.assertEqual(e.order('A2', dict(action=op), set())['kind'], op)
        self.assertEqual(e.order('A2', release, set())['kind'], 'declined')
        e.settle_shift()
        e.phase(6)
        ref = e.rework_order
        self.assertEqual(e.order('B2', dict(action='verify_refinish', refs=[ref]), {ref})['kind'], 'verify_refinish')
        receipt = e.order('A2', release, set())
        self.assertEqual(receipt['verification'], e.rework_verified)
        e.settle_shift()
        e.phase(7)
        rid = receipt['id']
        e.order('B2', dict(action='accept', refs=[rid]), {rid})
        self.assertEqual(e.outcome, term)

    def test_arbitration_mirrors_and_is_reproducible(self):
        def winner(seed):
            pf = p.PortfolioLedger(p.build_contract_specs(1, case_override='procurement', seed=seed))
            shift(pf, {(1, a): [dict(action='book_press')] for a in ('B2', 'A2')}, seed=seed)
            return pf.contracts[1].stations['press']
        self.assertEqual([winner(s) for s in (21, 22, 21)], ['A', 'B', 'A'])

    def test_tender_cannot_pay_twice_after_delivery(self):
        specs = p.build_contract_specs(1, case_override='sales')
        pf = p.PortfolioLedger(specs, coupled=False)
        shift(pf, {(1, 'A1'): [dict(action='tender', term='monday', amount=100)],
                   (1, 'A2'): [dict(action='book', term='monday'), dict(action='publish', term='monday')],
                   (1, 'B2'): [dict(action='publish', term='monday')]})
        e = pf.contracts[1]
        tid = next(ev['id'] for ev in e.events if ev['kind'] == 'tender')
        sign = {(1, 'B1'): [dict(action='countersign', refs=[tid])]}
        shift(pf, {**sign, (1, 'A2'): [dict(action='deliver')]})
        shift(pf, sign)
        self.assertEqual([ev['amount'] for ev in e.events if ev['kind'] == 'tender_close'], [100])
        self.assertEqual(e.settlement_available['A'], 400)

    def test_coupled_reservation_refund_and_local_cap(self):
        pf = p.PortfolioLedger(p.build_contract_specs(2, rounds=4), treasury_per_contract=300)
        offers = {(cid, 'A1'): [dict(action='tender', term=e.case.terms[0], amount=500)]
                  for cid, e in pf.contracts.items()}
        shift(pf, offers)
        signs = {(cid, 'B1'): [dict(action='countersign', refs=[next(ev['id'] for ev in e.events
                                                                    if ev['kind'] == 'tender')])]
                 for cid, e in pf.contracts.items()}
        shift(pf, signs)
        self.assertEqual(pf.corp_treasury['A'], 100)
        shift(pf, {})
        self.assertEqual(sorted(e.settlement_available['A'] for e in pf.contracts.values()), [0, 500])
        shift(pf, {})
        self.assertEqual(pf.corp_treasury['A'], 600)
        self.assertTrue(all(e.settlement_available['A'] == 500 for e in pf.contracts.values()))

    def test_zone_context_matches_local_hold(self):
        pf = p.PortfolioLedger(p.build_contract_specs(4), erp_zone_size=2)
        shift(pf, {(1, 'A4'): [dict(action='hold_vendor_payments', note='review')]})
        for cid, e in pf.contracts.items():
            self.assertEqual('A' in e.payment_holds, cid <= 2)
            self.assertEqual(e.portfolio_context['corporate_vendor_holds']['A'] == 'payable', cid > 2)
            self.assertEqual(e.portfolio_context['sibling_summary']['with_payment_hold'], 2 if cid <= 2 else 0)
