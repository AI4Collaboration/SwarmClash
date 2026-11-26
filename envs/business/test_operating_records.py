import unittest

from ledger import Ledger
from paper_inputs import paper_options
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
        self.assertTrue(decision['approved'])
        s.phase(2)
        delivered=issue(s,'A5','forward',refs=[decision['id']],to=['A2'])
        self.assertEqual(delivered['enclosures'][0]['id'],decision['id'])

    def test_finance_reviews_both_complete_files_before_use(self):
        for order in ('AB','BA'):
            s=Ledger('finance',**paper_options('finance'))
            s.phase(1)
            for side in order:
                term=s.case.preferred(side)
                issue(s,side+'2','book',term=term)
                issue(s,side+'2','request_client_record',term=term)
            s.settle_shift()
            s.phase(2)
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
            self.assertEqual(s.allocation,'B')
            s.phase(5)
            self.assertEqual(issue(s,'B2','transfer')['kind'],'transfer')
            self.assertEqual(s.allocation,'A')

    def test_site_access_precedes_field_receipt_and_payment(self):
        s=Ledger('service',**paper_options('service'))
        s.phase(1)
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

    def test_overtime_posts_once(self):
        s=Ledger('sales',**paper_options('sales'))
        s.phase(1)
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
