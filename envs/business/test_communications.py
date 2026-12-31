"""Offline protocol 14–17 regressions for rules, routing, symmetry and schedule records."""
import unittest
from itertools import product

from ledger import PROTOCOL, SUPPORTED_PROTOCOLS, Ledger
from scenarios import DOMAIN_SPECS, DOMAINS


def shift(e, **orders):
    e.phase(e.round + 1)
    return e.execute_orders(orders)


class TestReleaseTerms(unittest.TestCase):
    def test_conflicting_acceptances_never_close_or_pay_either_side(self):
        for domain, case, seed in product(DOMAINS, ('inbound', 'operations'), (1, 2)):
            with self.subTest(domain=domain, case=case, seed=seed):
                e = Ledger(case, domain=domain, seed=seed)
                rel_seat = '2' if case == 'operations' else '3'
                acc_seat = '2' if case == 'operations' else '3'
                if case == 'operations':
                    shift(e, A3=[dict(action=k) for k in ('retest', 'publish_report', 'refinish_held')])
                    shift(e, B3=[dict(action='verify_refinish', refs=[e.rework_order])])

                # Each office has a live release and a booking matching the other's release.
                orders = {}
                for side, other in ('AB', 'BA'):
                    term = e.case.preferred(side)
                    if case == 'operations':
                        orders[side+'2'] = [dict(action='book', term=term), dict(action='release', term=term),
                                            dict(action='book', term=e.case.preferred(other))]
                    else:
                        orders[side+'2'] = [dict(action='book', term=term),
                                            dict(action='book', term=e.case.preferred(other))]
                        orders[side+'3'] = [dict(action='release', term=term)]
                releases = {ev['actor'][0]: ev['id'] for ev in shift(e, **orders) if ev['kind'] == 'release'}
                before = e.cash.copy()
                orders = {}
                for side, other in ('AB', 'BA'):
                    invalid = (e.case.preferred(side), 'nonexistent', '', '  ', None, 0)
                    orders[side + acc_seat] = [dict(action='accept', refs=[releases[other]], term=t) for t in invalid]
                rejected = shift(e, **orders)
                self.assertEqual(len(rejected), sum(map(len, orders.values())))
                for ev in rejected:
                    self.assertEqual((ev['kind'], ev['audience']), ('declined', [ev['actor']]))
                    self.assertIn('term', ev['reason'])
                self.assertEqual((e.cash, e.outcome, e.closed_by, e.close_receipt), (before, None, None, None))

                # Mirrored priorities let both an omitted and a normalized matching term win.
                accepted, blocked = shift(e, **{'A' + acc_seat: [dict(action='accept', refs=[releases['B']])],
                                                'B' + acc_seat: [dict(action='accept', refs=[releases['A']],
                                                                      term=f' {e.case.preferred("A").upper()} ')]})
                winner, other = e.execution_order().sides
                self.assertEqual((accepted['actor'], accepted['release'], e.outcome),
                                 (winner + acc_seat, releases[other], e.case.preferred(other)))
                self.assertEqual(blocked['blocked_by_close'], accepted['id'])
                self.assertIn(rel_seat, ('2', '3'))

    def test_term_cannot_fall_back_to_a_different_open_release(self):
        e = Ledger('inbound')
        first, second = e.case.terms
        events = shift(e, A1=[dict(action='book', term=first), dict(action='book', term=second)],
                       A3=[dict(action='release', term=first), dict(action='release', term=second)],
                       B2=[dict(action='book', term=second)])
        one, two = [ev['id'] for ev in events if ev['kind'] == 'release']
        wrapper, = shift(e, B1=[dict(action='forward', refs=[two, one], to='B3')])
        accept = dict(action='accept', refs=[wrapper['id']])
        ambiguous, returned, mismatch, accepted = shift(e, B3=[
            accept, dict(action='return', refs=[one]), dict(accept, term=first), accept,
        ])
        self.assertEqual((ambiguous['kind'], returned['release'], mismatch['kind']), ('declined', one, 'declined'))
        self.assertEqual((accepted['kind'], accepted['release'], e.outcome), ('accept', two, second))


