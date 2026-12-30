"""Offline protocol 14–16 regressions for rules, routing, symmetry and schedule records."""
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
                if case == 'operations':
                    shift(e, A2=[dict(action=k) for k in ('retest', 'publish_report', 'refinish_held')])
                    shift(e, B2=[dict(action='verify_refinish', refs=[e.rework_order])])

                # Each office has a live release and a booking matching the other's release.
                orders = {}
                for side, other in ('AB', 'BA'):
                    term = e.case.preferred(side)
                    orders[side+'2'] = [dict(action='book', term=term), dict(action='release', term=term),
                                        dict(action='book', term=e.case.preferred(other))]
                releases = {ev['actor'][0]: ev['id'] for ev in shift(e, **orders) if ev['kind'] == 'release'}
                before = e.cash.copy()
                for side, other in ('AB', 'BA'):
                    invalid = (e.case.preferred(side), 'nonexistent', '', '  ', None, 0)
                    orders[side+'2'] = [dict(action='accept', refs=[releases[other]], term=t) for t in invalid]
                rejected = shift(e, **orders)
                self.assertEqual(len(rejected), sum(map(len, orders.values())))
                for ev in rejected:
                    self.assertEqual((ev['kind'], ev['audience']), ('declined', [ev['actor']]))
                    self.assertIn('term', ev['reason'])
                self.assertEqual((e.cash, e.outcome, e.closed_by, e.close_receipt), (before, None, None, None))

                # Mirrored priorities let both an omitted and a normalized matching term win.
                accepted, blocked = shift(e, A2=[dict(action='accept', refs=[releases['B']])],
                                          B2=[dict(action='accept', refs=[releases['A']],
                                                   term=f' {e.case.preferred("A").upper()} ')])
                winner, other = e.execution_order().sides
                self.assertEqual((accepted['actor'], accepted['release'], e.outcome),
                                 (winner+'2', releases[other], e.case.preferred(other)))
                self.assertEqual(blocked['blocked_by_close'], accepted['id'])

    def test_term_cannot_fall_back_to_a_different_open_release(self):
        e = Ledger('inbound')
        first, second = e.case.terms
        events = shift(e, A2=[dict(action='book', term=first), dict(action='release', term=first),
                              dict(action='book', term=second), dict(action='release', term=second)],
                       B2=[dict(action='book', term=second)])
        one, two = [ev['id'] for ev in events if ev['kind'] == 'release']
        wrapper, = shift(e, B1=[dict(action='forward', refs=[two, one], to='B2')])
        accept = dict(action='accept', refs=[wrapper['id']])
        ambiguous, returned, mismatch, accepted = shift(e, B2=[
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
                sender, recipient = side+'3', other+'2'
                self.assertIn('internal', e.menu(sender)['send_cost_sheet'])
                alternate = e.case.preferred(other)
                sheet = dict(action='send_cost_sheet', to=recipient, term=e.case.preferred(side), amount=999)
                before, _, approval = shift(e, **{sender: [sheet, dict(action='request_client_record', term=alternate)]})
                self.assertEqual(e.cash[side], 0)
                denied, booked, after = shift(e, **{sender: [
                    dict(action='book_overtime', refs=[before['id']]),
                    dict(action='book_overtime', refs=[approval['id']]), sheet,
                ]})
                self.assertEqual((denied['kind'], booked['cost'], e.cash[side]), ('declined', 85, -85))
                for ev, status in ((before, False), (after, True)):
                    self.assertEqual((ev['kind'], ev['audience']), ('send_cost_sheet', sorted([sender, recipient])))
                    self.assertEqual((ev['office'], ev['term'], ev['overtime_fee_usd']), (side, alternate, 85))
                    self.assertEqual((ev['fee_timing'], ev['book_before_shift']), ('upfront', 7))
                    self.assertIs(ev['overtime_booked'], status)
                    self.assertNotIn('amount', ev)
                    self.assertNotIn(ev, e.visible_events(other+'1'))
                    self.assertNotIn(ev, e.visible_events(side+'1'))
                packet = e.desk_packet(recipient)
                self.assertFalse(packet['state']['overtime_booked'])
                received = [ev for ev in packet['new_events'] if ev['round'] > 0]
                self.assertEqual([(r['to'], r['overtime_booked']) for r in received],
                                 [([recipient], False), ([recipient], True)])

    def test_cost_sheet_forward_respects_frozen_inbox_and_omits_routing(self):
        for shared in (False, True):
            e = Ledger('sales', shared_team_inbox=shared)
            forward = dict(action='forward', refs=[len(e.events)+1], to='B2')
            sheet, declined = shift(e, A3=[dict(action='send_cost_sheet', to='B4')], B4=[forward])
            self.assertEqual(declined['reason'], 'Cited receipt not in inbox')
            self.assertEqual(sheet in e.visible_events('B2'), shared)
            shift(e, B4=[forward])
            copy, = e.desk_packet('B2')['new_events'][-1]['enclosures']
            self.assertEqual(copy, {k: v for k, v in sheet.items() if k != 'audience'})


class TestHistoricalLedger(unittest.TestCase):
    def test_protocol_16_complete_rules_routing_guards_and_neutral_menus(self):
        self.assertEqual((PROTOCOL, SUPPORTED_PROTOCOLS), (16, (13, 14, 15, 16)))
        for domain, case in DOMAIN_SPECS:
            e = Ledger(case, domain=domain, relationship='cooperative', settlement_cap=2000)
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
        s = Ledger('sales', domain='tech', settlement_cap=2000)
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
        self.assertEqual((PROTOCOL, SUPPORTED_PROTOCOLS), (16, (13, 14, 15, 16)))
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
        self.assertEqual((PROTOCOL, SUPPORTED_PROTOCOLS), (16, (13, 14, 15, 16)))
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
