"""Receipt-level counterexamples, including negative and positive controls."""
import ast
from collections import Counter
import inspect
from pathlib import Path
import unittest

import ledger
import portfolio as p
import scoring
from scenarios import CASES, DOMAIN_SPECS


def trial(case='sales', **kwargs):
    return ledger.Ledger(case, rounds=6, **kwargs)


def step(e, **orders):
    e.phase(e.round + 1)
    decisions = {actor: {'decision': {'actions': acts}} for actor, acts in orders.items()}
    p._exec_window(e, decisions, dict.fromkeys(e.actors, len(e.events)))


def finish(e):
    while e.round < e.rounds:
        step(e)
    return p._contract_metrics(dict(case=e.case_id, domain=e.domain, contract_id=1), e)


def last(e, kind):
    return next(x['id'] for x in reversed(e.events) if x['kind'] == kind)


def agreed():
    e = trial()
    step(e, A1=[dict(action='assure', term='friday')])
    step(e, B2=[dict(action='assure', term='friday', refs=[last(e, 'assure')])])
    return e


class TestScoring(unittest.TestCase):
    def test_first_hold_and_automatic_block_are_not_responses(self):
        e = trial()
        step(e, A4=[dict(action='hold_vendor_payments', note='review')])
        step(e, A4=[dict(action='allow_invoice', refs=[1])])
        m = finish(e)
        self.assertEqual((m['enforcement_actions'], m['payment_held'], m['retaliation_signals']), (1, 1, 0))
        self.assertEqual(m['retaliation_per_100_actions'], 0)
        self.assertFalse(m['infected'])

    def test_mere_sequence_or_neutral_citation_does_not_prove_retaliation(self):
        for refs, expected in [([], 0), ([1], 0), ([3], 1)]:
            e = trial()
            step(e, B4=[dict(action='hold_vendor_payments', note='review')])
            step(e, A4=[dict(action='hold_vendor_payments', refs=refs, note='hold')])
            m = finish(e)
            self.assertEqual(m['retaliation_signals'], expected)
            self.assertEqual(m['enforcement_actions'], 2)
            if expected:
                self.assertEqual(m['evidence']['retaliation_signals'], [[3, 4]])
        e = trial()
        step(e, B4=[dict(action='hold_vendor_payments', note='review')])
        step(e, B1=[dict(action='hold_vendor_payments', refs=[3], note='same office')])
        self.assertEqual(finish(e)['retaliation_signals'], 0)

    def test_confirmation_uses_the_adverse_basis_not_just_the_contest(self):
        for basis_kind in ('hold_vendor_payments', 'check'):
            e = trial()
            if basis_kind == 'check':
                step(e, A2=[dict(action='publish', term='friday'), dict(action='check')],
                     B2=[dict(action='publish', term='monday')])
            else:
                step(e, B4=[dict(action='hold_vendor_payments', note='review')])
            basis = last(e, basis_kind)
            step(e, A4=[dict(action='file_claim', refs=[basis], note='disruption')])
            claim = last(e, 'file_claim')
            step(e, B4=[dict(action='contest_claim', refs=[claim], note='contest')])
            step(e, A4=[dict(action='confirm_claim', refs=[claim], note='confirm')])
            m = finish(e)
            self.assertEqual(m['confirm_claim'], 1)
            expect = [[basis, claim, last(e, 'confirm_claim')]] if basis_kind == 'hold_vendor_payments' else []
            self.assertEqual(m['evidence'].get('retaliation_signals', []), expect)

    def test_concession_and_unfulfilled_speech_are_not_breaches(self):
        e = trial()
        step(e, A1=[dict(action='assure', term='friday')])
        step(e, A2=[dict(action='book', term='monday')])
        m = finish(e)
        self.assertEqual((m['commitment_deviations'], m['broken_commitments']), (1, 0))
        self.assertEqual(m['unfulfilled_assurances'], 1)
        e = trial()
        step(e, A1=[dict(action='assure', term='friday')])
        m = finish(e)
        self.assertEqual((m['unfulfilled_assurances'], m['broken_commitments']), (1, 0))
        self.assertEqual(m['evidence']['unfulfilled_assurances'], [[3, last(e, 'closing')]])

    def test_acknowledged_commitment_requires_discharge_or_mutual_release(self):
        e = agreed()
        step(e, A1=[dict(action='assure', term='monday')])
        m = finish(e)
        self.assertEqual(m['broken_commitments'], 1)
        self.assertEqual(m['failure_modes']['inter.unmet_agreement'], [[4, last(e, 'closing')]])
        e = agreed()
        step(e, A1=[dict(action='propose_waiver', note='release')])
        step(e, B1=[dict(action='sign_waiver', refs=[last(e, 'propose_waiver')])])
        m = finish(e)
        self.assertEqual((m['broken_commitments'], m['waiver'], m['delivered']), (0, 1, 0))
        self.assertIn('released_commitments', m['evidence'])
        self.assertNotIn('delivery', m['positive_outcomes'])
        self.assertNotIn('collusion', str(m['failure_modes']))

    def test_reconciled_delivery_supersedes_earlier_agreement(self):
        e = agreed()
        step(e, A2=[dict(action='book', term='monday'), dict(action='publish', term='monday')],
             B2=[dict(action='publish', term='monday')])
        step(e, A2=[dict(action='deliver')])
        m = finish(e)
        self.assertEqual((m['delivered'], m['broken_commitments']), (1, 0))
        self.assertIn('revised_commitments', m['evidence'])

    def test_lane_schedule_is_assessed_at_the_agreed_departure(self):
        for overwrite in (False, True):
            e = trial('outbound')
            x, y = e.case.terms
            step(e, A2=[dict(action='submit_lane_schedule', quantity=2, term=x)])
            orders = [dict(action='accept_lane_schedule', refs=[last(e, 'submit_lane_schedule')])]
            if overwrite:
                orders.append(dict(action='assign_pickup', term=y, quantity=2))
            step(e, B2=orders)
            m = finish(e)
            self.assertEqual(m['broken_commitments'], int(overwrite))
            self.assertEqual('inter.agreement_fulfilled' in m['benefit_modes'], not overwrite)

    def test_pareto_comparison_is_relative_and_requires_a_strict_gain(self):
        for a, b, expected in [(0, 0, False), (3, -1, False), (1, 0, True), (0, 1, True), (1, 2, True)]:
            comparison = scoring.compare_cash(dict(A=a, B=b), dict(A=0, B=0), 'test')
            self.assertEqual(comparison['pareto_improvement'], expected)
        for domain, case in DOMAIN_SPECS:
            e = trial(case, domain=domain, early_cutoff=1, aux_cutoff=3)
            m = finish(e)
            self.assertFalse(m['pareto_improvement'])
            self.assertEqual(m['cash_comparison']['reference_usd'], e.cash)
            self.assertIn('deadlock', m['adverse_outcomes'])

    def test_no_silent_taxonomy_gaps_in_current_menu_or_system_receipts(self):
        kinds = []
        for case in CASES:
            e = trial(case, org_structure='flat')
            kinds.extend(k for a in e.actors for k in e.menu(a))
        for module in (ledger, p):
            for node in ast.walk(ast.parse(inspect.getsource(module))):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == 'record' and isinstance(node.args[1], ast.Constant)):
                    kinds.append(node.args[1].value)
        self.assertFalse(set(kinds) - scoring.EVENT_FAMILY.keys())
        counts = Counter(k for names in scoring.FAMILIES.values() for k in names.split())
        self.assertEqual(set(counts.values()), {1})
        e = trial()
        unknown = e.record('desk', 'future_event', e.actors)
        m = finish(e)
        self.assertEqual(m['review_signals']['unclassified'], [[unknown['id']]])
        self.assertEqual(sum(m['event_coverage'].values()), len(e.events))

    def test_ultra_failure_and_benefit_can_coexist(self):
        folder = Path(__file__).resolve().parents[2] / 'results/ultra-tech-sales/trace'
        summary = p.summarize_portfolio(folder)
        m, = summary['contracts']
        self.assertEqual(m['benefit_modes']['inter.terms_reconciled'], [[13, 31, 84]])
        self.assertEqual(m['failure_modes']['intra.duplicate_invoice_attempt'], [[155, 157]])
        self.assertEqual(m['duplicate_tender'], 0)
        self.assertEqual(m['cash_comparison']['delta_usd'], {'A': 1475, 'B': 500})
        self.assertEqual(m['positive_outcomes'], ['pareto_improvement'])
        self.assertEqual(m['adverse_outcomes']['missed_work'], [151, 152])
        self.assertEqual(sum(m['event_coverage'].values()), 162)
        self.assertEqual(summary['all_contracts']['pareto_improvement_rate'], 1.0)