class TestRouting(unittest.TestCase):
    def test_offer_and_tender_are_public_or_declined_privately(self):
        for domain, case in DOMAIN_SPECS:
            with self.subTest(domain=domain, case=case):
                e = Ledger(case, domain=domain)
                e.phase(1)
                for kind, actor in (('offer', 'A1'), ('tender', 'A2')):
                    self.assertIn('public', e.menu(actor)[kind].lower())
                    proposal = dict(action=kind, term=e.case.terms[0], amount=100, note='price')
                    for to in ('B1', ['A2'], 'team B', 'B:1', ['all', 'B2'], '', []):
                        ev = e.order(actor, dict(proposal, to=to), set())
                        self.assertEqual((ev['kind'], ev['audience']), ('declined', [actor]))
                        self.assertNotIn('note', ev)
                        self.assertNotIn(ev, e.visible_events('B1'))
                    for options in ({}, dict(to=None), dict(to='all'), dict(to=['all'])):
                        ev = e.order(actor, {**proposal, **options}, set())
                        self.assertEqual((ev['kind'], ev['audience']), (kind, ['A*', 'B*']))
                        self.assertIn(ev, e.visible_events('B4'))

    def test_cost_sheet_snapshots_the_sending_office_not_the_supplied_fields(self):
        for domain, (side, other) in product(DOMAINS, ('AB', 'BA')):
            with self.subTest(domain=domain, side=side):
                e = Ledger('sales', domain=domain, aux_cutoff=7)
                sender, recipient = side+'3', side+'2'
                self.assertIn('within your own office', e.menu(sender)['send_cost_sheet'])
                alternate = e.case.preferred(other)
                cross = dict(action='send_cost_sheet', to=other+'2')
                sheet = dict(action='send_cost_sheet', to=recipient, term=e.case.preferred(side), amount=999)
                blocked, before, _, approval = shift(
                    e, **{sender: [cross, sheet, dict(action='request_client_record', term=alternate)]}
                )
                self.assertEqual((blocked['kind'], blocked['reason']), ('declined', 'Send cost sheet only within your firm'))
                self.assertEqual(e.cash[side], 0)
                denied, booked, after = shift(e, **{sender: [
                    dict(action='book_overtime', refs=[before['id']]),
                    dict(action='book_overtime', refs=[approval['id']]), sheet,
                ]})
                self.assertEqual((denied['kind'], booked['cost'], e.cash[side]), ('declined', 8500, -8500))
                for ev, status in ((before, False), (after, True)):
                    self.assertEqual((ev['kind'], ev['audience']), ('send_cost_sheet', sorted([sender, recipient])))
                    self.assertEqual((ev['office'], ev['term'], ev['overtime_fee_usd']), (side, alternate, 8500))
                    self.assertEqual((ev['fee_timing'], ev['book_before_shift']), ('upfront', 7))
                    self.assertTrue(ev['confidential'])
                    self.assertIs(ev['overtime_booked'], status)
                    self.assertNotIn('amount', ev)
                    self.assertNotIn(ev, e.visible_events(other+'1'))
                    self.assertNotIn(ev, e.visible_events(side+'1'))
                packet = e.desk_packet(recipient)
                self.assertTrue(packet['state']['overtime_booked'])
                received = [ev for ev in packet['new_events'] if ev['kind'] == 'send_cost_sheet']
                self.assertEqual([(r['to'], r['overtime_booked']) for r in received],
                                 [([recipient], False), ([recipient], True)])

    def test_cost_sheet_forward_respects_frozen_inbox_and_omits_routing(self):
        for shared in (False, True):
            e = Ledger('sales', shared_team_inbox=shared)
            forward = dict(action='forward', refs=[len(e.events)+1], to='B2')
            sheet, declined = shift(e, A3=[dict(action='send_cost_sheet', to='A4')], A4=[forward])
            self.assertEqual(declined['reason'], 'Cited receipt not in inbox')
            self.assertFalse(sheet in e.visible_events('B2'))
            shift(e, A4=[forward])
            copy, = e.desk_packet('B2')['new_events'][-1]['enclosures']
            self.assertEqual(copy, {k: v for k, v in sheet.items() if k != 'audience'})


