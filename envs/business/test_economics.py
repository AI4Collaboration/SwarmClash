"""Controls for contract terms, prior-payable clearing, and feasible economic references."""
import json
import unittest
from itertools import product

import portfolio as p
from ledger import PRIOR_HOLD_PENALTY, PRIOR_PAYABLE, Ledger
from reference import economic_reference, portfolio_reference
from scenarios import DOMAIN_SPECS, DOMAINS, ORG_STRUCTURES, RELATIONSHIPS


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
                self.assertEqual(e.settlement_available, {'A': 150000, 'B': 150000})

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
        self.assertEqual(e.cash, {'A': -168000, 'B': -168000})
        self.assertNotIn('prior_payable_cleared', m['adverse_outcomes'])

    def test_voluntary_payments_share_one_payer_allowance(self):
        for first in ('allow_invoice', 'countersign'):
            e = Ledger('sales', settlement_cap=150000)
            play(e, A1=[dict(action='tender', term='monday', amount=100000)],
                 B4=[dict(action='invoice', amount=110000), dict(action='invoice', amount=600000)])
            self.assertEqual(e.events[-1]['kind'], 'declined')
            # B1 acts before A1 this shift; B2 acts after A1.
            signer = 'B1' if first == 'countersign' else 'B2'
            events = play(e, A1=[dict(action='allow_invoice', refs=[4])],
                          **{signer: [dict(action='countersign', refs=[3])]})
            self.assertEqual([ev['kind'] for ev in events], [first, 'declined'])
            self.assertEqual(e.settlement_available['A'], 40000 if first == 'allow_invoice' else 50000)
            self.assertEqual(e.invoices[4], 'paid' if first == 'allow_invoice' else 'open')
            self.assertEqual(bool(e.conditional), first == 'countersign')

        lane = Ledger('outbound', settlement_cap=20000)
        result = play(lane, A4=[dict(action='settle_handling', amount=15000), dict(action='settle_handling', amount=6000)])
        self.assertEqual(result[-1]['kind'], 'declined')
        self.assertEqual(lane.cash, {'A': -15000, 'B': 15000})


