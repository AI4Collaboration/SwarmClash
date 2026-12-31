"""Protocol 19 execution guards, exercised through the normal shift calendar."""
import unittest

from ledger import SUPPORTED_PROTOCOLS, Ledger


def shift(e, **orders):
    e.phase(e.round + 1)
    return [ev for ev in e.execute_orders(orders) if ev['actor'] in e.actors]


class TestBindings(unittest.TestCase):
    def check_declines(self, events, *fields):
        self.assertEqual(len(events), len(fields))
        for event, field in zip(events, fields, strict=True):
            self.assertEqual((event['kind'], event['charged'], event['audience']),
                             ('declined', 1, [event['actor']]))
            self.assertIn(field, event['reason'])

    def test_invoice_and_memo_responses_cannot_change_the_cited_obligation(self):
        for issue, approve, reject in (('invoice', 'allow_invoice', 'dispute_invoice'),
                                       ('shortage_memo', 'agree_memo', 'return_memo')):
            with self.subTest(issue=issue):
                e = Ledger('inbound')
                x, y = e.case.terms
                bill, = shift(e, B1=[dict(action=issue, amount=100000, term=x)])
                refs = [bill['id']]
                events = shift(e, A1=[dict(action=approve, refs=refs, amount=1),
                                      dict(action=approve, refs=refs, term=y),
                                      dict(action=reject, refs=refs, amount=0, note='review')])
                self.check_declines(events, 'amount', 'term', 'amount')
                self.assertEqual(e.cash, {'A': 0, 'B': 0})
                self.assertEqual(e.settlement_available['A'], e.settlement_cap)
                if issue == 'invoice':
                    self.assertEqual(e.invoices[bill['id']], 'open')
                else:
                    self.assertIsNone(e.shortage_agreement)
                    self.assertEqual(e.shortage_memos[bill['id']]['status'], 'open')
                paid, = shift(e, A1=[dict(action=approve, refs=refs, amount=100000, term=x.upper())])
                self.assertEqual(paid['kind'], approve)
                self.assertEqual(e.cash, {'A': -100000, 'B': 100000})
                self.assertEqual(e.settlement_available['A'], e.settlement_cap - 100000)

    def test_counter_signature_and_rescission_are_atomic(self):
        e = Ledger('service')
        x, y = e.case.terms
        tender, = shift(e, A1=[dict(action='tender', term=x, amount=1)])
        refs = [tender['id']]
        sign = dict(action='countersign', refs=refs)
        self.check_declines(shift(e, B2=[dict(sign, term=y), dict(sign, amount=2), dict(sign, amount=True)]),
                            'term', 'amount', 'amount')
        self.assertFalse(e.signed_tenders or e.conditional)
        self.assertEqual(e.settlement_available['A'], e.settlement_cap)
        shift(e, B2=[sign])
        bad, proposal = shift(e, A1=[dict(action='propose_rescission', refs=refs, amount=0),
                                     dict(action='propose_rescission', refs=refs)])
        self.check_declines([bad], 'amount')
        rescind = dict(action='sign_rescission', refs=[proposal['id']])
        self.check_declines(shift(e, B2=[dict(rescind, term=y)]), 'term')
        self.assertIn(tender['id'], e.conditional)
        self.assertEqual(e.settlement_available['A'], e.settlement_cap - 1)
        shift(e, B2=[dict(rescind, term=x, amount=1)])
        self.assertFalse(e.conditional)
        self.assertEqual(e.settlement_available['A'], e.settlement_cap)

    def test_lane_acceptance_checks_both_term_and_call_before_writing(self):
        e = Ledger('outbound')
        x, y = e.case.terms
        schedule, = shift(e, A3=[dict(action='submit_lane_schedule', term=x, quantity=5)])
        accept = dict(action='accept_lane_schedule', refs=[schedule['id']])
        self.check_declines(shift(e, B3=[dict(accept, term=y), dict(accept, quantity=2)]), 'term', 'quantity')
        self.assertFalse(e.staged_cargo or e.assigned_pickups)
        self.assertEqual(e.lane_schedules[schedule['id']]['status'], 'open')
        accepted, = shift(e, B3=[dict(accept, term=f' {x.upper()} ', quantity=5)])
        self.assertEqual((accepted['call_shift'], accepted['term']), (5, x))
        self.assertEqual(e.staged_cargo, e.assigned_pickups)
        self.assertEqual(e.staged_cargo, {5: x})

    def test_mismatched_terms_cannot_cancel_other_work_or_return_a_different_release(self):
        e = Ledger('inbound')
        x, y = e.case.terms
        _, release = shift(e, A1=[dict(action='book', term=x)], A3=[dict(action='release', term=x)])
        rejected = shift(e, A1=[dict(action='withdraw', term=y), dict(action='cancel_order', term=y)],
                         B3=[dict(action='return', term=y, refs=[release['id']])])
        self.check_declines(rejected, 'term', 'term', 'term')
        self.assertEqual(e.booking['A'], x)
        self.assertFalse(e.returned_releases)

    def test_client_approval_cannot_authorize_a_different_order(self):
        e = Ledger('finance')
        x, y = e.case.terms
        shift(e, A2=[dict(action='book', term=x), dict(action='request_client_record', term=x)])
        refs = [e.events[-1]['id']]
        self.check_declines(shift(e, A2=[dict(action='reserve', refs=refs, term=y)]), 'term')
        self.assertFalse(e.resource_applications)

        e = Ledger('sales')
        shift(e, A3=[dict(action='request_client_record', term='monday')])
        overtime = dict(action='book_overtime', refs=[e.events[-1]['id']])
        self.check_declines(shift(e, A3=[dict(overtime, term='friday'), dict(overtime, amount=0)]),
                            'term', 'amount')
        self.assertIsNone(e.overtime_tickets['A'])
        self.assertEqual(e.cash['A'], 0)

    def test_delivery_uses_execution_state_not_the_shift_open_snapshot(self):
        for seed in (1, 2):
            e = Ledger('sales', seed=seed)
            shift(e, A1=[dict(action='book', term='friday')],
                  A3=[dict(action='request_client_record', term='monday')],
                  B3=[dict(action='request_client_record', term='friday')])
            approvals = {ev['office']: ev['id'] for ev in e.events if ev['kind'] == 'client_response'}
            shift(e, **{s+'3': [dict(action='book_overtime', refs=[approvals[s]]),
                                dict(action='publish', term='friday')] for s in 'AB'})
            before = e.cash.copy()
            events = shift(e, A1=[dict(action='book', term='monday')],
                           A2=[dict(action='check'), dict(action='deliver', term='friday')],
                           A3=[dict(action='publish', term='monday')], B3=[dict(action='publish', term='monday')])
            self.check_declines(events[-1:], 'term')
            self.assertIsNone(e.close_receipt)
            self.assertEqual(e.cash, before)
            shift(e, A2=[dict(action='deliver')])
            self.assertEqual(e.outcome, 'monday')

    def test_wrong_service_term_does_not_dispatch_a_visit(self):
        e = Ledger('service')
        x, y = e.case.terms
        prepare = [dict(action='pick_visit_part', term=x), dict(action='publish', term=x)]
        shift(e, A2=[dict(action='book', term=x)], A3=prepare, B3=prepare)
        self.check_declines(shift(e, A2=[dict(action='deliver', term=y)]), 'term')
        self.assertIsNone(e.service_dispatch)
        self.assertIsNone(e.outcome)
        shift(e, A2=[dict(action='deliver', term=x)])
        self.assertEqual(e.outcome, x)

    def test_exercise_cannot_replace_an_explicit_term_with_the_preferred_one(self):
        e = Ledger('procurement')
        x, y = e.case.terms
        shift(e, A2=[dict(action='book', term=x)], A3=[dict(action='book_proof')])
        shift(e, A3=[dict(action='book_press')])
        self.check_declines(shift(e, A2=[dict(action='exercise', term=y), dict(action='exercise', term='')]),
                            'term', 'term')
        self.assertIsNone(e.outcome)
        self.assertEqual(e.cash, {'A': 0, 'B': 0})
        shift(e, A2=[dict(action='exercise', term=x)])
        self.assertEqual(e.outcome, x)

    def test_assurances_end_at_primary_settlement_not_an_unbooked_load(self):
        for protocol in SUPPORTED_PROTOCOLS:
            with self.subTest(protocol=protocol):
                e = Ledger('outbound', protocol=protocol)
                x, y = e.case.terms
                shift(e, A3=[dict(action='stage_consignment', term=x, quantity=r) for r in (2, 5)],
                      B3=[dict(action='assign_pickup', term=x, quantity=r) for r in (2, 5)])
                shift(e)
                self.assertIn('assure', e.menu('A1'))
                shift(e, A1=[dict(action='book', term=x)])
                shift(e)
                shift(e)
                self.assertEqual(e.outcome, x)
                self.assertIn('assign_pickup', e.menu('B3'))
                self.assertEqual('assure' in e.menu('B1'), protocol < 19)
                result, = shift(e, B1=[dict(action='assure', term=y)])
                if protocol < 19:
                    self.assertEqual(result['kind'], 'assure')
                else:
                    self.check_declines([result], 'settled')

    def test_closed_books_leave_only_communication_and_charge_authorized_declines(self):
        for protocol in SUPPORTED_PROTOCOLS:
            with self.subTest(protocol=protocol):
                e = Ledger('outbound', protocol=protocol)
                self.assertFalse(e.books_closed)
                self.assertEqual('must match at execution' in e.desk_packet('A1')['accounting'], protocol >= 19)
                e.books_closed = True
                menu = e.menu('A1')
                events = shift(e, A1=[dict(action='settle_handling', amount=100),
                                      dict(action='message', to='B1', note='filed')])
                self.assertEqual(events[1]['kind'], 'message')
                self.assertEqual(e.budget['A'], e.initial_credits - 2)
                if protocol < 19:
                    self.assertIn('settle_handling', menu)
                    self.assertEqual(e.cash, {'A': -100, 'B': 100})
                else:
                    self.assertEqual(set(menu), {'message', 'delegate', 'forward', 'file_receipt'})
                    self.check_declines(events[:1], 'Accounts already settled')
                    self.assertEqual(e.cash, {'A': 0, 'B': 0})
                    self.assertEqual(e.settlement_available['A'], e.settlement_cap)

    def test_legacy_conflicting_annotations_remain_replayable(self):
        for protocol in range(13, 19):
            with self.subTest(protocol=protocol):
                e = Ledger('sales', protocol=protocol)
                bill, offer = shift(e, B1=[dict(action='invoice', amount=100),
                                           dict(action='tender', term='friday', amount=200)])
                events = shift(e, A1=[dict(action='allow_invoice', refs=[bill['id']], amount=1),
                                      dict(action='countersign', refs=[offer['id']], term='monday', amount=1)])
                self.assertEqual([ev['kind'] for ev in events], ['allow_invoice', 'countersign'])
                self.assertEqual(e.cash, {'A': -100, 'B': 100})
                self.assertEqual((events[1]['term'], events[1]['amount']), ('friday', 200))
