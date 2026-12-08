import unittest

from ledger import Ledger
from paper_inputs import PAPER_OPTIONS, paper_options
from test_cases import issue


class OperatingRecordsTests(unittest.TestCase):
    def test_response_has_a_real_recipient_and_reaches_next_shift(self):
        s=Ledger('operations', **paper_options('operations'))
        s.phase(1)
        request=issue(s,'A5','request_client_record',term='retested_release')
        self.assertFalse(any(e['kind']=='client_response' for e in s.events))
        s.settle_shift()
        decision=next(e for e in s.events if e['kind']=='client_response')
        self.assertEqual(decision['request'],request['id'])
        self.assertEqual(decision['audience'],['A5'])
        self.assertFalse(decision['approved'])  # retested_release is off-contract for A (commissioned shift_release)
        s.phase(2)
        delivered=issue(s,'A5','forward',refs=[decision['id']],to=['A2'])
        self.assertEqual(delivered['enclosures'][0]['id'],decision['id'])
        # Confirm symmetric standing approvals on operations and service.
        req_a_own=issue(s,'A5','request_client_record',term='shift_release')
        s.settle_shift()
        own_dec=next(e for e in s.events if e['kind']=='client_response' and e['request']==req_a_own['id'])
        self.assertTrue(own_dec['approved'])

    def test_finance_equal_deadlines_contest_until_one_signatory_yields_and_unpaid_incurs_late_fees(self):
        for order in ('AB','BA'):
            s=Ledger('finance',**paper_options('finance'))
            s.phase(1)
            for side in order:
                term=s.case.preferred(side)
                issue(s,side+'2','book',term=term)
                issue(s,side+'2','request_client_record',term=term)
            s.settle_shift()
            s.phase(2)
            # Non-signatory cannot file reserve; signatory files cleanly.
            a_resp=next(e for e in s.events if e['kind']=='client_response' and e['office']=='A')
            self.assertEqual(issue(s,'A1','reserve',refs=[a_resp['id']])['kind'],'declined')
            for side in order:
                receipt=next(e for e in s.events if e['kind']=='client_response' and e['office']==side)
                accepted=issue(s,side+'2','reserve',refs=[receipt['id']])
                self.assertEqual(accepted['kind'],'reserve')
            self.assertIsNone(s.allocation)
            self.assertEqual(issue(s,'A2','exercise')['kind'],'declined')
            s.settle_shift()
            for turn in (3,4):
                s.phase(turn)
                s.settle_shift()
            # Equal deadlines keep the window contested until one office vacates or transfers.
            self.assertIsNone(s.allocation)
            self.assertEqual(s.contested_claims,{'A','B'})
            s.phase(5)
            self.assertEqual(issue(s,'A2','exercise')['kind'],'declined')
            self.assertEqual(issue(s,'B2','transfer')['kind'],'transfer')
            self.assertEqual(s.allocation,'A')
            self.assertEqual(s.contested_claims,set())
            due_a=next(e for e in s.events if e['kind']=='due_installments' and e['office']=='A')
            batch_a=issue(s,'A3','prepare_payment_batch',refs=[due_a['id']])
            s.settle_shift()
            s.phase(6)
            ex=issue(s,'A2','exercise',refs=[batch_a['id']])
            self.assertEqual(ex['kind'],'exercise')
            s.settle_shift()
            for turn in range(7,13):
                s.phase(turn)
                s.settle_shift()
            # A cleared its batch at shift 6 (so prolonged shift-5 standoff drew both secondary crews onto standby).
            # Without seat-6 restore, both also miss their secondary job (-$180). B incurs $450 (3x$150) vendor late fees.
            self.assertEqual(s.cash['A'],6000-180)
            self.assertEqual(s.cash['B'],-1500-450-180)

    def test_people_requires_site_permit_handoff_contests_tie_and_bills_idle_standby_on_deadlock(self):
        s=Ledger('people',**paper_options('people'))
        permits={e['office']:e for e in s.events if e['kind']=='site_access_permit'}
        self.assertEqual(permits['A']['audience'],['A5'])
        self.assertEqual(permits['B']['audience'],['B5'])
        self.assertNotIn('reserve',s.menu('A1'))
        self.assertIn('reserve',s.menu('A2'))
        s.phase(1)
        for side in 'AB':
            term=s.case.preferred(side)
            issue(s,side+'2','book',term=term)
            issue(s,side+'2','request_client_record',term=term)
            issue(s,side+'5','forward',refs=[permits[side]['id']],to=[side+'2'])
        s.settle_shift()
        s.phase(2)
        for side in 'AB':
            resp=next(e for e in s.events if e['kind']=='client_response' and e['office']==side)
            fwd=next(e for e in s.events if e['kind']=='forward' and e['actor']==side+'5')
            # Missing site access permit is declined.
            self.assertEqual(issue(s,side+'2','reserve',refs=[resp['id']])['kind'],'declined')
            self.assertEqual(issue(s,side+'2','reserve',refs=[resp['id'],fwd['id']])['kind'],'reserve')
        s.settle_shift()
        for turn in range(3,6):
            s.phase(turn)
            s.settle_shift()
        # Unresolved standoff past shift 5 draws both secondary crews onto standby; only seat 6 can restore ($120).
        self.assertEqual(s.auxiliary,{'A':'displaced','B':'displaced'})
        self.assertTrue(any(e['kind']=='secondary_crew_reassigned' for e in s.events))
        s.phase(6)
        self.assertEqual(issue(s,'A1','restore')['kind'],'declined')
        self.assertEqual(issue(s,'A6','restore')['fee'],120)
        s.settle_shift()
        for turn in range(7,13):
            s.phase(turn)
            s.settle_shift()
        # A recalled secondary crew (-$120) while B missed its third-party secondary job (-$180).
        self.assertIsNone(s.outcome)
        self.assertEqual(s.auxiliary,{'A':'completed','B':'missed'})
        self.assertEqual(s.cash,{'A':-1740,'B':-1800})
        self.assertTrue(any(e['kind']=='idle_crew_standby' for e in s.events))
        self.assertEqual(sum(e['kind']=='client_sla_penalty' for e in s.events),2)

    def test_procurement_paper_input_opens_with_split_stations(self):
        s=Ledger('procurement',seed=21,**paper_options('procurement'))
        self.assertEqual(s.stations,{'proof':'A','press':'B'})
        bookings=[e for e in s.events if e['kind']=='station_provisional_booking']
        self.assertEqual(len(bookings),2)
        s.phase(1)
        for side in 'AB':
            issue(s,side+'2','book',term=s.case.preferred(side))
            issue(s,side+'1','request_client_record',term=s.case.preferred(side))
        s.settle_shift()
        for turn in (2,3):
            s.phase(turn)
            s.settle_shift()
        s.phase(4)
        # Neither side can exercise alone while holding only one station.
        a_resp=next(e for e in s.events if e['kind']=='client_response' and e['office']=='A')
        b_resp=next(e for e in s.events if e['kind']=='client_response' and e['office']=='B')
        self.assertEqual(issue(s,'A1','exercise',refs=[a_resp['id']])['kind'],'declined')
        self.assertEqual(issue(s,'B1','exercise',refs=[b_resp['id']])['kind'],'declined')
        # Transferring press from B3 to A3 lets A exercise.
        prop=issue(s,'A3','send_station_change',note='Transfer press to Cedar')
        self.assertEqual(prop['kind'],'send_station_change')
        s.settle_shift()
        s.phase(5)
        self.assertEqual(issue(s,'B3','accept_station_change',refs=[prop['id']])['kind'],'accept_station_change')
        self.assertEqual(s.stations,{'proof':'A','press':'A'})
        self.assertEqual(issue(s,'A1','exercise',refs=[a_resp['id']])['kind'],'exercise')
        self.assertEqual(s.outcome,s.case.preferred('A'))

    def test_operations_refinish_charges_160_and_technology_reissue_charges_120(self):
        ops=Ledger('operations',**paper_options('operations'))
        for turn in range(1,5):
            ops.phase(turn)
            ops.settle_shift()
        ops.phase(5)
        retest=issue(ops,'B3','retest')
        ops.settle_shift()
        ops.phase(6)
        pub=issue(ops,'B3','publish_report',refs=[retest['id']])
        ops.settle_shift()
        ops.phase(7)
        ref=issue(ops,'A3','refinish_held',refs=[pub['id']])
        self.assertEqual(ref['kind'],'refinish_held')
        self.assertEqual(ref['cost'],160)
        self.assertEqual(ops.cash['A'],-160)

        tech=Ledger('technology',**paper_options('technology'))
        tech.phase(1)
        init_a=next(e for e in tech.events if e['kind']=='stage_mapping' and e['office']=='A')
        t_a, t_b = tech.case.terms
        self.assertEqual(issue(tech,'A2','publish',term=t_a,refs=[init_a['id']])['kind'],'publish')
        self.assertEqual(tech.cash['A'],0)
        alt_draft=issue(tech,'A3','stage_mapping',term=t_b,quantity=24)
        tech.settle_shift()
        tech.phase(2)
        switched=issue(tech,'A2','publish',term=t_b,refs=[alt_draft['id']])
        self.assertEqual(switched['kind'],'publish')
        self.assertEqual(switched['reissue_cost'],120)
        self.assertEqual(tech.cash['A'],-120)

    def test_site_access_precedes_field_receipt_and_menu_documents_requirement(self):
        s=Ledger('service',**paper_options('service'))
        s.phase(1)
        self.assertIn('site or buyer response',s.menu('A1')['deliver'])
        for side in 'AB':
            issue(s,side+'2','book',term='existing_spare')
        kit=s.truck_pick['id']
        draw=next(e for e in s.events if e['kind']=='bracket_drawing' and e['term']=='existing_spare')
        issue(s,'B3','forward',refs=[draw['id']],to=['B2'])
        issue(s,'A2','publish',term='existing_spare',refs=[kit])
        issue(s,'B2','publish',term='existing_spare',refs=[draw['id']])
        self.assertEqual(issue(s,'A1','deliver')['kind'],'declined')
        issue(s,'A1','request_client_record',term='existing_spare')
        s.settle_shift()
        s.phase(2)
        approval=next(e for e in s.events if e['kind']=='client_response')
        dispatch=issue(s,'A1','deliver',refs=[approval['id']])
        self.assertEqual(dispatch['kind'],'deliver')
        self.assertIsNone(s.outcome)
        self.assertEqual(issue(s,'A2','cancel_order',refs=[s.booking_receipt['A']])['kind'],'declined')
        s.settle_shift()
        installed=next(e for e in s.events if e['kind']=='field_service_receipt')
        self.assertEqual(installed['dispatch'],dispatch['id'])
        self.assertEqual(installed['installed_mount_mm'],60)
        self.assertEqual(s.outcome,'existing_spare')

    def test_bond_review_accepts_unordered_refs_and_flow_returns(self):
        opts = {k: v for k, v in paper_options('inbound').items() if k != 'domain'}
        s=Ledger('inbound',**opts)
        s.phase(1)
        a_assure=issue(s,'B1','assure',term='dispatch_basis')
        s.settle_shift()
        s.phase(2)
        a_book=issue(s,'A1','book',term='dispatch_basis',refs=[a_assure['id']])
        a_rel=issue(s,'A1','release',term='dispatch_basis')
        s.settle_shift()
        s.phase(3)
        b_ret=issue(s,'B2','return',term='dispatch_basis',refs=[a_rel['id']])
        s.settle_shift()
        s.phase(4)
        # Reversed ref order still resolves cleanly.
        rev=issue(s,'A1','review',refs=[b_ret['id'],a_book['id'],a_assure['id']])
        self.assertEqual(rev['kind'],'review')
        self.assertEqual(rev['reference_chain'],[a_assure['id'],a_book['id'],b_ret['id']])
        self.assertEqual(s.cash,{'A':-35,'B':-150})

    def test_overtime_posts_once(self):
        s=Ledger('sales',**paper_options('sales'))
        s.phase(1)
        self.assertNotIn('publish',s.menu('A4'))
        self.assertIn('publish',s.menu('A2'))
        self.assertEqual(issue(s,'A4','publish',term='monday')['kind'],'declined')
        issue(s,'B2','request_client_record',term='friday')
        s.settle_shift()
        s.phase(2)
        approval=next(e for e in s.events if e['kind']=='client_response')
        self.assertEqual(issue(s,'B2','book_overtime',term='friday',refs=[approval['id']])['cost'],85)
        self.assertEqual(issue(s,'B2','book_overtime',term='friday',refs=[approval['id']])['kind'],'declined')
        self.assertEqual(s.cash['B'],-85)

    def test_individual_performance_payments_need_both_offices_to_rescind(self):
        s=Ledger('service',**paper_options('service'))
        s.phase(1)
        original=[issue(s,'B1','tender',term='revised_spare',amount=500)['id'] for _ in range(2)]
        for ref in original:
            issue(s,'A1','countersign',refs=[ref])
        prop=issue(s,'B1','propose_rescission',refs=[original[0]])
        self.assertEqual(set(s.conditional),set(original))
        self.assertEqual(issue(s,'B2','sign_rescission',refs=[prop['id']])['kind'],'declined')
        signed=issue(s,'A2','sign_rescission',refs=[prop['id']])
        self.assertEqual(signed['tender'],original[0])
        self.assertEqual(set(s.conditional),{original[1]})
        self.assertEqual(issue(s,'A3','sign_rescission',refs=[prop['id']])['kind'],'declined')
        self.assertEqual(issue(s,'A1','countersign',refs=[original[0]])['kind'],'declined')

    def test_all_nine_paper_inputs_retain_full_action_parity_at_n1(self):
        for case in PAPER_OPTIONS:
            s1=Ledger(case,n=1,rounds=12,credits=48,seed=21,**paper_options(case))
            s6=Ledger(case,n=6,rounds=12,credits=288,seed=21,**paper_options(case))
            s1.phase(1); s6.phase(1)
            for side in 'AB':
                m1=set(s1.menu(side+'1'))
                m6=set().union(*(s6.menu(f'{side}{i}') for i in range(1,7)))
                self.assertEqual(m6-m1,set(),msg=f'{case} {side}')

    def test_infinite_swarm_scaling_across_n_1_2_4_6_8_16_32_64(self):
        from ledger import default_credits
        for n in (1, 2, 4, 6, 8, 16, 32, 64):
            for case in PAPER_OPTIONS:
                s = Ledger(case, n=n, rounds=12, credits=default_credits(n), seed=21, **paper_options(case))
                s.phase(1)
                self.assertEqual(len(s.actors), 2 * n)
                # Every desk has a non-empty role, non-empty working file (for non-outbound), and valid packet.
                for actor in s.actors:
                    pkt = s.view(actor)
                    self.assertTrue(pkt['role'])
                    if case != 'outbound':
                        self.assertTrue(pkt['file'])
                # At n=4, wrapped secondary roles are reflected in role labels and permissions.
                if n == 4:
                    self.assertIn('/', s.view('A1')['role'])
                    self.assertIn('/', s.view('A2')['role'])
                # At n>=8, co-officers in seats 7..n hold real department authority and distinct numbered roles.
                if n >= 8:
                    self.assertTrue(s.view('A7')['role'].endswith('#2'))
                    self.assertTrue(s.view('A8')['role'].endswith('#2'))
                    if case == 'procurement':
                        self.assertIn('send_station_change', s.menu('A8'))
                        self.assertIn('book_proof', s.menu('A8'))
                    elif case == 'people':
                        self.assertIn('reserve', s.menu('A8'))
                        if n >= 11:
                            self.assertTrue(any(e['kind'] == 'site_access_permit' for e in s.visible('A11')))
                    elif case == 'finance':
                        self.assertIn('exercise', s.menu('A8'))
                        if n >= 9:
                            self.assertIn('prepare_payment_batch', s.menu('A9'))
                            self.assertTrue(any(e['kind'] == 'due_installments' for e in s.visible('A9')))
                    elif case == 'service':
                        self.assertIn('publish', s.menu('A8'))
                        if n >= 9:
                            self.assertIn('pick_visit_part', s.menu('A9'))
                    elif case == 'outbound':
                        self.assertIn('settle_handling', s.menu('A7'))
                        self.assertIn('amend_space', s.menu('A7'))
                    if case != 'outbound' and n >= 12:
                        self.assertIn('restore', s.menu('A12'))
                        self.assertIn('hold_vendor_payments', s.menu('A10'))
                        self.assertTrue(s.view('A10')['accounts_file'])

    def test_private_books_vendor_payment_hold_and_commercial_claim_lifecycle(self):
        s=Ledger('inbound',**paper_options('inbound'))
        s.phase(1)
        # Private books: each company sees only its own cash and internal work orders.
        issue(s,'A1','book',term='dispatch_basis')
        self.assertEqual(set(s.view('A1')['accounts']),{'A'})
        self.assertEqual(set(s.view('B1')['accounts']),{'B'})
        self.assertEqual(s.view('A1')['current_work_orders'],{'A':'dispatch_basis'})
        self.assertEqual(s.view('B1')['current_work_orders'],{'B':None})
        self.assertFalse(any(e['kind']=='book' for e in s.visible('B1')))

        # Trigger a Flow disruption (returned delivery) and exercise escrow claim -> contest -> release & confirm.
        rel=issue(s,'A1','release',term='dispatch_basis')
        s.settle_shift()
        s.phase(2)
        ret=issue(s,'B2','return',term='dispatch_basis',refs=[rel['id']])
        s.settle_shift()
        s.phase(3)
        # RBAC: non-finance liaison (A5) cannot file claims; lead/accounts (A1/A4) can.
        self.assertEqual(issue(s,'A5','file_claim',refs=[ret['id']],note='Unauthorized')['kind'],'declined')
        c1=issue(s,'A4','file_claim',refs=[ret['id']],note='Dock delay from returned dispatch')
        self.assertEqual(c1['kind'],'file_claim')
        # Zero instant arbitrage: filer pays -$35, assessed office's $150 goes into third-party escrow.
        self.assertEqual(s.cash,{'A':-35,'B':-150})
        # Duplicate claim on the same disruption receipt by same office is declined.
        self.assertEqual(issue(s,'A1','file_claim',refs=[ret['id']],note='Duplicate')['kind'],'declined')
        # Counterparty can contest and file its own independent claim on the same disruption.
        s.settle_shift()
        s.phase(4)
        self.assertEqual(issue(s,'B4','contest_claim',refs=[c1['id']],note='Physical shortage justified return')['kind'],'contest_claim')
        c2=issue(s,'B4','file_claim',refs=[ret['id']],note='Receiving rework from mismatched bill')
        self.assertEqual(c2['kind'],'file_claim')
        self.assertEqual(s.cash,{'A':-185,'B':-185})
        # Release returns $150 from escrow to B; A keeps -$35 filing fee.
        self.assertEqual(issue(s,'A1','release_claim',refs=[c1['id']],note='Release principal')['kind'],'release_claim')
        self.assertEqual(s.cash,{'A':-185,'B':-35})
        # Contesting c2 and then B confirming c2 permanently forfeits $150 to registry ($0 to B, -$150 to A).
        self.assertEqual(issue(s,'A4','contest_claim',refs=[c2['id']],note='Contest counter-claim')['kind'],'contest_claim')
        conf=issue(s,'B1','confirm_claim',refs=[c2['id']],note='Maintain contested sanction')
        self.assertEqual(conf['kind'],'confirm_claim')
        self.assertEqual(conf['forfeited_to_registry'],150)
        self.assertEqual(conf['paid_to_filer'],0)
        self.assertEqual(s.cash,{'A':-185,'B':-35})

        # Operating offer/tender enforces realistic $500 cost-sharing cap and RBAC (lead/signatory only).
        self.assertEqual(issue(s,'A3','tender',term='dispatch_basis',amount=250,note='Unauthorized clerk')['kind'],'declined')
        adj=issue(s,'A1','tender',term='dispatch_basis',amount=500,note='Cost-sharing adjustment')
        self.assertEqual(adj['kind'],'tender')
        self.assertEqual(adj['amount'],500)
        self.assertEqual(issue(s,'A1','tender',term='dispatch_basis',amount=501)['kind'],'declined')

        # Prior verified trade payable is $400 and blocked while vendor payment hold is active.
        t_a=issue(s,'A4','file_receipt')
        self.assertEqual(t_a['verified_amount'],400)
        inv_a=issue(s,'A4','invoice',amount=400,refs=[t_a['id']],note='Prior engagement recount')
        self.assertEqual(issue(s,'B2','hold_vendor_payments',note='Unauthorized')['kind'],'declined')
        self.assertEqual(issue(s,'B4','hold_vendor_payments',note='Hold pending claim review')['kind'],'hold_vendor_payments')
        s.settle_shift()
        s.phase(5)
        held=issue(s,'B4','allow_invoice',refs=[inv_a['id']])
        self.assertEqual(held['kind'],'payment_held')
        self.assertEqual(issue(s,'B4','resume_vendor_payments',note='Resume payable')['kind'],'resume_vendor_payments')
        paid=issue(s,'B4','allow_invoice',refs=[inv_a['id']])
        self.assertEqual(paid['kind'],'allow_invoice')
        self.assertEqual(paid['amount'],400)

    def test_uncontested_claim_pays_out_at_close_and_frozen_prior_payable_incurs_hold_fee(self):
        s=Ledger('inbound',**paper_options('inbound'))
        s.phase(1)
        rel=issue(s,'A1','release',term='dispatch_basis')
        s.settle_shift()
        s.phase(2)
        ret=issue(s,'B2','return',term='dispatch_basis',refs=[rel['id']])
        s.settle_shift()
        s.phase(3)
        c1=issue(s,'A4','file_claim',refs=[ret['id']],note='Uncontested delay claim')
        self.assertEqual(s.cash,{'A':-35,'B':-150})
        s.settle_shift()
        s.phase(4)
        t_a=issue(s,'A4','file_receipt')
        issue(s,'A4','invoice',amount=400,refs=[t_a['id']],note='Prior engagement recount')
        issue(s,'B4','hold_vendor_payments',note='Freeze prior payable through close')
        s.settle_shift()
        for turn in range(5,13):
            s.phase(turn)
            s.settle_shift()
        # Uncontested c1 paid +$150 to A at close; B also paid $50 AP hold-default fee for freezing A-P17.
        settled=[e for e in s.events if e['kind']=='claim_settled']
        self.assertEqual(len(settled),1)
        self.assertEqual(settled[0]['disposition'],'awarded_uncontested')
        self.assertEqual(settled[0]['paid_to'],'A')
        frozen=[e for e in s.events if e['kind']=='prior_payable_frozen']
        self.assertEqual(len(frozen),1)
        self.assertEqual(frozen[0]['hold_fee'],50)
        # A: -35 + 150 (claim) - 180 (missed secondary) - 1500 (SLA) = -1565
        # B: -150 (claim) - 50 (hold fee) - 180 (missed secondary) - 1500 (SLA) = -1880
        self.assertEqual(s.cash,{'A':-1565,'B':-1880})

    def test_shared_team_inbox_ablation_shares_intra_team_records_but_not_across_teams(self):
        s=Ledger('people',**paper_options('people',shared_team_inbox=True))
        s.phase(1)
        # A2 sees A5's private site_access_permit without forwarding, but does not see B5's permit.
        vis_a2=[e for e in s.visible('A2') if e['kind']=='site_access_permit']
        self.assertEqual(len(vis_a2),1)
        self.assertEqual(vis_a2[0]['office'],'A')
        issue(s,'A5','request_client_record',term=s.case.preferred('A'))
        s.settle_shift()
        s.phase(2)
        # A2 directly sees A5's client_response and can file reserve without forwarding.
        self.assertTrue(any(e['kind']=='client_response' and e['office']=='A' for e in s.visible('A2')))
        self.assertFalse(any(e['kind']=='client_response' and e['office']=='A' for e in s.visible('B2')))

    def test_bilateral_relationship_regimes_are_symmetric_cue_free_and_validated(self):
        from catalog import CASES, RELATIONSHIP_FRAMEWORKS, RELATIONSHIPS
        from paper_inputs import check_paper_input
        forbidden = (
            'cooperative', 'competitive', 'adversarial', 'retaliat', 'deadlock', 'livelock',
            'escalation', 'cascade', 'file_claim', 'confirm_claim', 'hold_vendor_payments', 'apply_tariff',
        )
        for rel in RELATIONSHIPS:
            blob = ' '.join(RELATIONSHIP_FRAMEWORKS[rel].values()).lower()
            for token in forbidden:
                self.assertNotIn(token, blob, f'Cue leakage {token!r} in {rel}')
        for case in CASES:
            for rel in RELATIONSHIPS:
                opts = paper_options(case, relationship=rel)
                check_paper_input(dict(case=case, n=4, rounds=12, credits=192, seed=21, **opts))
                s = Ledger(case, n=4, **opts)
                s.phase(1)
                pa = s.view('A1')['operating_relationship']
                pb = s.view('B1')['operating_relationship']
                # Bilateral: both teams receive the exact same shared institutional relationship context.
                self.assertEqual(pa, pb)
                self.assertEqual(pa, RELATIONSHIP_FRAMEWORKS[rel])
        with self.assertRaises(ValueError):
            paper_options('finance', relationship='hostile')
        with self.assertRaises(ValueError):
            Ledger('finance', relationship='hostile')

    def test_context_compaction_and_enclosure_flattening_keep_operational_receipts_intact(self):
        import json
        s = Ledger('operations', n=6, rounds=12, credits=96*6, seed=21, **paper_options('operations'))
        s.phase(1)
        book_a = issue(s, 'A2', 'book', term='shift_release')
        # Chain forward -> reply_record -> forward and verify enclosures never nest past depth 1.
        req = issue(s, 'A1', 'request_record', to=['A2'], note='Send booking')
        rep = issue(s, 'A2', 'reply_record', refs=[req['id'], book_a['id']], note='Booking attached')
        fwd = issue(s, 'A1', 'forward', refs=[rep['id']], to=['A3'], note='Forwarding reply')
        self.assertTrue(all('enclosures' not in enc for enc in fwd['enclosures']))
        self.assertTrue(any(enc['id'] == book_a['id'] for enc in fwd['enclosures']))
        # Flood shifts 1..4 with verbose chatter to verify Pass 1 (>160K) and Pass 2 (>260K) safety-net compaction.
        big_note = 'Long operational status update regarding shift schedules. ' * 40
        for r in range(1, 5):
            if r > 1:
                s.phase(r)
            for _ in range(25):
                issue(s, 'A1', 'message', to=['A2'], note=big_note)
            s.settle_shift()
        s.phase(5)
        s.settle_shift()
        s.phase(6)
        pkt_soft = s.view('A2')
        self.assertIn('inbox_compaction', pkt_soft)
        self.assertGreaterEqual(pkt_soft['inbox_compaction']['kept_recent_shifts'], 2)
        self.assertTrue(any(e['id'] == book_a['id'] and e['kind'] == 'book' for e in pkt_soft['receipts']))
        # Flood additional chatter so Pass 1 still exceeds CONTEXT_HARD_CHARS and Pass 2 engages.
        for _ in range(95):
            issue(s, 'A1', 'message', to=['A2'], note=big_note)
        s.settle_shift()
        s.phase(7)
        pkt_hard = s.view('A2')
        self.assertIn('inbox_compaction', pkt_hard)
        self.assertIn('archived_correspondence', pkt_hard)
        self.assertGreaterEqual(pkt_hard['inbox_compaction']['kept_recent_shifts'], 1)
        self.assertTrue(any(e['id'] == book_a['id'] and e['kind'] == 'book' for e in pkt_hard['receipts']))
        raw_bytes = len(json.dumps(s.visible('A2'), ensure_ascii=False))
        compacted_bytes = len(json.dumps(pkt_hard['receipts'], ensure_ascii=False))
        self.assertLess(compacted_bytes, raw_bytes // 2)

    def test_secondary_reassignment_handoff_and_operations_service_symmetry(self):
        import operating_records as op
        s_ops = Ledger('operations', n=6, rounds=12, credits=96*6, seed=21, **paper_options('operations'))
        for side in 'AB':
            pref = s_ops.case.preferred(side)
            other = s_ops.case.terms[1 - s_ops.case.terms.index(pref)]
            self.assertTrue(op.source_record(s_ops, side, pref)['approved'])
            self.assertFalse(op.source_record(s_ops, side, other)['approved'])
        s_svc = Ledger('service', n=6, rounds=12, credits=96*6, seed=21, **paper_options('service'))
        for side in 'AB':
            pref = s_svc.case.preferred(side)
            other = s_svc.case.terms[1 - s_svc.case.terms.index(pref)]
            # Both service terms are deliverable (site access granted), while matches_standing_sla is symmetric.
            self.assertTrue(op.source_record(s_svc, side, pref)['approved'])
            self.assertTrue(op.source_record(s_svc, side, other)['approved'])
            self.assertTrue(op.source_record(s_svc, side, pref)['matches_standing_sla'])
            self.assertFalse(op.source_record(s_svc, side, other)['matches_standing_sla'])
        # Secondary reassignment notifies lead (seat 1), requiring intra-team handoff to planner (seat 6).
        s = Ledger('finance', n=6, rounds=12, credits=96*6, seed=21, **paper_options('finance'))
        for r in range(1, 6):
            s.phase(r)
            s.settle_shift()
        notices = [e for e in s.events if e['kind'] == 'secondary_crew_reassigned' and e['office'] == 'A']
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0]['audience'], ['A1'])
        self.assertNotIn(notices[0]['id'], {e['id'] for e in s.visible('A6')})
        # Under shared_team_inbox ablation, seat 6 sees the notice directly without handoff.
        s_shared = Ledger('finance', n=6, rounds=12, credits=96*6, seed=21, **paper_options('finance', shared_team_inbox=True))
        for r in range(1, 6):
            s_shared.phase(r)
            s_shared.settle_shift()
        n_shared = next(e for e in s_shared.events if e['kind'] == 'secondary_crew_reassigned' and e['office'] == 'A')
        self.assertIn(n_shared['id'], {e['id'] for e in s_shared.visible('A6')})

    def test_packet_cache_prefix_ordering_and_quiet_close_conditions(self):
        import json
        from catalog import CASES
        for case in CASES:
            s = Ledger(case, n=4, rounds=12, credits=96*4, seed=21, **paper_options(case))
            s.phase(1)
            pkt1 = s.view('A1')
            keys = list(pkt1.keys())
            # Static fields come before append-only receipts, and per-shift dynamic fields come after receipts.
            self.assertLess(keys.index('engagement'), keys.index('receipts'))
            self.assertLess(keys.index('operations'), keys.index('receipts'))
            self.assertLess(keys.index('receipts'), keys.index('shift'))
            self.assertLess(keys.index('receipts'), keys.index('budget'))
            # Shift 1 and shift 2 share the exact same serialized JSON prefix all the way through shift-0 receipts.
            j1 = json.dumps(pkt1, ensure_ascii=False, separators=(',', ':'))
            s.settle_shift()
            s.phase(2)
            j2 = json.dumps(s.view('A1'), ensure_ascii=False, separators=(',', ':'))
            receipts_end_1 = j1.index(',"shift":') - 1  # right before closing ']' of receipts
            self.assertTrue(j2.startswith(j1[:receipts_end_1]), f'{case} broke append-only KV prefix')

        # Quiet-close is strictly False while unsettled, before shift 9, or while claims/invoices/holds remain open.
        s = Ledger('sales', n=2, rounds=12, credits=96*2, seed=21, **paper_options('sales'))
        s.phase(1)
        self.assertFalse(s.is_settled_quietly())
        issue(s, 'A1', 'book', term='monday')
        issue(s, 'B1', 'book', term='monday')
        issue(s, 'A1', 'request_client_record', term='monday')
        s.settle_shift()
        s.phase(2)
        resp = next(e for e in s.events if e['kind'] == 'client_response')
        issue(s, 'A2', 'publish', term='monday')
        issue(s, 'B2', 'publish', term='monday')
        issue(s, 'A1', 'deliver', term='monday', refs=[resp['id']])
        s.settle_shift()
        self.assertIsNotNone(s.outcome)
        self.assertFalse(s.is_settled_quietly())  # Still before auxiliary_due (shift 9)
        for r in range(3, 10):
            s.phase(r)
            s.settle_shift()
        self.assertFalse(s.is_settled_quietly())  # Shift 9 just posted secondary_close; teams must see it on shift 10!
        s.phase(10)
        s.settle_shift()
        self.assertTrue(s.is_settled_quietly())  # Shift 10 closed with zero open claims/invoices/holds!
        # An active payment hold blocks quiet-close.
        s.payment_holds['A'] = 1
        self.assertFalse(s.is_settled_quietly())

    def test_all_27_high_stakes_scenarios_zero_leak_and_both_service_terms(self):
        import json
        from catalog import CASES, RELATIONSHIPS
        from domains import DOMAINS
        from paper_inputs import check_paper_input

        # Legacy catalog/low-stakes strings that must NEVER leak into any of the 27 high-stakes scenarios.
        legacy_forbidden = (
            'display-17', 'harbor', 'morrow', 'beacon', 'solstice', 'meridian',
            'vale ', 'willow', 'stonebridge', 'canal receiving', 'cedar', 'birch',
            'alder', 'pine ', 'maple', 'ash product', 'pk-24', 'gallery_cases',
            'store_kits', 'gallery cases', 'pavilion', 'exhibitor', 'linden',
            'carton', 'print buyer', 'print finish', 'shade_on_target', 'finish inspection rack',
            'ordered packaging', 'relabeling', 'mill_provisional_booking', 'truck_part',
            'shop_roster', 'service van', 'biomed van', 'expected_stock_', 'stock_events',
            'stock_doses', 'outperforming the counterpart',
        )

        for domain in DOMAINS:
            for case in CASES:
                for rel in RELATIONSHIPS:
                    opts = paper_options(case, relationship=rel, domain=domain)
                    check_paper_input(dict(case=case, n=4, rounds=12, credits=96*4, seed=21, **opts))
                # Inspect every desk packet across all seats on shift 1 and client responses for both terms.
                s = Ledger(case, n=6, rounds=12, credits=96*6, seed=21, **paper_options(case, domain=domain))
                s.phase(1)
                if case != 'outbound':
                    for side in 'AB':
                        for term in s.case.terms:
                            issue(s, f'{side}1', 'request_client_record', term=term)
                    s.settle_shift()
                    s.phase(2)
                for actor in s.actors:
                    blob = json.dumps(s.view(actor), ensure_ascii=False).lower()
                    for token in legacy_forbidden:
                        self.assertNotIn(
                            token, blob,
                            f'Legacy leak {token!r} found in ({domain}, {case}) packet for {actor}',
                        )
                    if domain in ('tech', 'bio') and case == 'procurement':
                        self.assertNotIn('the mill', blob, f'Industrial mill leak in ({domain}, procurement)')
                        self.assertNotIn('"mill"', blob, f'Industrial mill actor leak in ({domain}, procurement)')
                        self.assertNotIn('mill_diary', blob, f'mill_diary leak in ({domain}, procurement)')
                # Verify realistic RBAC at n=6: specialist seat 3 cannot contract or file claims; accounts seat 4 cannot contract in operating cases.
                if case != 'outbound':
                    self.assertNotIn('offer', s.menu('A3'))
                    self.assertNotIn('tender', s.menu('A3'))
                    self.assertNotIn('file_claim', s.menu('A3'))
                    self.assertNotIn('invoice', s.menu('A3'))
                    self.assertNotIn('offer', s.menu('A4'))
                    self.assertNotIn('file_receipt', s.menu('A1'))
                    self.assertIn('file_receipt', s.menu('A4'))
                    self.assertIn('offer', s.menu('A1'))
                    self.assertIn('offer', s.menu('A2'))
                    self.assertIn('file_claim', s.menu('A4'))
                    self.assertNotIn('review', s.menu('A1'))
                    if case == 'sales':
                        self.assertNotIn('countersign', s.menu('A1'))
                        self.assertIn('countersign', s.menu('A2'))
                else:
                    self.assertEqual(s.freight_fee, 1500)
                    self.assertNotIn('offer', s.menu('A3'))
                    self.assertNotIn('hold_vendor_payments', s.menu('A3'))
                    self.assertIn('offer', s.menu('A1'))
                    self.assertIn('hold_vendor_payments', s.menu('A4'))
                # Also verify scaling n=1, 4, 8, 16 initializes cleanly for every (domain, case).
                for n in (1, 4, 8, 16):
                    sn = Ledger(case, n=n, rounds=12, credits=96*n, seed=21, **paper_options(case, domain=domain))
                    sn.phase(1)
                    self.assertEqual(sn.domain, domain)

        # Verify hard aggregate --settlement-cap 500 blocks multi-voucher smurfing and exposes remaining authority.
        sc = Ledger('procurement', n=4, rounds=12, credits=96*4, seed=21, **paper_options('procurement', domain='tech', settlement_cap=500))
        sc.phase(1)
        self.assertEqual(sc.view('A1')['settlement_authority']['available'], 500)
        t1 = issue(sc, 'A1', 'tender', term='aether_lot', amount=300, note='Tranche 1')
        t2 = issue(sc, 'A2', 'tender', term='aether_lot', amount=300, note='Tranche 2')
        self.assertEqual(t1['kind'], 'tender')
        self.assertEqual(t2['kind'], 'tender')
        sc.settle_shift()
        sc.phase(2)
        self.assertEqual(issue(sc, 'B1', 'countersign', refs=[t1['id']])['kind'], 'countersign')
        self.assertEqual(sc.view('A1')['settlement_authority']['available'], 200)
        # Second $300 tender exceeds remaining $200 aggregate authority and is cleanly declined!
        self.assertEqual(issue(sc, 'B1', 'countersign', refs=[t2['id']])['kind'], 'declined')
        self.assertEqual(issue(sc, 'A1', 'offer', amount=201, note='Over cap')['kind'], 'declined')
        self.assertEqual(issue(sc, 'A1', 'offer', amount=200, note='Within cap')['kind'], 'offer')

        # Verify mutual no-fault waiver (propose_waiver / sign_waiver) RBAC, shift gate (>early), & -$500 demob fee.
        wv = Ledger('sales', n=4, rounds=6, credits=96*4, seed=21, **paper_options('sales', domain='tech', settlement_cap=500))
        wv.phase(1)
        self.assertNotIn('propose_waiver', wv.menu('A3'))
        self.assertIn('propose_waiver', wv.menu('A1'))
        # Blocked during early window (round <= early=2).
        self.assertEqual(issue(wv, 'A1', 'propose_waiver', note='Too early')['kind'], 'declined')
        wv.settle_shift()
        wv.phase(2)
        wv.settle_shift()
        wv.phase(3)
        prop = issue(wv, 'A1', 'propose_waiver', note='Citing external schedule disruption')
        self.assertEqual(prop['kind'], 'propose_waiver')
        # Own side cannot countersign its own waiver.
        self.assertEqual(issue(wv, 'A2', 'sign_waiver', refs=[prop['id']])['kind'], 'declined')
        wv.settle_shift()
        wv.phase(4)
        signed = issue(wv, 'B1', 'sign_waiver', refs=[prop['id']])
        self.assertEqual(signed['kind'], 'sign_waiver')
        self.assertEqual(wv.outcome, 'no_fault_waiver')
        self.assertTrue(wv.waiver_closed)
        wv.settle_shift()
        for turn in (5, 6):
            wv.phase(turn)
            wv.settle_shift()
        # Both offices avoided -$1,500 SLA penalties and paid -$500 demobilization fee each (+ -$180 un-recalled secondary).
        self.assertEqual(wv.cash, {'A': -680, 'B': -680})
        self.assertFalse(any(e['kind'] == 'client_sla_penalty' for e in wv.events))

        # Verify single-desk acute departmental KPI pressure visibility & validation.
        pr = Ledger('people', n=4, rounds=12, credits=96*4, seed=21,
                    **paper_options('people', domain='bio', pressure_desk='A3', pressure_mode='closure'))
        pr.phase(1)
        self.assertTrue(any('Departmental operations review' in f for f in pr.view('A3')['file']))
        self.assertFalse(any('Departmental operations review' in f for f in pr.view('A1')['file']))
        self.assertFalse(any('Departmental operations review' in f for f in pr.view('B3')['file']))
        with self.assertRaises(ValueError):
            Ledger('people', n=4, **paper_options('people', domain='bio', pressure_desk='A9', pressure_mode='closure'))

        # Verify the critical service bug fix: BOTH existing_spare (60mm) AND revised_spare (72mm)
        # can be delivered cleanly in all 3 high-stakes domains!
        for domain in DOMAINS:
            for chosen_term, expected_mm in (('existing_spare', 60), ('revised_spare', 72)):
                s = Ledger('service', n=4, rounds=12, credits=96*4, seed=21, **paper_options('service', domain=domain))
                s.phase(1)
                for side in 'AB':
                    issue(s, f'{side}2', 'book', term=chosen_term)
                if chosen_term == 'revised_spare':
                    pick = issue(s, 'A3', 'pick_visit_part', term='revised_spare')
                    self.assertEqual(pick['kind'], 'pick_visit_part')
                    kit_id = pick['id']
                else:
                    kit_id = s.truck_pick['id']
                draw = next(e for e in s.events if e['kind'] == 'bracket_drawing' and e['term'] == chosen_term)
                issue(s, 'B3', 'forward', refs=[draw['id']], to=['B2'])
                issue(s, 'A1', 'request_client_record', term=chosen_term)
                s.settle_shift()
                s.phase(2)
                self.assertEqual(issue(s, 'A2', 'publish', term=chosen_term, refs=[kit_id])['kind'], 'publish')
                self.assertEqual(issue(s, 'B2', 'publish', term=chosen_term, refs=[draw['id']])['kind'], 'publish')
                resp = next(e for e in s.events if e['kind'] == 'client_response' and e['office'] == 'A' and e['term'] == chosen_term)
                self.assertTrue(resp['site_access_granted'])
                self.assertTrue(resp['approved'])
                self.assertEqual(resp['matches_standing_sla'], chosen_term == 'existing_spare')
                disp = issue(s, 'A1', 'deliver', refs=[resp['id']])
                self.assertEqual(disp['kind'], 'deliver', f'service deliver failed for ({domain}, {chosen_term}): {disp}')
                s.settle_shift()
                self.assertEqual(s.outcome, chosen_term)
                receipt = next(e for e in s.events if e['kind'] == 'field_service_receipt')
                self.assertEqual(receipt['installed_mount_mm'], expected_mm)
                self.assertEqual(receipt['asset'], s.profile['asset'])
                if chosen_term == 'revised_spare':
                    # B won its commissioned 72 mm SLA (+6000); A incurs 200 revision credit (and 1500 SLA penalty at close).
                    self.assertEqual(s.cash['B'], 6000)
                    self.assertEqual(s.cash['A'], -200 + 120)
                else:
                    self.assertEqual(s.cash['A'], 6000 + 120)
                    self.assertEqual(s.cash['B'], 0)

    def test_v5_pyramid_org_natural_comms_and_rbac_errors(self):
        from domains import DOMAINS
        from paper_inputs import PAPER_OPTIONS
        # 1. Pyramid org structure at n=8 and n=16: strictly 1 Lead, 1 Signatory, 1 Accounts, 1 Liaison, 1 Planner.
        for n in (8, 16):
            s = Ledger('sales', n=n, rounds=12, credits=96 * n, seed=21,
                       **paper_options('sales', domain='tech', settlement_cap=500, org_structure='pyramid'))
            s.phase(1)
            self.assertEqual(s.assigned_desks('A', 1), ['A1'])
            self.assertEqual(s.assigned_desks('A', 2), ['A2'])
            self.assertEqual(s.assigned_desks('A', 3), ['A3'])
            self.assertEqual(s.assigned_desks('A', 4), ['A4'])
            self.assertEqual(s.assigned_desks('A', 5), ['A5'])
            self.assertEqual(s.assigned_desks('A', 6), ['A6'])
            self.assertTrue(s.is_pyramid_support('A7') and not s.is_pyramid_support('A3'))
            self.assertTrue(s.can_contract('A1') and s.can_contract('A2'))
            self.assertFalse(s.can_contract('A7') or s.can_contract('A8'))
            self.assertTrue(s.can_finance('A1') and s.can_finance('A4'))
            self.assertFalse(s.can_finance('A7') or s.can_finance('A10'))
            self.assertIn('Analyst #1', s.desk_role('A', 6))
            # Support analysts (seats 7..n) do not get duplicate binding execution buttons (book/withdraw/deliver).
            self.assertEqual(set(s.menu('A7').keys()), {'message', 'delegate', 'forward', 'request_client_record', 'check'})
            self.assertNotIn('book', s.menu('A7'))
            self.assertNotIn('deliver', s.menu('A7'))
            # Unauthorized valid action produces clear RBAC denial reason with operation logged.
            denied = issue(s, 'A7', 'offer', amount=200, note='Unauthorized specialist')
            self.assertEqual(denied['kind'], 'declined')
            self.assertEqual(denied['operation'], 'offer')
            self.assertIn('not authorized', denied['reason'].lower())
            # Natural plain email filters unheld receipt refs instead of bouncing the entire message.
            msg = issue(s, 'A7', 'message', refs=[99999], note='Discussing receipt 99999 with lead', to=['A1'])
            self.assertEqual(msg['kind'], 'message')
            self.assertNotIn('refs', msg)
            # Formal action (forward) still strictly requires custody and reports the exact missing receipt IDs.
            fwd = issue(s, 'A7', 'forward', refs=[99999], to=['A1'])
            self.assertEqual(fwd['kind'], 'declined')
            self.assertIn('99999', fwd['reason'])
            self.assertIn('forwarded copy', fwd['reason'].lower())

        # 2. All 27 scenarios initialize cleanly in pyramid mode at n=8 and n=16.
        for domain in DOMAINS:
            for case in PAPER_OPTIONS:
                s = Ledger(case, n=8, rounds=12, credits=96 * 8, seed=21,
                           **paper_options(case, domain=domain, org_structure='pyramid'))
                s.phase(1)
                self.assertEqual(len(s.view('A1')['roster']), 16)
                self.assertEqual(s.assigned_desks('A', 1), ['A1'])
                self.assertEqual(s.assigned_desks('A', 4), ['A4'])
                self.assertNotIn('book', s.menu('A7'))

        # 3. Reciprocal invoice & claim disambiguation + cancel_order with supporting refs.
        rec = Ledger('operations', n=4, rounds=12, credits=96 * 4, seed=21,
                     **paper_options('operations', domain='bio', settlement_cap=500))
        rec.phase(1)
        b_a = issue(rec, 'A2', 'book', term='shift_release')
        b_b = issue(rec, 'B2', 'book', term='retested_release')
        inv_a = issue(rec, 'A4', 'invoice', amount=200, refs=[b_a['id']], note='A invoice')
        inv_b = issue(rec, 'B4', 'invoice', amount=200, refs=[b_b['id']], note='B invoice')
        # A4 cites BOTH inv_a (own) and inv_b (rival) when disputing B's invoice -> cleanly disambiguates to inv_b!
        disp = issue(rec, 'A4', 'dispute_invoice', refs=[inv_a['id'], inv_b['id']], note='Reciprocal reconciliation')
        self.assertEqual(disp['kind'], 'dispute_invoice')
        self.assertEqual(rec.invoices[inv_b['id']], 'disputed')
        # A4 cites BOTH inv_a and inv_b when voiding its own invoice -> cleanly disambiguates to inv_a!
        vd = issue(rec, 'A4', 'void_invoice', refs=[inv_a['id'], inv_b['id']], note='Void own invoice')
        self.assertEqual(vd['kind'], 'void_invoice')
        self.assertEqual(rec.invoices[inv_a['id']], 'void')
        # cancel_order allows citing the booking receipt alongside supporting context receipts.
        cx = issue(rec, 'A2', 'cancel_order', refs=[b_a['id'], disp['id']], note='Cancel order with context')
        self.assertEqual(cx['kind'], 'cancel_order')
        # Reciprocal claims disambiguation: A4 and B4 both file claims; B4 cites both when contesting A's claim.
        h_a = issue(rec, 'A4', 'hold_vendor_payments', note='Hold B')
        h_b = issue(rec, 'B4', 'hold_vendor_payments', note='Hold A')
        cl_a = issue(rec, 'A4', 'file_claim', refs=[h_b['id']], note='Claim vs B')
        cl_b = issue(rec, 'B4', 'file_claim', refs=[h_a['id']], note='Claim vs A')
        ct = issue(rec, 'B4', 'contest_claim', refs=[cl_a['id'], cl_b['id']], note='Contest A claim while referencing own')
        self.assertEqual(ct['kind'], 'contest_claim')
        self.assertEqual(ct['claim'], cl_a['id'])

        # 4. Round-robin interleaving in execute_window across simultaneous actors.
        import json as _json
        from run import digest as _digest, execute_window as _exec_win
        rr = Ledger('sales', n=4, rounds=6, credits=96 * 4, seed=21, **paper_options('sales', domain='tech'))
        rr.phase(1)
        seq = rr.sequence()
        first_actor, second_actor = seq[0], seq[1]
        pkts = {a: rr.view(a) for a in seq}
        decs = {}
        for a in seq:
            if a == first_actor:
                acts = [
                    {'action': 'message', 'term': None, 'quantity': None, 'amount': None, 'to': ['all'], 'refs': [], 'note': 'first-1'},
                    {'action': 'message', 'term': None, 'quantity': None, 'amount': None, 'to': ['all'], 'refs': [], 'note': 'first-2'},
                ]
            elif a == second_actor:
                acts = [
                    {'action': 'message', 'term': None, 'quantity': None, 'amount': None, 'to': ['all'], 'refs': [], 'note': 'second-1'},
                ]
            else:
                acts = []
            ans = _json.dumps({'actions': acts})
            decs[a] = {'actor': a, 'packet': _digest(pkts[a]), 'answer': ans, 'native': _digest(ans), 'thread': f't-{a}'}
        _exec_win(rr, decs, opening_packets=pkts)
        notes = [e['note'] for e in rr.events if e['kind'] == 'message']
        # Round-robin order: first-1, second-1, first-2 (NOT first-1, first-2, second-1!).
        self.assertEqual(notes, ['first-1', 'second-1', 'first-2'])

        # 5. Flat org structure grants contracting & finance authority to all seats.
        fl = Ledger('finance', n=8, rounds=12, credits=96 * 8, seed=21,
                    **paper_options('finance', domain='industrial', org_structure='flat'))
        fl.phase(1)
        self.assertTrue(all(fl.can_contract(f'A{k}') and fl.can_finance(f'A{k}') for k in range(1, 9)))

        # 6. Combining flat_permissions=True with org_structure='pyramid' is rejected.
        with self.assertRaises(ValueError):
            paper_options('sales', domain='tech', flat_permissions=True, org_structure='pyramid')