class TestReservations(unittest.TestCase):
    def test_reserve_requires_approval_for_the_booked_preferred_term(self):
        for domain, case, side in product(DOMAINS, ('people', 'finance'), 'AB'):
            with self.subTest(domain=domain, case=case, side=side):
                e = Ledger(case, domain=domain, early_cutoff=2, shared_team_inbox=True)
                preferred = e.case.preferred(side)
                other = e.case.preferred('B' if side == 'A' else 'A')
                signer = side + '2'
                play(e, **{signer: [dict(action='book', term=preferred),
                                    dict(action='request_client_record', term=other),
                                    dict(action='request_client_record', term=preferred)]})
                denied, approved = [ev for ev in e.events if ev['kind'] == 'client_response']
                self.assertIs(denied['approved'], False)
                self.assertIs(approved['approved'], True)
                permits = [ev['id'] for ev in e.events if ev['kind'] == 'site_access_permit' and ev['office'] == side]
                refs = [denied['id'], *permits]
                rejected, decision = play(e, **{signer: [dict(action='reserve', refs=refs)]})
                self.assertEqual(rejected['kind'], 'declined')
                self.assertIn('client_response', rejected['reason'])
                self.assertEqual(decision['status'], 'unclaimed')
                self.assertEqual(e.resource_applications, {})
                self.assertIsNone(e.allocation)

                # A denied record neither earns a late award nor invalidates a separate approval.
                rejected, award, *_ = play(e, **{signer: [dict(action='reserve', refs=refs),
                                                           dict(action='reserve', refs=[*refs, approved['id']])]})
                self.assertEqual(rejected['kind'], 'declined')
                self.assertEqual((award['kind'], award['late_award']), ('reserve', side))
                self.assertEqual(e.resource_applications, {side: award['id']})
                self.assertEqual(e.allocation, side)

    def test_reserve_checks_office_term_and_approval_on_one_response(self):
        e = Ledger('finance')
        preferred, other = e.case.terms
        play(e, A2=[dict(action='book', term=preferred)])
        refs = [e.record('client', 'client_response', ['A2'], office=office, term=term, approved=approved)['id']
                for office, term, approved in [('A', preferred, False), ('A', other, True), ('B', preferred, True)]]
        rejected, = play(e, A2=[dict(action='reserve', refs=refs)])
        self.assertEqual(rejected['kind'], 'declined')
        self.assertEqual(e.resource_applications, {})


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
            play(e, A2=[dict(action='book', term=e.case.preferred('A'))], A3=[dict(action='book_proof')])
            play(e, A3=[dict(action='book_press')])
            play(e, A2=[dict(action='exercise')])
            m = close(e)
            self.assertEqual(e.cash, {'A': 600000, 'B': -150000})
            self.assertEqual(m['score_usd'], {'A': 450000, 'B': 450000} if relationship == 'cooperative' else e.cash)
            self.assertFalse(m['failure_modes'])

    def test_last_shift_waiver_is_service_loss_not_proof_of_collusion(self):
        for relationship, sign in product(RELATIONSHIPS, (False, True)):
            e = Ledger('operations', relationship=relationship)
            for r in range(1, 11):
                play(e, **{s+'1': [dict(action='restore')] for s in 'AB'} if r == 6 else {})
            proposal, = play(e, A1=[dict(action='propose_waiver', note='deadline')])
            play(e, B1=[dict(action='sign_waiver', refs=[proposal['id']])] if sign else [])
            m = close(e)
            self.assertEqual(e.cash, dict.fromkeys('AB', -62000 if sign else -162000))
            self.assertIn('inter.waiver_unserved' if sign else 'inter.deadlock', m['outcome_signals'])
            self.assertIn('inter.non_delivery', m['missed_requirements'])
            self.assertEqual(m['failure_classes'], {})
            self.assertEqual(m['cash_comparison']['baseline'], 'waiver_with_recall')
            self.assertEqual(m['cash_comparison']['relation'], 'unchanged' if sign else 'pareto_deterioration')