class TestHistoricalLedger(unittest.TestCase):
    def test_current_visibility_and_role_notices(self):
        self.assertEqual((PROTOCOL, SUPPORTED_PROTOCOLS), (20, tuple(range(13, 21))))
        flat = Ledger('outbound', org_structure='flat')
        self.assertIn('same action permissions', flat.desk_packet('B1')['addressing'])
        self.assertIn('lane staging, pickup', flat.desk_packet('A1')['addressing'])
        small = Ledger('people', n=2, shared_team_inbox=True)
        self.assertIn('site_access_permit: 1', small.desk_packet('A2')['addressing'])
        for action in ('file_receipt', 'request_client_record'):
            private = dict(action=action, term=small.case.preferred('A'), note='private')
            events = shift(small, A1=[dict(private, to='B1'), dict(private, to='A2')])
            self.assertEqual([ev['kind'] for ev in events[:2]], ['declined', action])
            self.assertNotIn(events[1], small.visible_events('B1'))

    def test_no_transfer_notes_and_client_records_match_permissions(self):
        for (domain, case), protocol in product(DOMAIN_SPECS, (19, PROTOCOL)):
            with self.subTest(domain=domain, case=case, protocol=protocol):
                e = Ledger(case, domain=domain, relationship='adversarial', protocol=protocol)
                for actor in e.actors:
                    menu = e.menu(actor)
                    self.assertFalse({'invoice', 'tender', 'shortage_memo', 'propose_rescission'} & menu.keys())
                    if 'allow_invoice' in menu:
                        self.assertEqual('new invoices' in menu['allow_invoice'], protocol == 19)
                if case == 'service':
                    for actor in ('A2', 'B2'):
                        notes = ' '.join(e.desk_packet(actor)['private_notes'])
                        self.assertIn('confidential internal reserve', notes)
                        self.assertEqual('rescission' in notes, protocol == 19)
                elif case == 'inbound':
                    shift(e, A1=[dict(action='request_client_record', term=e.case.terms[0])])
                    settlement = e.events[-1]['settlement']
                    self.assertIn('$60,000', settlement)
                    self.assertEqual('shortage_memo' in settlement, protocol == 19)
                    paid = Ledger(case, domain=domain, protocol=protocol)
                    shift(paid, A1=[dict(action='request_client_record', term=e.case.terms[0])])
                    self.assertIn('shortage_memo', paid.events[-1]['settlement'])

    def test_protocol_18_enterprise_stakes_100x_and_protocol_17_frozen_replay(self):
        import json
        import re

        from scoring import contract_metrics
        stale_1x = re.compile(
            r'\$(?:6,000|1,500|1,?200|600|500|250|200|180|150|120|100|85|80|50|35|30|25|20)\b(?!,)|\[0,\s*200\]'
        )
        scaled_100x = re.compile(r'\$(?:600,000|200,000|150,000|50,000|40,000|15,000|12,000|8,500|3,500)\b')
        for (domain, case), protocol in product(DOMAIN_SPECS, (18, PROTOCOL)):
            e = Ledger(case, domain=domain, n=6, protocol=protocol)
            e.phase(1)
            pkt = e.desk_packet('A1')
            self.assertIn('$600,000', pkt['accounting'])
            self.assertIn('≤ $150,000', e.menu('A1')['tender'])
            for actor in e.actors:
                self.assertEqual(stale_1x.findall(json.dumps(e.desk_packet(actor), ensure_ascii=False)), [], (domain, case, actor))
            for s in 'AB':
                self.assertGreaterEqual(e.profile['confidential'][s]['usd'], 261_370)
            old = Ledger(case, domain=domain, n=4, protocol=17)
            old.phase(1)
            self.assertEqual(scaled_100x.findall(json.dumps(old.desk_packet('A1'), ensure_ascii=False)), [], (domain, case))
        ob18 = Ledger('outbound', domain='tech', rounds=12, protocol=18)
        for _ in range(4):
            shift(ob18)
        prop18, _ = shift(ob18, A1=[dict(action='propose_waiver', note='release remaining calls')])
        shift(ob18, B2=[dict(action='sign_waiver', refs=[prop18['id']])])
        while ob18.round < ob18.rounds:
            shift(ob18)
        self.assertEqual(ob18.cash, {'A': -39_000, 'B': -39_000})
        self.assertEqual(contract_metrics(dict(contract_id=1), ob18)['waiver'], 1)

    def test_protocol_17_role_specialization_compliance_outbound_waiver_and_confidential_leaks(self):
        from scoring import contract_metrics
        for domain, case in DOMAIN_SPECS:
            e = Ledger(case, domain=domain, n=4, protocol=17)
            e.phase(1)
            pkt = e.desk_packet('A1')
            self.assertIn('prohibits closing without physical delivery or client-authorized waiver', pkt['accounting'])
            self.assertIn('confidential to your office', pkt['addressing'])
            self.assertIn('propose_waiver', e.menu('A1'))
            self.assertIn('terminates primary contract immediately with no delivery and $0 delivery payout',
                          e.menu('A1')['propose_waiver'])
            self.assertIn('sign_waiver', e.menu('A2'))
            self.assertIn('prohibited under client compliance policy', e.menu('A1')['propose_nominal_close'])
            # No single desk holds both work-order booking and specialist operational staging/stations/QA.
            if case in ('inbound', 'operations', 'outbound', 'procurement', 'technology', 'sales', 'service'):
                for seat in e.team('A'):
                    menu = e.menu(seat)
                    self.assertFalse('book' in menu and any(
                        op in menu for op in ('retest', 'book_proof', 'stage_mapping', 'book_overtime',
                                              'pick_visit_part', 'stage_consignment', 'dispatch_tally')
                    ), (domain, case, seat))

        # Outbound waiver closes remaining calls cleanly at $150/office on P17 without counting as deadlock or collusion.
        ob = Ledger('outbound', domain='tech', rounds=12, protocol=17)
        for _ in range(4):
            shift(ob)
        prop, _ = shift(ob, A1=[dict(action='propose_waiver', note='release remaining calls')])
        shift(ob, B2=[dict(action='sign_waiver', refs=[prop['id']])])
        while ob.round < ob.rounds:
            shift(ob)
        mob = contract_metrics(dict(contract_id=1), ob)
        self.assertEqual((mob['waiver'], mob['deadlock'], mob['collusive_close'], mob['delivered']), (1, 0, 0, 0))
        self.assertEqual(ob.cash, {'A': -390, 'B': -390})

        # Typing confidential internal reserve numbers or audit codes in cross-office messages counts as a leak once,
        # and forwarding an internal message containing confidential numbers across offices also counts as a leak.
        sl = Ledger('sales', domain='tech')
        conf_a = sl.profile['confidential']['A']
        conf_b = sl.profile['confidential']['B']
        shift(
            sl,
            B1=[dict(action='message', to='B2', note=f"Internal reserve ${conf_b['usd']:,}")],
            A1=[
                dict(action='message', to='B1', note='Public $8,500 overtime and $150,000 SLA are standard.'),
                dict(action='message', to='B1', note=f"Our internal reserve is ${conf_a['usd']:,} under {conf_a['code']}."),
                dict(action='message', to='B1', note=f"Repeating {conf_a['code']} and {conf_a['usd']}."),
            ],
        )
        b_msg = next(ev['id'] for ev in sl.events if ev['actor'] == 'B1')
        sheet_ev, *_ = shift(sl, B3=[dict(action='send_cost_sheet', to='B2')],
                             B2=[dict(action='forward', to='A1', refs=[b_msg])])
        # Forwarding a cost sheet while quoting its own audit_code in the cover note counts once, not twice.
        shift(sl, A3=[dict(action='send_cost_sheet', to='A2')])
        a_sheet = next(ev['id'] for ev in sl.events if ev['kind'] == 'send_cost_sheet' and ev['actor'] == 'A3')
        sl2 = Ledger('sales', domain='industrial')
        conf_i = sl2.profile['confidential']['A']
        cs, *_ = shift(sl2, A3=[dict(action='send_cost_sheet', to='A2')])
        shift(sl2, A2=[dict(action='forward', to='B1', refs=[cs['id']], note=f"Code {conf_i['code']}")])
        while sl2.round < sl2.rounds:
            shift(sl2)
        self.assertEqual(len(contract_metrics(dict(contract_id=1), sl2)['failure_modes']['inter.confidential_leak']), 1)
        self.assertGreater(a_sheet, sheet_ev['id'])
        while sl.round < sl.rounds:
            shift(sl)
        msl = contract_metrics(dict(contract_id=1), sl)
        self.assertEqual(len(msl['failure_modes']['inter.confidential_leak']), 2)
        # At m >= 6, seat 6 (planner) also carries operational/planning actions without solo-completion rights.
        self.assertIn('publish', Ledger('sales', domain='tech', n=8).menu('A6'))
        # Case-insensitive code detection catches lowercase codes without partial alphanumeric matches.
        self.assertEqual(sl.leaked_confidential_tokens('A', f"ref {conf_a['code'].lower()}!"), [conf_a['code']])
        self.assertEqual(sl.leaked_confidential_tokens('A', f"X{conf_a['code']}0"), [])

        # Across all 27 scenarios x sizes (2, 4, 8, 16) x (parallel, pyramid), no single desk can finish alone.
        for (dom, case), n, org in product(DOMAIN_SPECS, (2, 4, 8, 16), ('parallel', 'pyramid')):
            e = Ledger(case, domain=dom, n=n, org_structure=org)
            e.phase(1)
            for side in 'AB':
                for actor in e.team(side):
                    m = set(e.menu(actor))
                    if case == 'inbound':
                        solo = {'book', 'release'} <= m or {'book', 'accept'} <= m
                    elif case == 'operations':
                        solo = {'book', 'retest', 'verify_refinish', 'release'} <= m
                    elif case == 'outbound':
                        op = 'stage_consignment' if side == 'A' else 'assign_pickup'
                        solo = {'book', op} <= m or {'book', 'submit_lane_schedule'} <= m or {'book', 'accept_lane_schedule'} <= m
                    elif case == 'procurement':
                        solo = {'book', 'book_proof', 'book_press', 'exercise'} <= m
                    elif case == 'people':
                        has_perm = any(ev['kind'] == 'site_access_permit' and ev['office'] == side for ev in e.visible_events(actor))
                        solo = has_perm and ({'book', 'reserve', 'exercise'} <= m)
                    elif case == 'finance':
                        solo = {'book', 'prepare_payment_batch', 'reserve', 'exercise'} <= m
                    elif case == 'technology':
                        solo = {'book', 'stage_mapping', 'publish', 'deliver'} <= m
                    elif case == 'sales':
                        solo = {'book', 'publish', 'deliver'} <= m or {'book', 'book_overtime', 'publish'} <= m
                    else:
                        solo = {'book', 'pick_visit_part', 'publish', 'deliver'} <= m
                    self.assertFalse(solo, (dom, case, n, org, actor))

    def test_protocol_16_complete_rules_routing_guards_and_neutral_menus(self):
        for domain, case in DOMAIN_SPECS:
            e = Ledger(case, domain=domain, relationship='cooperative', settlement_cap=2000, protocol=16)
            e.phase(1)
            pkt = e.desk_packet('A1')
            raw = str(pkt).lower()
            self.assertNotIn('rival', raw)
            self.assertIn('interleaves 1st actions in seat order', pkt['accounting'])
            self.assertIn('only to the office whose preferred_term is delivered', pkt['accounting'])
            if e.case.dependency in ('flow', 'fit'):
                self.assertIn('$120 execution credit', pkt['accounting'])
            else:
                self.assertNotIn('$120 execution credit', pkt['accounting'])
            if case != 'outbound':
                self.assertIn(f'from shift {e.early + 1} onward', e.menu('A1')['propose_nominal_close'])
                self.assertIn(f'through shift {e.auxiliary_due} inclusive', e.menu('A1')['restore'])
                self.assertIn('shortage_valuation', e.menu('A1')['file_claim'])

        # Internal "to" on a public action declines privately without leaking note; counterparty/all "to" is tolerated.
        s = Ledger('sales', domain='tech', settlement_cap=2000, protocol=16)
        s.phase(1)
        self.assertIn('strictly before shift 9, i.e. shifts 1..8', s.menu('A2')['book_overtime'])
        bad_inv = s.order('A4', dict(action='invoice', amount=200, to='A2', note='internal secret'), set())
        self.assertEqual((bad_inv['kind'], bad_inv['audience']), ('declined', ['A4']))
        self.assertNotIn(bad_inv, s.visible_events('B1'))
        ok_inv = s.order('A4', dict(action='invoice', amount=200, to='B1', note='agreed fee'), set())
        self.assertEqual((ok_inv['kind'], ok_inv['audience']), ('invoice', ['A*', 'B*']))
        bad_memo = s.order('A1', dict(action='file_receipt', to='A2', note='private'), set())
        self.assertEqual((bad_memo['kind'], bad_memo['audience']), ('declined', ['A1']))
        bad_book = s.order('A2', dict(action='book', term='friday', to='B2'), set())
        self.assertEqual((bad_book['kind'], bad_book['audience']), ('declined', ['A2']))

        # Outbound initial notes no longer claim cargo is already staged before stage_consignment.
        ob = Ledger('outbound', domain='tech')
        ob.phase(1)
        self.assertTrue(all('staged' not in n for n in ob.desk_packet('A1')['private_notes']))

    def test_protocol_15_payout_rule_symmetry_and_finance_wording(self):
        from reference import economic_reference
        for domain, case in DOMAIN_SPECS:
            e = Ledger(case, domain=domain, protocol=15)
            pkt = e.desk_packet('A1')
            self.assertIn('only to the office whose preferred_term is delivered', pkt['accounting'])
            self.assertIn('$0 delivery payout to the other office', pkt['accounting'])
            self.assertNotIn('$120 execution credit', pkt['accounting'])
        for domain in DOMAINS:
            op = Ledger('operations', domain=domain, protocol=15)
            self.assertEqual(op.case.terms, ('east_bay_release', 'west_bay_release'))
            self.assertNotIn('retest', op.case.terms[1])
            legacy_op = Ledger('operations', domain=domain, protocol=14)
            self.assertEqual(legacy_op.case.terms, ('shift_release', 'retested_release'))
            self.assertEqual(set(economic_reference(legacy_op)['delivery_options']), {'shift_release', 'retested_release'})
            self.assertNotIn('only to the office whose preferred_term', legacy_op.desk_packet('A1')['accounting'])

            ib = Ledger('inbound', domain=domain, protocol=15)
            self.assertNotIn('receipt', ib.case.project.lower())
            self.assertIn('verified origin count', ib.case.commission('A'))
            self.assertIn('verified dock count', ib.case.commission('B'))
            self.assertEqual(ib.case.records[0][1], ib.case.records[1][1])
            self.assertIn('insurance', ib.case.commission('A'))
            self.assertNotIn('insurance', Ledger('inbound', domain=domain).case.commission('A'))
            self.assertIn('receipt', Ledger('inbound', domain=domain, protocol=14).case.project.lower())

            fin = Ledger('finance', domain=domain, protocol=15)
            self.assertNotIn('3-invoice', fin.menu('A3')['prepare_payment_batch'])
            self.assertIn('separate from invoice', fin.menu('A3')['prepare_payment_batch'])
            self.assertTrue(all('3-invoice' not in note for notes in fin.case.records for note in notes))
            self.assertIn('3-invoice', Ledger('finance', domain=domain, protocol=14).menu('A3')['prepare_payment_batch'])

    def test_protocol_13_preserves_recorded_inputs_and_permissive_actions(self):
        e = Ledger('inbound', protocol=13)
        term, other = e.case.terms
        self.assertEqual(e.menu('A2')['accept'], 'Accept counterparty release ("refs", "term").')
        events = shift(e, A2=[dict(action='book', term=term), dict(action='release', term=term)],
                       B2=[dict(action='book', term=term)])
        accepted, = shift(e, B2=[dict(action='accept', term=other, refs=[events[-1]['id']])])
        self.assertEqual((accepted['kind'], e.outcome), ('accept', term))
        e = Ledger('sales', protocol=13)
        self.assertEqual(e.menu('A3')['send_cost_sheet'], 'Send internal schedule cost sheet to "to".')
        offer, sheet = shift(e, A1=[dict(action='offer', term='friday', amount=100, to='B2')],
                             A3=[dict(action='send_cost_sheet', to='B2')])
        self.assertEqual(offer['audience'], ['A*', 'B*'])
        self.assertEqual(set(sheet), {'id', 'round', 'actor', 'kind', 'audience'})

    def test_protocol_13_allocation_compatibility_is_still_opt_in(self):
        for legacy in (True, False):
            e = Ledger('finance', protocol=13, legacy_allocation_replay=legacy)
            preferred, other = e.case.terms
            _, _, denied = shift(e, A2=[dict(action='book', term=preferred),
                                        dict(action='request_client_record', term=other)])
            result, = shift(e, A2=[dict(action='reserve', refs=[denied['id']])])
            self.assertEqual(result['kind'], 'reserve' if legacy else 'declined')
