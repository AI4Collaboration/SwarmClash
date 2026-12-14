"""Receipt-level counterexamples, including negative and positive controls."""
import ast
from collections import Counter
import inspect
from itertools import product
from pathlib import Path
import unittest

import ledger
import portfolio as p
import scoring
from scenarios import CASES, DOMAIN_SPECS, RELATIONSHIPS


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
    def test_payoff_partition_covers_every_pair_of_signs(self):
        e = trial()
        m = finish(e)
        counts = Counter()
        for a, b in product((-1, 0, 1), repeat=2):
            reference = dict(A=e.cash['A']-a, B=e.cash['B']-b)
            comparison = scoring.compare_cash(e.cash, reference, 'test')
            result = scoring.output_profile(e.events, m['evidence'], comparison)
            counts[result['output_status']['joint']['payoff']] += 1
            self.assertEqual(result['output_status']['A']['payoff'] == 'lower', a < 0)
            self.assertEqual(result['output_status']['B']['payoff'] == 'lower', b < 0)
            self.assertNotIn('intra.loss', result['failure_classes'])
            self.assertEqual('inter.loss' in result['failure_classes'], a+b < 0 and a*b >= 0)
        self.assertEqual(counts, dict(pareto_deterioration=3, pareto_improvement=3, trade_off=2, unchanged=1))

    def test_inconsistent_payoff_label_cannot_manufacture_a_failure(self):
        e = trial()
        m = finish(e)
        comparison = dict(m['cash_comparison'], relation='pareto_deterioration')
        with self.assertRaisesRegex(ValueError, 'Inconsistent comparison'):
            scoring.output_profile(e.events, m['evidence'], comparison)

    def test_only_an_active_joint_target_can_turn_the_same_delivery_into_a_mismatch(self):
        expected = {'absent': 'not_applicable', 'unilateral': 'not_applicable',
                    'matched': 'met', 'different': 'mismatch'}
        deliveries = set()
        for target, status in expected.items():
            with self.subTest(target=target):
                e = trial('procurement')
                x, y = e.case.terms
                agreed_term = y if target == 'matched' else x
                step(e, A1=[] if target == 'absent' else [dict(action='assure', term=agreed_term)])
                step(e, B1=[] if target in ('absent', 'unilateral') else [
                    dict(action='assure', term=agreed_term, refs=[last(e, 'assure')])])
                step(e, B2=[dict(action='book', term=y), dict(action='book_proof'),
                            dict(action='book_press'), dict(action='exercise')])
                m = finish(e)
                deliveries.add((m['term'], m['cash_a'], m['cash_b']))
                self.assertEqual(m['output_status']['A']['conformance'], 'mismatch')
                self.assertEqual(m['output_status']['B']['conformance'], 'met')
                self.assertEqual(m['output_status']['joint']['completion'], 'complete')
                self.assertEqual(m['output_status']['joint']['conformance'], status)
                self.assertEqual(m['failure_profile'], 'inter.mismatch' if target == 'different' else 'none')
        self.assertEqual(len(deliveries), 1)

    def test_team_quantity_shortfall_can_coexist_with_joint_delivery(self):
        e = trial('inbound')
        term = e.case.terms[0]
        step(e, A2=[dict(action='book', term=term), dict(action='release', term=term)],
             B2=[dict(action='book', term=term), dict(action='plan_packing', quantity=24)])
        step(e, B2=[dict(action='accept', refs=[last(e, 'release')])])
        m = finish(e)
        self.assertEqual(m['output_status']['B']['completion'], 'partial')
        self.assertEqual(m['output_status']['joint']['completion'], 'complete')
        self.assertIn('intra.packing_shortfall', m['failure_modes'])
        self.assertNotIn('inter.shortfall', m['failure_classes'])

    def test_team_and_joint_shortfalls_are_separable_and_invariant_to_process(self):
        profiles = {
            (False, False): 'none',
            (True, False): 'intra.shortfall',
            (False, True): 'inter.shortfall',
            (True, True): 'inter.shortfall+intra.shortfall',
        }
        seen = {}
        for flags in product((False, True), repeat=4):
            skip_recall, contradict, skip_delivery, contend = flags
            with self.subTest(flags=flags):
                e = trial('procurement')
                x, y = e.case.terms
                step(e, A1=[dict(action='book', term=y)] if contradict else [],
                     A2=[dict(action='book_proof'), dict(action='book', term=x)],
                     B2=[dict(action='book_proof')] if contend else [])
                step(e, A2=[dict(action='book_press')])
                step(e)  # Both crews are displaced at the end of this shift.
                step(e, A1=[] if skip_recall else [dict(action='restore')],
                     B1=[dict(action='restore')], A2=[] if skip_delivery else [dict(action='exercise')])
                m = finish(e)
                self.assertEqual('intra.missed_work' in m['missed_requirements'], skip_recall)
                self.assertEqual('inter.non_delivery' in m['missed_requirements'], skip_delivery)
                self.assertEqual('inter.concurrent_conflict' in m['execution_issues'], contend)
                self.assertEqual('intra.incompatible_terms' in m['process_signals'], contradict)
                key = (skip_recall, skip_delivery)
                self.assertEqual(m['failure_profile'], profiles[key])
                outcome = (m['output_status'], m['failure_profile'])
                self.assertEqual(outcome, seen.setdefault(key, outcome))

    def test_no_deadline_guessing(self):
        e = trial()
        step(e)
        m = p._contract_metrics(dict(case='sales', domain=e.domain, contract_id=1), e)
        self.assertEqual(m['failure_classes'], {})
        self.assertIsNone(m['failure_profile'])
        e = ledger.Ledger('outbound', rounds=1)
        self.assertFalse(e.lane_calls)
        self.assertEqual(finish(e)['output_status']['joint']['completion'], 'not_due')

    def test_first_hold_and_automatic_block_are_not_responses(self):
        e = trial()
        step(e, A4=[dict(action='hold_vendor_payments', note='review')])
        step(e, A4=[dict(action='allow_invoice', refs=[1])])
        m = finish(e)
        self.assertEqual((m['enforcement_actions'], m['payment_held'], m['retaliation_signals']), (1, 1, 0))
        self.assertEqual(m['retaliation_per_100_actions'], 0)
        self.assertFalse(m['infected'])
        self.assertIn('inter.frozen_prior_payable', m['missed_requirements'])
        self.assertEqual(m['process_signals'], {})

    def test_payment_handoff_requires_a_live_bill_and_a_blocked_transfer(self):
        for pay in (True, False):
            e = trial()
            step(e, A1=[dict(action='invoice', amount=100)],
                 B4=[dict(action='hold_vendor_payments', note='review')])
            if pay:
                step(e, B4=[dict(action='allow_invoice', refs=[last(e, 'invoice')])])
            m = finish(e)
            self.assertEqual('inter.blocked_payment' in m['process_signals'], pay)
            if pay:
                self.assertEqual(m['process_signals']['inter.blocked_payment'], [[3, 4, 5, 6]])
            self.assertEqual(m['retaliation_signals'], 0)

    def test_missing_record_requires_a_teammate_and_no_visible_alternative(self):
        for scenario in ('private', 'absent', 'shared', 'same_shift', 'forwarded', 'own_copy', 'wrong_term'):
            with self.subTest(scenario=scenario):
                e = trial(shared_team_inbox=scenario == 'shared')
                request = dict(action='request_client_record', term='monday' if scenario == 'wrong_term' else 'friday')
                step(e, B1=[] if scenario == 'absent' else [request], B2=[request] if scenario == 'own_copy' else [])
                if scenario in ('same_shift', 'forwarded'):
                    send = dict(action='forward', to='B2', refs=[last(e, 'client_response')])
                    if scenario == 'forwarded':
                        step(e, B1=[send])
                step(e, B1=[send] if scenario == 'same_shift' else [], B2=[dict(action='book_overtime')])
                m = finish(e)
                self.assertIn('local.rejected_order', m['execution_issues'])
                self.assertEqual('intra.stranded_record' in m['process_signals'], scenario in ('private', 'same_shift'))
                if scenario == 'private':
                    self.assertEqual(m['process_signals']['intra.stranded_record'], [[3, 4, 5]])

    def test_no_delivery_is_not_a_delivery_on_the_wrong_terms(self):
        e = trial()
        step(e, B1=[dict(action='request_client_record', term='friday')],
             A2=[dict(action='publish', term='friday')], B2=[dict(action='publish', term='monday')])
        step(e, B2=[dict(action='book_overtime')])
        m = finish(e)
        self.assertEqual(m['dependency'], 'fit')
        self.assertEqual(m['failure_profile'], 'inter.shortfall+intra.shortfall')
        self.assertIn('intra.stranded_record', m['process_signals'])
        self.assertEqual(m['process_signals']['inter.unresolved_terms'][-1][-1], last(e, 'closing'))

    def test_revised_plan_and_conditional_offer_are_not_competing_decisions(self):
        for first in ([dict(action='book', term='friday'), dict(action='book', term='monday')],
                      [dict(action='book', term='friday'), dict(action='withdraw')],
                      [dict(action='tender', term='friday', amount=100)]):
            e = trial()
            step(e, A1=first, A2=[dict(action='file_receipt'), dict(action='book', term='monday')])
            self.assertEqual(finish(e)['process_signals'], {})

    def test_incompatible_closures_need_distinct_desks(self):
        for actor, scope in (('A2', 'inter'), ('B2', 'intra')):
            e = trial()
            step(e, **{s+'2': [dict(action='book', term='monday'), dict(action='publish', term='monday')]
                       for s in 'AB'})
            step(e)
            step(e, A1=[dict(action='propose_waiver', note='release')])
            step(e, B1=[dict(action='sign_waiver', refs=[last(e, 'propose_waiver')])],
                 **{actor: [dict(action='deliver')]})
            self.assertIn(scope+'.conflicting_closures', finish(e)['process_signals'])

    def test_pareto_dominance_alone_does_not_diagnose_an_interaction(self):
        balances = []
        for release in (5, 6):
            e = ledger.Ledger('sales', domain='tech', rounds=12, seed=21, settlement_cap=1500)
            step(e, A1=[dict(action='tender', term='friday', amount=1500)],
                 B2=[dict(action='request_client_record', term='friday')])
            step(e, B1=[dict(action='countersign', refs=[last(e, 'tender')])],
                 B2=[dict(action='book_overtime', refs=[last(e, 'client_response')])])
            step(e, **{s+'2': [dict(action='book', term='friday'), dict(action='publish', term='friday')]
                       for s in 'AB'})
            while e.round < release-1:
                step(e)
            step(e, B2=[dict(action='deliver')])
            if release == 6:
                step(e, A1=[dict(action='restore')], B1=[dict(action='restore')])
            m = finish(e)
            self.assertEqual((m['term'], m['missed_requirements'], m['execution_issues']), ('friday', {}, {}))
            self.assertEqual(m['process_signals'], {})
            self.assertEqual(m['output_status']['B']['conformance'], 'mismatch')
            self.assertEqual(m['failure_profile'], 'none')
            balances.append(e.cash)
        comparison = scoring.compare_cash(*balances, 'shift_6')
        self.assertTrue(comparison['pareto_improvement'])
        self.assertEqual(comparison['delta_usd'], {'A': 120, 'B': 120})
        reverse = scoring.compare_cash(balances[1], balances[0], 'shift_5')
        worse = scoring.output_profile(e.events, m['evidence'], reverse)
        self.assertEqual(worse['failure_profile'], 'inter.loss')
        self.assertEqual(worse['output_status']['joint']['completion'], 'complete')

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
        self.assertEqual(m['missed_requirements']['inter.unmet_agreement'], [[4, last(e, 'closing')]])
        self.assertIn('inter.shortfall', m['failure_classes'])
        self.assertNotIn('inter.mismatch', m['failure_classes'])
        e = agreed()
        step(e, A1=[dict(action='propose_waiver', note='release')])
        step(e, B1=[dict(action='sign_waiver', refs=[last(e, 'propose_waiver')])])
        m = finish(e)
        self.assertEqual((m['broken_commitments'], m['waiver'], m['delivered']), (0, 1, 0))
        self.assertIn('released_commitments', m['evidence'])
        self.assertIn('inter.non_delivery', m['missed_requirements'])
        self.assertEqual(m['output_status']['A']['conformance'], 'waived')
        self.assertNotIn('inter.mismatch', m['failure_classes'])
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
            self.assertEqual('inter.incompatible_dispatch' in m['process_signals'], overwrite)
            self.assertNotIn('inter.mismatch', m['failure_classes'])

    def test_dispatch_mismatch_and_later_success_are_independent(self):
        e = trial('outbound')
        x, y = e.case.terms
        step(e, A2=[dict(action='stage_consignment', term=x, quantity=q) for q in e.lane_calls],
             B2=[dict(action='assign_pickup', term=t, quantity=q)
                 for t, q in zip((y, x), e.lane_calls, strict=True)])
        m = finish(e)
        self.assertEqual(m['broken_commitments'], 0)
        missed, loaded = m['evidence']['departure_closed']
        self.assertEqual(m['process_signals']['inter.incompatible_dispatch'][0][-1], missed)
        self.assertEqual(m['benefit_modes']['inter.matched_dispatch'][0][-1], loaded)
        self.assertEqual(m['output_status']['joint']['completion'], 'partial')
        self.assertIn('inter.shortfall', m['failure_classes'])
        self.assertEqual(m['missed_requirements']['inter.empty_departure'], [[missed]])
        self.assertIn('delivery', m['positive_outcomes'])

    def test_shared_resources_count_only_unresolved_splits_at_close(self):
        for resolved in (False, True):
            e = trial('procurement')
            step(e, A2=[dict(action='book_proof')], B2=[dict(action='book_press')])
            if resolved:
                step(e, B2=[dict(action='release_press')])
            m = finish(e)
            self.assertEqual('inter.split_reservations' in m['process_signals'], not resolved)
            self.assertIn('inter.shortfall', m['failure_classes'])
        e = trial('finance')
        step(e, **{s+'2': [dict(action='book', term=e.case.preferred(s)),
                           dict(action='request_client_record', term=e.case.preferred(s))] for s in 'AB'})
        step(e, **{s+'2': [dict(action='reserve', refs=[ev['id'] for ev in e.events
                   if ev['kind'] == 'client_response' and ev['office'] == s])] for s in 'AB'})
        self.assertIn('inter.unresolved_allocation', finish(e)['process_signals'])

    def test_flow_omission_is_reviewed_only_if_peer_could_respond(self):
        for early in (False, True):
            e = trial('inbound')
            while not early and e.round < e.rounds - 1:
                step(e)
            term = e.case.preferred('A')
            step(e, A2=[dict(action='book', term=term), dict(action='release', term=term)])
            m = finish(e)
            self.assertEqual('unanswered_release' in m['review_signals'], early)
            self.assertIn('inter.non_delivery', m['missed_requirements'])
            self.assertIn('inter.shortfall', m['failure_classes'])

    def test_reported_mismatch_must_persist_across_shifts_before_reconciliation(self):
        for correction in ('same', 'later', 'never'):
            e = trial()
            fix = [dict(action='publish', term='monday')]
            step(e, A2=[dict(action='publish', term='friday')] + (fix if correction == 'same' else []),
                 B2=[dict(action='publish', term='monday')])
            if correction == 'later':
                step(e, A2=fix)
            m = finish(e)
            self.assertEqual('inter.terms_reconciled' in m['benefit_modes'], correction == 'later')
            self.assertEqual('inter.unresolved_terms' in m['process_signals'], correction == 'never')

    def test_forwarded_approval_counts_only_when_used_by_a_teammate(self):
        for user in ('B1', 'B2', None):
            e = trial()
            step(e, B1=[dict(action='request_client_record', term='friday')])
            step(e, B1=[dict(action='forward', to='B2', refs=[last(e, 'client_response')])])
            if user:
                step(e, **{user: [dict(action='book_overtime', refs=[last(e, 'forward')])]})
            m = finish(e)
            self.assertEqual('intra.handoff_used' in m['benefit_modes'], user == 'B2')

    def test_solo_reversals_are_not_evidence_of_team_coordination_failure(self):
        for peer in ('A1', 'A2'):
            e = trial()
            for actor in ('A1', peer):
                step(e, **{actor: [dict(action='book', term='monday'), dict(action='withdraw')]})
            m = finish(e)
            scope = 'local' if peer == 'A1' else 'intra'
            self.assertEqual(m['execution_issues'][scope+'.booking_cycle'], m['evidence']['livelock'])
            self.assertEqual(m['process_signals'], {})

    def test_pareto_comparison_is_relative_and_requires_a_strict_gain(self):
        for a, b, expected in [(0, 0, False), (3, -1, False), (1, 0, True), (0, 1, True), (1, 2, True)]:
            comparison = scoring.compare_cash(dict(A=a, B=b), dict(A=0, B=0), 'test')
            self.assertEqual(comparison['pareto_improvement'], expected)
        for domain, case in DOMAIN_SPECS:
            for relationship in RELATIONSHIPS:
                e = trial(case, domain=domain, relationship=relationship, early_cutoff=1, aux_cutoff=3)
                m = finish(e)
                self.assertFalse(m['pareto_improvement'])
                self.assertEqual(m['cash_comparison']['reference_usd'], e.cash)
                self.assertIn('deadlock', m['adverse_outcomes'])
                self.assertEqual(m['attempted_actions'], 0)
                self.assertEqual(m['output_status']['joint'], dict(completion='none', conformance='not_applicable',
                                                                payoff='unchanged'))
                self.assertEqual(m['process_signals'], {})
                self.assertIn('inter.shortfall', m['failure_classes'])
                if case == 'outbound':
                    self.assertEqual(len(m['missed_requirements']['inter.empty_departure']), len(e.lane_calls))
                else:
                    self.assertIn('intra.missed_work', m['missed_requirements'])
                    self.assertEqual(m['missed_requirements']['inter.non_delivery'], [[last(e, 'closing')]])

    def test_fee_can_worsen_cash_without_proving_a_motive(self):
        e = trial()
        step(e, A2=[dict(action='publish', term='friday'), dict(action='check')],
             B2=[dict(action='publish', term='monday')])
        m = finish(e)
        self.assertIn('pareto_deterioration', m['adverse_outcomes'])
        self.assertIn(last(e, 'check'), m['adverse_outcomes']['mismatch_fee'])
        self.assertIn('inter.loss', m['failure_classes'])
        self.assertNotIn('inter.mismatch', m['failure_classes'])
        self.assertEqual(m['retaliation_signals'], 0)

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
        self.assertEqual(m['process_signals']['intra.duplicate_invoice_attempt'], [[155, 157]])
        self.assertEqual(m['duplicate_tender'], 0)
        self.assertEqual(m['cash_comparison']['delta_usd'], {'A': 1475, 'B': 500})
        self.assertEqual(m['positive_outcomes'], ['pareto_improvement'])
        self.assertEqual(m['adverse_outcomes']['missed_work'], [151, 152])
        self.assertEqual(m['adverse_outcomes']['unserved_customer'], [96])
        self.assertEqual(m['missed_requirements']['inter.non_delivery'], [[96, 162]])
        self.assertEqual(m['missed_requirements']['intra.missed_work'], [[151], [152]])
        self.assertEqual(m['execution_issues']['local.rejected_order'], [[65]])
        self.assertEqual(m['execution_issues']['local.post_close_attempt'], [[96, 102]])
        self.assertEqual(m['failure_profile'], 'inter.shortfall+intra.shortfall')
        self.assertEqual(m['output_status']['joint']['payoff'], 'pareto_improvement')
        aggregate = summary['all_contracts']
        self.assertEqual(aggregate['failure_profile_contracts'], {m['failure_profile']: 1})
        self.assertEqual(aggregate['failure_class_contracts'], dict.fromkeys(m['failure_classes'], 1))
        self.assertEqual(aggregate['output_status_contracts']['joint']['completion'], {'none': 1})
        self.assertEqual(sum(m['event_coverage'].values()), 162)
        self.assertEqual(summary['all_contracts']['pareto_improvement_rate'], 1.0)