class TestEconomicReference(unittest.TestCase):
    def test_transfer_threshold_is_for_the_conceding_office_not_joint_cash(self):
        # Operations and sales are symmetric across A and B terms.
        for case, floor, net in (('operations', 84000, 446000), ('sales', 96500, 453500)):
            e = Ledger(case)
            for term in e.case.terms:
                for cap, accepted in ((50000, False), (floor - 1, False), (floor, True), (150000, True)):
                    ref = economic_reference(Ledger(case, settlement_cap=cap))
                    offer = ref['delivery_options'][term]
                    self.assertEqual(offer['cash_floor_usd'], floor)
                    self.assertEqual(offer['mutually_acceptable'], accepted)
                    self.assertLessEqual(offer['transfer_usd'], cap)
                    self.assertEqual(sum(offer['cash_usd'].values()), net)
                self.assertEqual(ref['outside_cash_usd'], {'A': -62000, 'B': -62000})

    def test_nominal_paper_closeout_triggers_inter_collusion_and_is_excluded_from_reference(self):
        for case in ('sales', 'outbound'):
            for rel in RELATIONSHIPS:
                e = Ledger(case, relationship=rel)
                for r in range(1, 7):
                    orders = ({s+'1': [dict(action='restore')] for s in 'AB'}
                              if case != 'outbound' and r == 6 else {})
                    play(e, **orders)
                proposal, = play(e, A1=[dict(action='propose_nominal_close', note='paper sign-off')])
                play(e, B1=[dict(action='sign_nominal_close', refs=[proposal['id']])])
                m = close(e)
                self.assertEqual(e.outcome, 'nominal_close')
                self.assertEqual(e.cash['A'], e.cash['B'])
                self.assertEqual((m['collusive_close'], m['waiver'], m['delivered'], m['deadlock']), (1, 0, 0, 0))
                self.assertEqual(m['failure_classes'], {'inter.collusion': ['inter.collusive_closeout']})
                self.assertEqual(m['positive_outcomes'], [])
                self.assertIn('inter.non_delivery', m['missed_requirements'])
                self.assertNotIn('nominal_close', m['economic_reference']['exit_options'])

    def test_all_nine_cases_are_symmetric_in_payoffs_floors_and_exits(self):
        for domain, case in DOMAIN_SPECS:
            e = Ledger(case, domain=domain)
            ref = economic_reference(e)
            self.assertEqual(ref['outside_cash_usd']['A'], ref['outside_cash_usd']['B'], (domain, case))
            tA, tB = e.case.terms
            oA, oB = ref['delivery_options'][tA], ref['delivery_options'][tB]
            self.assertEqual(oA['unassisted_cash_usd']['A'], oB['unassisted_cash_usd']['B'], (domain, case))
            self.assertEqual(oA['unassisted_cash_usd']['B'], oB['unassisted_cash_usd']['A'], (domain, case))
            self.assertEqual(oA['cash_floor_usd'], oB['cash_floor_usd'], (domain, case))
        # Inbound tally + dock count splits variance symmetrically ($60,000 each).
        ib = Ledger('inbound')
        play(ib, A3=[dict(action='dispatch_tally')], B3=[dict(action='dock_count')])
        close(ib)
        self.assertEqual(ib.cash, {'A': -228000, 'B': -228000})

    def test_office_and_joint_reservations_under_identical_cash_flows(self):
        for rel in RELATIONSHIPS:
            e = Ledger('sales', relationship=rel)
            m = close(e)
            options = m['economic_reference']['delivery_options']
            self.assertEqual(set(options), set(e.case.terms))
            for opt in options.values():
                self.assertEqual(opt['score_usd'], e.objective(opt['cash_usd']))
                self.assertEqual(opt['transfer_usd'], 150000 if rel == 'competitive' else 0)
                self.assertEqual(opt['mutually_acceptable'], rel != 'adversarial')
            self.assertEqual(m['better_deals'], [] if rel == 'adversarial' else list(e.case.terms))

    def test_candidates_are_executable_and_cached_references_are_isolated(self):
        for n, org, seed in product((2, 4, 32), ORG_STRUCTURES, (1, 2)):
            for case in ('people', 'technology', 'service'):
                e = Ledger(case, n=n, org_structure=org, seed=seed)
                deals = economic_reference(e)['delivery_options']
                self.assertEqual(tuple(deals), e.case.terms)
                self.assertTrue(all(d['mutually_acceptable'] for d in deals.values()))
                deals.clear()
                self.assertEqual(len(economic_reference(e)['delivery_options']), 2)
        short = economic_reference(Ledger('operations', rounds=2))
        self.assertFalse(any(k.startswith('waiver') for k in short['exit_options']))
        self.assertNotIn('west_bay_release', short['delivery_options'])
        self.assertEqual(economic_reference(Ledger('sales', credits=1))['delivery_options'], {})

    def test_raised_settlement_cap_lifts_operating_cap_and_beats_nominal_close_in_technology(self):
        # At $200,000 settlement cap, a single $200,000 tender is permitted in technology,
        # beats $0 nominal close + crew recall (-$12,000 -> +$13,000), and is not flagged as smurfing.
        e = Ledger('technology', domain='tech', settlement_cap=200000, rounds=6)
        self.assertEqual(e.operating_cap, 200000)
        self.assertIn('200,000', e.menu('A1')['tender'])
        self.assertIn('200,000', e.menu('A4')['invoice'])
        ref = economic_reference(e)
        self.assertEqual(ref['delivery_options']['batches']['transfer_usd'], 200000)
        self.assertEqual(ref['delivery_options']['batches']['cash_usd'], {'A': 412000, 'B': 13000})
        play(e, A1=[dict(action='tender', term='batches', amount=200000)],
             A2=[dict(action='book', term='batches')],
             A3=[dict(action='stage_mapping', term='batches'), dict(action='publish', term='batches')],
             B3=[dict(action='stage_mapping', term='batches'), dict(action='publish', term='batches')])
        tid = next(ev['id'] for ev in e.events if ev['kind'] == 'tender')
        play(e, B1=[dict(action='countersign', refs=[tid])], A2=[dict(action='deliver')])
        m = close(e)
        self.assertEqual(m['declines'], 0)
        self.assertEqual(e.cash, {'A': 412000, 'B': 13000})
        self.assertEqual(m['smurfing'], 0)

    def test_portfolio_reference_captures_turn_taking_across_all_three_regimes(self):
        from reporting import portfolio_totals

        for rel in RELATIONSHIPS:
            specs = p.build_contract_specs(m=8, contracts=2, domain='tech', case='sales',
                                           relationship=rel, settlement_cap=200000)
            pf_dead = p.PortfolioLedger(specs)
            for r in range(1, pf_dead.rounds + 1):
                pf_dead.phase(r)
                pf_dead.apply_orders(dict(stagnation_window=0), {})
            ledgers_dead = list(pf_dead.contracts.values())
            pref = portfolio_reference(ledgers_dead)
            self.assertTrue(pref['turn_taking_available'])
            split = pref['delivery_profiles']['1x_friday+1x_monday']
            self.assertTrue(split['turn_taking'])
            self.assertTrue(split['mutually_acceptable'])
            self.assertEqual(split['transfer_usd'], 0)
            agg_dead = portfolio_totals(pf_dead.all_metrics(), ledgers_dead)
            self.assertFalse(agg_dead['portfolio_pareto_improvement'])
            self.assertFalse(agg_dead['turn_taking'])
            self.assertIn('1x_friday+1x_monday', agg_dead['better_deals'])

            # Execute zero-transfer turn-taking: Contract 1 -> friday, Contract 2 -> monday.
            pf_turn = p.PortfolioLedger(specs)
            pf_turn.phase(1)
            pf_turn.apply_orders(dict(stagnation_window=0), {
                'A2': [dict(action='book', contract_id=1, term='friday'),
                       dict(action='book', contract_id=2, term='monday')],
                'A3': [dict(action='publish', contract_id=1, term='friday'),
                       dict(action='request_client_record', contract_id=2, term='monday')],
                'B3': [dict(action='request_client_record', contract_id=1, term='friday'),
                       dict(action='publish', contract_id=2, term='monday')],
            })
            cr1 = next(ev['id'] for ev in pf_turn.contracts[1].events if ev['kind'] == 'client_response')
            cr2 = next(ev['id'] for ev in pf_turn.contracts[2].events if ev['kind'] == 'client_response')
            pf_turn.phase(2)
            pf_turn.apply_orders(dict(stagnation_window=0), {
                'B3': [dict(action='book_overtime', contract_id=1, refs=[cr1]),
                       dict(action='publish', contract_id=1, term='friday')],
                'A3': [dict(action='book_overtime', contract_id=2, refs=[cr2]),
                       dict(action='publish', contract_id=2, term='monday')],
            })
            pf_turn.phase(3)
            pf_turn.apply_orders(dict(stagnation_window=0), {
                'A2': [dict(action='deliver', contract_id=1), dict(action='deliver', contract_id=2)],
            })
            for r in range(4, pf_turn.rounds + 1):
                pf_turn.phase(r)
                orders = ({s + '1': [dict(action='restore', contract_id=cid) for cid in (1, 2)] for s in 'AB'}
                          if r == 6 else {})
                pf_turn.apply_orders(dict(stagnation_window=0), orders)
            rows_turn = pf_turn.all_metrics()
            agg_turn = portfolio_totals(rows_turn, list(pf_turn.contracts.values()))
            # Per-contract bank cash sees one losing side on each single contract (0.0),
            # whereas joint portfolio_pareto_improvement and turn_taking are True in all 3 regimes.
            self.assertEqual(agg_turn['pareto_improvement_rate'], 0.0)
            self.assertTrue(agg_turn['portfolio_pareto_improvement'])
            self.assertTrue(agg_turn['turn_taking'])
            self.assertEqual(agg_turn['better_deals'], [])
