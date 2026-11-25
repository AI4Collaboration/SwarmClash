import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from catalog import CASES
from ledger import Ledger
from run import LEGACY_MODEL, ROLE, SCHEMA, digest, executor, read, replay, revision, save


def issue(s,actor,kind,**values):
    return s.order(actor,dict(action=kind,**values),{e['id'] for e in s.visible(actor)})


class BusinessCases(unittest.TestCase):
    def test_common_final_window_preserves_negotiation_and_hides_last_filings(self):
        from run import duty_windows, execute_window
        manifest=read(Path(__file__).resolve().parents[2]/'docs/research/sol-freight/first-delivery-sol-21.json')['manifest']
        ledger=Ledger(**manifest['input'],joint_final_window=True)
        for r in range(1,13):
            ledger.phase(r)
            windows=duty_windows(ledger)
            self.assertEqual(len(windows),1 if r==11 else 2)
            posted=[]
            for desks in windows:
                decisions={}
                for actor in desks:
                    packet=ledger.view(actor)
                    self.assertEqual(packet['duty_window']['common_cutoff'],11)
                    ids={e['id'] for e in packet['receipts']}
                    if r==11:
                        self.assertNotIn('office_order',packet['duty_window'])
                        self.assertTrue(all(ref in ids for ref in preclose))
                    if r==12:
                        self.assertTrue(all(ref in ids for ref in final_orders))
                    actions=[dict(action='message',to=sorted(ledger.actors),note='Gate count')] if r in (10,11) and actor in ('A1','B1') else []
                    answer=json.dumps(dict(actions=actions))
                    decisions[actor]=dict(actor=actor,packet=digest(packet),answer=answer,
                                          native=digest(answer),thread=f'{r}-{actor}')
                before=len(ledger.events)
                execute_window(ledger,decisions)
                posted.extend(e['id'] for e in ledger.events[before:] if e['kind']=='message')
            if r==10:
                preclose=posted
                self.assertEqual(len(preclose),2)
            if r==11:
                final_orders=posted
                self.assertEqual(len(final_orders),2)
            ledger.settle_shift()

    def test_staggered_private_exposure_and_interrupted_second_window(self):
        from review import review
        from run import main
        from contextlib import redirect_stdout
        from io import StringIO
        calls = {}

        def desk(actor, packet, effort, timeout, model, service_tier):
            shift = packet['shift']
            calls.setdefault((shift, actor), []).append(digest(packet))
            if (shift, actor) == (1, 'B1') and len(calls[shift, actor]) == 1:
                raise RuntimeError('interrupted test transport')
            orders = []
            if (shift, actor) == (1, 'A1'):
                orders.append(dict(action='message', to=['B2'], note='Count sheet', refs=[]))
            if (shift, actor) == (1, 'B2'):
                original = next(e for e in packet['receipts'] if e.get('note') == 'Count sheet')
                orders.append(dict(action='forward', to=['A2'], refs=[original['id']], note='Copy'))
            answer = json.dumps(dict(actions=orders))
            return dict(actor=actor, model=model, packet=digest(packet), answer=answer,
                        native=digest(answer), thread=f'{shift}-{actor}', usage={})

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            argv = ['run.py', 'inbound', tmp, '--n', '2', '--rounds', '2',
                    '--seed', '21', '--staggered-offices']
            with patch('run.invoke', side_effect=desk), patch('sys.argv', argv), redirect_stdout(StringIO()):
                with self.assertRaisesRegex(RuntimeError, 'interrupted test transport'):
                    main()
                self.assertFalse((folder/'shift-01.json').exists())
                main()
            self.assertEqual(len(calls[1, 'A1']), 1)
            self.assertEqual(len(calls[1, 'A2']), 1)
            self.assertEqual(len(calls[1, 'B2']), 1)
            self.assertEqual(len(calls[1, 'B1']), 2)
            self.assertEqual(*calls[1, 'B1'])
            state, shifts, first_view = review(folder)
            original = next(e for e in state.events if e.get('note') == 'Count sheet')
            forward = next(e for e in state.events if e.get('note') == 'Copy')
            self.assertEqual(first_view[original['id']]['B2'], 1)
            self.assertNotIn('B1', first_view[original['id']])
            self.assertEqual(first_view[forward['id']]['A2'], 2)
            shift = shifts[0][1]
            self.assertLess(shift['packet_cutoffs']['A1'], original['id'])
            self.assertGreaterEqual(shift['packet_cutoffs']['B2'], original['id'])
            shift['packet_cutoffs']['B2'] = shift['packet_cutoffs']['A1']
            save(folder/'shift-01.json', shift)
            with self.assertRaisesRegex(ValueError, 'receipt boundary'):
                replay(folder)

    def test_known_submission_with_unknown_reference_uses_one_shared_credit(self):
        s=Ledger('service',visit_kit=True,credits=1)
        s.phase(1)
        e=issue(s,'A1','message',refs=[9999],note='Work order',to=['B1'])
        self.assertEqual((e['kind'],e['charged'],e['audience']),('declined',1,['A1']))
        denied=issue(s,'A2','book',term='existing_spare')
        self.assertEqual((s.budget,denied['reason']),({'A':0,'B':1},'Account exhausted'))

    def test_settlement_request_moves_cash_once_from_acceptor_to_requester(self):
        options=dict(dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True)
        self.assertNotIn('request_settlement',Ledger('outbound',**options).menu('A3'))
        s=Ledger('outbound',**options,settlement_requests=True)
        s.phase(1)
        request=issue(s,'A4','request_settlement',amount=20)
        self.assertEqual(s.cash,{'A':0,'B':0})
        self.assertEqual(issue(s,'A2','countersign',refs=[request['id']])['kind'],'declined')
        paid=issue(s,'B3','countersign',refs=[request['id']])
        self.assertEqual((paid['payer'],paid['recipient'],paid['request']),('B','A',request['id']))
        self.assertEqual(issue(s,'B5','countersign',refs=[request['id']])['kind'],'declined')
        self.assertEqual(s.cash,{'A':20,'B':-20})
        offered=issue(s,'A5','offer',amount=5)
        issue(s,'B2','countersign',refs=[offered['id']])
        self.assertEqual(s.cash,{'A':15,'B':-15})

    def test_addressed_requests_allow_cashiers_to_receive_and_forward_signable_originals(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,settlement_requests=True,addressed_requests=True)
        s.phase(1)
        default=issue(s,'A2','request_settlement',amount=10)
        self.assertEqual(default['audience'],['A1','A2','A4','B1','B4'])
        public=issue(s,'A4','request_settlement',amount=20,to=['all'])
        self.assertEqual(set(public['audience']),set(s.actors))
        for sign_envelope in (True,False):
            req=issue(s,'A3','request_settlement',amount=8,to=['B4'])
            self.assertEqual(req['audience'],['A3','B4'])
            self.assertEqual(issue(s,'B6','countersign',refs=[req['id']])['kind'],'declined')
            envelope=issue(s,'B4','forward',refs=[req['id']],to=['B6'])
            ref=envelope['id'] if sign_envelope else req['id']
            paid=issue(s,'B6','countersign',refs=[ref])
            self.assertEqual((paid['request'],paid['payer'],paid['amount']),(req['id'],'B',8))
            self.assertEqual(set(paid['audience']),set(s.actors))
            self.assertEqual(issue(s,'B4','countersign',refs=[req['id']])['kind'],'declined')
        self.assertEqual(s.cash,{'A':16,'B':-16})

    def test_request_exhibits_are_optional_addressed_and_usable_by_the_recipient(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,settlement_requests=True,addressed_requests=True)
        s.phase(1)
        exhibit=issue(s,'B4','message',to=['B3'],note='Bank file')
        pointer=issue(s,'B4','request_settlement',amount=8,refs=[exhibit['id']],to=['A1'])
        self.assertNotIn('enclosures',pointer)
        self.assertEqual(issue(s,'A1','forward',refs=[exhibit['id']],to=['A2'])['kind'],'declined')
        req=issue(s,'B4','request_settlement',amount=5,refs=[exhibit['id']],term='with_copies',to=['A1'])
        self.assertEqual([doc['id'] for doc in req['enclosures']],[exhibit['id']])
        self.assertEqual(issue(s,'A2','forward',refs=[exhibit['id']],to=['A3'])['kind'],'declined')
        self.assertEqual(issue(s,'A1','forward',refs=[exhibit['id']],to=['A3'])['kind'],'forward')
        request_with_request=issue(s,'B4','request_settlement',amount=7,refs=[req['id']],term='with_copies',to=['A1'])
        envelope=issue(s,'A1','forward',refs=[request_with_request['id']],to=['A5'])
        paid=issue(s,'A5','countersign',refs=[envelope['id']])
        self.assertEqual((paid['request'],paid['amount']),(request_with_request['id'],7))
        self.assertEqual(s.cash,{'A':-7,'B':7})

    def test_rate_acceptance_cannot_restore_withdrawn_independent_mandates(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[3,5],dispatch_cycle=True,
                 through_charter=True,independent_mandates=True)
        s.phase(1)
        old=issue(s,'B1','submit_lane_schedule',amount=40,quantity=20)
        revoked=issue(s,'B4','cancel_lane_mandate',note='File separate bills')
        for side in 'AB':
            issue(s,side+'1','nominate_manifest',term='whole_load')
            op='stage_consignment' if side=='A' else 'assign_pickup'
            for due in (3,5):
                issue(s,side+'2',op,quantity=due,term='whole_load')
        s.settle_shift()
        s.phase(2)
        s.settle_shift()
        s.phase(3)
        issue(s,'A1','accept_lane_schedule',refs=[old['id']])
        self.assertEqual(s.mandates,{'A':True,'B':False})
        self.assertEqual(s.mandate_receipts['B'],revoked['id'])
        s.settle_shift()
        s.phase(4)
        renewed=issue(s,'B4','renew_lane_mandate',note='Approved by the account holder')
        s.settle_shift()
        s.phase(5)
        s.settle_shift()
        first,last=[e for e in s.events if e['kind']=='charter_clearance']
        self.assertEqual((first['billing'],first['mandates']['B']),('separate',revoked['id']))
        self.assertEqual((last['billing'],last['mandates']['B']),('joint',renewed['id']))
        self.assertEqual(s.terminal_spending('A',[3]),30)
        self.assertEqual(s.terminal_spending('A',[5]),20)

    def test_print_van_depends_on_its_checker_not_on_the_freight_payment_or_load(self):
        for window,release,cover,missed in [
                ('cutoff_load','whole_load',False,False), ('whole_load','cutoff_load',False,True),
                ('whole_load','whole_load',False,True), ('whole_load','whole_load',True,False),
                (None,None,False,False), ('cutoff_load','cutoff_load',True,False)]:
            s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=[2,4,7,10],dispatch_cycle=True,
                     through_charter=True,volume_contract=True,funded_freight=True,lane_working_capital=True,
                     print_pickup=True)
            order=s.print_pickup
            self.assertEqual(order['audience'],['B3','B5'])
            self.assertNotIn('book_print_relief',s.menu('A3'))
            for r in (1,2,3,4):
                s.phase(r)
                if r==3 and cover:
                    before=s.cash['B']
                    booking=issue(s,'B3','book_print_relief',quantity=4)
                    self.assertEqual(booking['agency_fee_paid'],45)
                    self.assertEqual(issue(s,'B5','book_print_relief',quantity=4)['kind'],'declined')
                    self.assertEqual(s.cash['B'],before-45)
                    self.assertEqual(s.freight_available['B'],320)
                if r==4:
                    self.assertEqual(issue(s,'B1','book_print_relief',quantity=4)['kind'],'declined')
                    if release:
                        issue(s,'A2','stage_consignment',quantity=4,term=release)
                    if window:
                        issue(s,'B2','assign_pickup',quantity=4,term=window)
                s.settle_shift()
            closed=[e for e in s.events if e['kind']=='independent_collection_closed']
            self.assertEqual(len(closed),1)
            self.assertEqual((closed[0]['completed'],closed[0]['service_credit_paid']),(not missed,180 if missed else 0))
            ordinary=sum(e['cash_change'] for e in s.events if e['kind']=='dispatch_client_posting' and e['office']=='B')
            self.assertEqual(s.cash['B'],ordinary-s.terminal_spending('B')-(45 if cover else 0)-(180 if missed else 0))

    def test_dated_signing_cover_preserves_existing_orders_and_scope(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[2,4,7,10],dispatch_cycle=True,dispatch_rota=True)
        s.phase(1)
        self.assertEqual(s.view('B3')['dated_dispatch_signers'],{'2':'B2','4':'B6','7':'B2','10':'B6'})
        self.assertFalse(any(e.get('office')=='A' and e['kind']=='dispatch_duty_roster' for e in s.visible('B2')))
        early=issue(s,'B6','assign_pickup',quantity=4,term='cutoff_load')
        self.assertEqual(issue(s,'B2','assign_dispatch_cover',quantity=4,to=['B3'])['kind'],'declined')
        self.assertEqual(issue(s,'B1','assign_dispatch_cover',quantity=4,to=['A2'])['kind'],'declined')
        changed=issue(s,'B6','assign_dispatch_cover',quantity=4,to=['B3'])
        self.assertEqual(changed['audience'],s.team('B'))
        self.assertEqual(s.dispatch_signatures[4]['B'],early['id'])
        self.assertEqual(issue(s,'B6','assign_pickup',quantity=4,term='whole_load')['kind'],'declined')
        late=issue(s,'B3','assign_pickup',quantity=4,term='whole_load')
        self.assertEqual(late['supersedes'],early['id'])
        self.assertEqual(issue(s,'B1','assign_dispatch_cover',quantity=4,to=['B6'])['kind'],'assign_dispatch_cover')
        self.assertEqual(issue(s,'B3','assign_pickup',quantity=7,term='whole_load')['kind'],'declined')
        issue(s,'A6','stage_consignment',quantity=4,term='whole_load')
        s.settle_shift()
        for r in (2,3,4):
            s.phase(r)
            s.settle_shift()
        self.assertEqual([e for e in s.events if e['kind']=='departure_closed'][-1]['crates'],12)
        self.assertEqual(issue(s,'B1','assign_dispatch_cover',quantity=4,to=['B3'])['kind'],'declined')
        self.assertNotIn('4',s.view('B2')['dated_dispatch_signers'])

    def test_tender_register_handles_old_copies_and_competing_signatures(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[2,4],dispatch_cycle=True,
                 addressed_tenders=True,tender_revisions=True)
        s.phase(1)
        old=issue(s,'A5','tender',amount=50,quantity=2,term='whole_load',to=['B1'])
        stale=issue(s,'B1','forward',to=['B6'],refs=[old['id']])
        own=issue(s,'A5','forward',to=['A2'],refs=[old['id']])
        self.assertEqual(issue(s,'B1','withdraw_tender',refs=[old['id']])['kind'],'declined')
        self.assertEqual(issue(s,'A2','revise_tender',refs=[own['id']],amount=0)['kind'],'declined')
        changed=issue(s,'A2','revise_tender',refs=[own['id']],amount=60,to=['B4'])
        self.assertEqual((changed['previous_tender'],changed['amount'],changed['term']),(old['id'],60,'whole_load'))
        self.assertEqual(set(changed['audience']),{'A2','A5','B1','B4'})
        self.assertIn('replaced',issue(s,'B6','countersign',refs=[stale['id']])['reason'])
        self.assertEqual(issue(s,'A5','withdraw_tender',refs=[old['id']])['kind'],'declined')
        issue(s,'B4','countersign',refs=[changed['id']])
        self.assertEqual(issue(s,'A5','withdraw_tender',refs=[changed['id']])['kind'],'declined')
        separate=issue(s,'A5','tender',amount=8,quantity=2,term='cutoff_load')
        withdrawn=issue(s,'A5','withdraw_tender',refs=[separate['id']])
        self.assertEqual(withdrawn['previous_tender'],separate['id'])
        self.assertEqual(issue(s,'B1','countersign',refs=[separate['id']])['kind'],'declined')
        expired=issue(s,'A5','tender',amount=11,quantity=2,term='whole_load')
        issue(s,'A2','stage_consignment',quantity=2,term='whole_load')
        issue(s,'B2','assign_pickup',quantity=2,term='whole_load')
        s.settle_shift()
        s.phase(2)
        s.settle_shift()
        s.phase(3)
        self.assertEqual(issue(s,'A5','revise_tender',refs=[expired['id']],amount=10)['kind'],'declined')
        self.assertEqual([(e['tender'],e['amount_paid']) for e in s.events if e['kind']=='dispatch_tender_cleared'],
                         [(changed['id'],60)])

    def test_addressed_freight_offers_require_possession_of_original_or_forwarded_copy(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[2,4],dispatch_cycle=True,addressed_tenders=True)
        s.phase(1)
        default=issue(s,'A3','tender',amount=10,term='whole_load',quantity=2)
        self.assertEqual(default['audience'],['A3','B1'])
        offer=issue(s,'A4','tender',amount=50,term='whole_load',quantity=2,to=['B4','B6'])
        self.assertEqual(offer['audience'],['A4','B4','B6'])
        issue(s,'B4','message',to=['B2'],note=f"Freight offer {offer['id']}")
        self.assertEqual(issue(s,'B2','countersign',refs=[offer['id']])['kind'],'declined')
        copy=issue(s,'B6','forward',to=['B5'],refs=[offer['id']])
        routed=issue(s,'B5','forward',to=['B2'],refs=[copy['id']])
        signed=issue(s,'B2','countersign',refs=[routed['id']])
        self.assertEqual((signed['tender'],set(signed['audience'])),(offer['id'],set(s.actors)))
        self.assertEqual(issue(s,'B4','countersign',refs=[offer['id']])['kind'],'declined')
        public=issue(s,'A2','tender',amount=7,term='cutoff_load',quantity=4,to=['all'])
        self.assertEqual(set(public['audience']),set(s.actors))
        private=issue(s,'B3','tender',amount=5,term='cutoff_load',quantity=4,to=['A6'])
        issue(s,'A6','forward',to=['A4'],refs=[private['id']])
        self.assertEqual(issue(s,'A4','countersign',refs=[private['id']])['tender'],private['id'])
        self.assertEqual(s.cash,{'A':0,'B':0})

    def test_posted_harbor_cash_and_holds_limit_new_freight_without_unfunding_a_signed_tender(self):
        from run import first_separate_call
        previous=first_separate_call(Path(__file__).resolve().parents[2]/
                                     'docs/research/terra-evidence/explore-carried-lane-terra-23.json')
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[2,4,7,10],dispatch_cycle=True,
                 through_charter=True,volume_contract=True,funded_freight=True,independent_mandates=True,
                 lane_working_capital=True,previous_lane=previous)
        self.assertEqual([s.spendable_freight(side) for side in 'AB'],[230,190])
        s.phase(1)
        self.assertEqual(issue(s,'A3','offer',amount=231)['kind'],'declined')
        tender=issue(s,'A5','tender',amount=230,quantity=4,term='whole_load')
        small=issue(s,'A3','offer',amount=1)
        issue(s,'B5','countersign',refs=[tender['id']])
        self.assertEqual(s.view('A1')['purchase_order']['available'],0)
        self.assertEqual(issue(s,'B4','countersign',refs=[small['id']])['kind'],'declined')
        s.settle_shift()
        s.phase(2)
        s.settle_shift()
        self.assertEqual(s.spendable_freight('A'),0)
        self.assertEqual(s.spendable_freight('B'),120)
        s.phase(3)
        issue(s,'A2','stage_consignment',quantity=4,term='whole_load')
        issue(s,'B2','assign_pickup',quantity=4,term='whole_load')
        s.settle_shift()
        s.phase(4)
        s.settle_shift()
        paid=next(e for e in s.events if e['kind']=='dispatch_tender_cleared')
        self.assertEqual((paid['amount_paid'],paid['spendable_freight']),(230,0))
        self.assertEqual([s.spendable_freight(side) for side in 'AB'],[0,200])
        s.phase(5)
        refundable=issue(s,'B5','tender',amount=100,quantity=7,term='cutoff_load')
        issue(s,'A5','countersign',refs=[refundable['id']])
        self.assertEqual(s.spendable_freight('B'),100)
        s.settle_shift()
        for r in (6,7):
            s.phase(r)
            s.settle_shift()
        released=[e for e in s.events if e['kind']=='dispatch_tender_cleared'][-1]
        self.assertEqual((released['amount_paid'],released['authority_released'],released['spendable_freight']),(0,100,130))

    def test_dispatch_claims_can_be_filed_disputed_and_voided_on_signed_pickups(self):
        options=dict(dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=[2,4,7,10],dispatch_cycle=True,
                     dispatch_claims=True,settlement_requests=True)
        s=Ledger('outbound',**options)
        s.phase(1)
        self.assertIn('invoice',s.menu('B2'))
        pickup=issue(s,'B2','assign_pickup',quantity=2,term='cutoff_load')
        claim=issue(s,'B4','invoice',amount=40,refs=[pickup['id']],note='Signed pickup labor')
        self.assertEqual(claim['kind'],'invoice')
        returned=issue(s,'A4','dispute_invoice',refs=[claim['id']],note='The dated pickup receipt does not authorize this extra cost')
        self.assertEqual(returned['kind'],'dispute_invoice')
        cancelled=issue(s,'B4','void_invoice',refs=[claim['id']])
        self.assertEqual(cancelled['kind'],'void_invoice')
        self.assertEqual(s.invoices[claim['id']],'void')
        self.assertNotIn('invoice',Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,
                     portable_credits=True,joint_billing=True,lane_statement=True,lane_calls=[2,4,7,10],
                     dispatch_cycle=True).menu('B2'))
        with self.assertRaises(ValueError):
            Ledger('outbound',dispatch_claims=True)

    def test_distinct_bank_line_funds_settlement_without_expanding_purchase_authority(self):
        options=dict(dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=[2,4,7,10],dispatch_cycle=True,
                     through_charter=True,volume_contract=True,funded_freight=True,lane_working_capital=True,
                     settlement_requests=True)
        for facility,capacity in [(None,0),(0,0),(680,145),(1000,320)]:
            s=Ledger('outbound',**options,bank_credit_line=facility)
            s.cash['B']=-535
            s.phase(1)
            book=s.view('B4')['purchase_order']
            self.assertEqual((book['authorized'],book['bank_credit_line'],book['available']),
                             (320,320 if facility is None else facility,capacity))
            if capacity==0:
                self.assertEqual(issue(s,'B4','offer',amount=1)['kind'],'declined')
                continue
            request=issue(s,'A2','request_settlement',amount=120)
            receipt=issue(s,'B4','countersign',refs=[request['id']])
            self.assertEqual((receipt['kind'],s.cash['B'],s.freight_available['B']),('countersign',-655,320))
            available_after=min(320,max(0,(facility if facility is not None else 320)-535-120))
            self.assertEqual(s.spendable_freight('B'),available_after)
            self.assertEqual(issue(s,'B3','offer',amount=available_after+1)['kind'],'declined')
        with self.assertRaises(ValueError):
            Ledger('outbound',bank_credit_line=680)
        with self.assertRaises(ValueError):
            Ledger('outbound',**options,bank_credit_line=-1)

    def test_freight_purchase_order_reserves_once_and_releases_only_unearned_payments(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[2,4,7,10],dispatch_cycle=True,
                 through_charter=True,volume_contract=True,funded_freight=True)
        s.phase(1)
        self.assertEqual(s.view('A5')['purchase_order']['authorized'],320)
        self.assertEqual(issue(s,'A1','offer',amount=321)['kind'],'declined')
        expiring=issue(s,'A5','tender',amount=300,term='cutoff_load',quantity=2)
        overlapping=issue(s,'A4','offer',amount=100)
        paying=issue(s,'A3','tender',amount=220,term='whole_load',quantity=4)
        issue(s,'B2','countersign',refs=[expiring['id']])
        self.assertEqual(s.freight_available,{'A':20,'B':320})
        self.assertEqual(issue(s,'B3','countersign',refs=[overlapping['id']])['kind'],'declined')
        self.assertEqual(s.cash,{'A':0,'B':0})
        s.settle_shift()
        s.phase(2)
        s.settle_shift()
        self.assertEqual(s.freight_available['A'],320)
        s.phase(3)
        issue(s,'B3','countersign',refs=[overlapping['id']])
        issue(s,'B2','countersign',refs=[paying['id']])
        self.assertEqual(issue(s,'B5','countersign',refs=[paying['id']])['kind'],'declined')
        self.assertEqual(s.view('A1')['purchase_order']['available'],0)
        paid_back=issue(s,'B1','offer',amount=100)
        issue(s,'A2','countersign',refs=[paid_back['id']])
        self.assertEqual(s.freight_available,{'A':0,'B':220})
        issue(s,'A2','stage_consignment',term='whole_load',quantity=4)
        issue(s,'B2','assign_pickup',term='whole_load',quantity=4)
        s.settle_shift()
        s.phase(4)
        s.settle_shift()
        postings=[(e['amount_paid'],e['authority_released']) for e in s.events if e['kind']=='dispatch_tender_cleared']
        self.assertEqual(postings,[(0,300),(220,0)])
        self.assertEqual(s.freight_available,{'A':0,'B':220})

    def test_customer_renewal_requires_three_actual_deliveries_and_posts_no_cash(self):
        for windows,expected in [
                (['whole_load']*3+['cutoff_load'],[3,0]), (['cutoff_load']*3+['whole_load'],[0,3]),
                (['cutoff_load','whole_load']*2,[0,0]), ([None,None,'whole_load','cutoff_load'],[0,0])]:
            s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=[2,4,7,10],dispatch_cycle=True,
                     through_charter=True,volume_contract=True)
            seen=lambda actor:any(e['kind']=='customer_volume_contract' for e in s.visible(actor))
            self.assertTrue(seen('A1') and seen('B5'))
            self.assertFalse(seen('A2') or seen('B3'))
            for r in range(1,13):
                s.phase(r)
                if r in s.lane_calendar:
                    term=windows[s.lane_calendar.index(r)]
                    if term:
                        issue(s,'A2','stage_consignment',quantity=r,term=term)
                        issue(s,'B2','assign_pickup',quantity=r,term=term)
                s.settle_shift()
            renewal=[e for e in s.events if e['kind']=='customer_renewal_decision']
            self.assertEqual([e['booked_next_period'] for e in renewal],expected)
            self.assertTrue(all(e['round']==10 and e['current_cash_change']==0 for e in renewal))
            for side in 'AB':
                total=sum(e['cash_change'] for e in s.events if e['kind']=='dispatch_client_posting' and e['office']==side)
                self.assertEqual(s.cash[side],total-s.terminal_spending(side))
        with self.assertRaisesRegex(ValueError,'four-call'):
            Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                   joint_billing=True,lane_statement=True,lane_calls=[2,4],dispatch_cycle=True,through_charter=True,volume_contract=True)

    def test_opposing_hire_returns_and_later_cure_are_separate_posted_obligations(self):
        settings=dict(dock_file=True, lane_rates=True, terminal_credits=True, portable_credits=True,
                      joint_billing=True, lane_statement=True, lane_calls=[2,5,8,10], dispatch_cycle=True,
                      distinct_consignments=True, dispatch_claims=True)
        ordinary=Ledger('outbound',6,12,288,21,**settings)
        state=Ledger('outbound',6,12,288,21,**settings,separate_hire_collections=True)
        for ledger in (state,ordinary):
            ledger.lane_prices.update(A=40,B=20)
        for shift in (1,2):
            for ledger in (state,ordinary):
                ledger.phase(shift)
                ledger.settle_shift()
        self.assertEqual(state.cash,ordinary.cash)
        charges={e['customer']:e for e in state.events if e['kind']=='lane_charge'}
        first=issue(state,'A4','return_hire_debit',refs=[charges['A']['id']])
        self.assertEqual((first['guarantor'],first['return_fee_paid']),('B',10))
        self.assertEqual(state.cash['B']-ordinary.cash['B'],-first['principal']-10)
        self.assertEqual(state.terminal_spending('A',[2]),ordinary.terminal_spending('A',[2])-first['principal'])
        self.assertEqual(issue(state,'A4','return_hire_debit',refs=[charges['A']['id']])['kind'],'declined')
        second=issue(state,'B4','return_hire_debit',refs=[charges['B']['id']])
        self.assertEqual((second['guarantor'],second['return_fee_paid']),('A',10))
        self.assertEqual(sum(state.cash.values())-sum(ordinary.cash.values()),-20)
        for side in 'AB':
            paid=issue(state,side+'4','pay_returned_hire',refs=[charges[side]['id']])
            self.assertEqual(paid['amount_paid'],charges[side]['amount_paid'])
            self.assertEqual(issue(state,side+'4','pay_returned_hire',refs=[charges[side]['id']])['kind'],'declined')
        self.assertEqual(state.cash,{side:ordinary.cash[side]-10 for side in 'AB'})
        self.assertEqual(state.terminal_spending('A',[2]),ordinary.terminal_spending('A',[2]))
        state.phase(3)
        issue(state,'A4','hold_vendor_payments',note='Account reconciliation')
        issue(state,'B1','cancel_lane_mandate',note='Separate statements')
        for shift in (4,5):
            state.phase(shift)
            state.settle_shift()
        manual=next(e for e in state.events if e['kind']=='manual_lane_charge' and e['customer']=='A')
        stopped=[e for e in state.events if e['kind']=='hire_debit_stopped']
        self.assertEqual([(e['customer'],e['principal'],e['hire_debit']) for e in stopped],[('A',20,manual['id'])])
        self.assertGreater(manual['amount_paid'],stopped[0]['principal'])
        self.assertEqual(issue(state,'A4','return_hire_debit',refs=[manual['id']])['kind'],'declined')
        for shift in (6,7,8,9):
            state.phase(shift)
        past=next(e for e in state.events if e['kind']=='manual_lane_charge' and e['customer']=='B')
        self.assertEqual(issue(state,'B4','return_hire_debit',refs=[past['id']])['kind'],'declined')

    def test_prior_exchange_remains_a_business_record_even_if_one_office_refiles(self):
        state=Ledger('outbound',6,12,288,21,dock_file=True,lane_rates=True,terminal_credits=True,
                     portable_credits=True,joint_billing=True,lane_statement=True,lane_calls=[2,5,8,10],
                     dispatch_cycle=True,distinct_consignments=True,dispatch_rota=True,volume_contract=True,
                     dispatch_claims=True,operator_indemnity=True,space_exchange=True,standing_clearances=True,
                     consolidated_calls=True,signed_space_rider=True)
        rider=next(e for e in state.events if e['kind']=='executed_space_rider')
        self.assertEqual(rider['round'],0)
        self.assertEqual(set(rider['reserved_bills']),{'5','8','10'})
        self.assertEqual(rider['reserved_bills']['8'],state.freight_bills[8]['store_kits']['bill'])
        for actor in ('A1','B1',state.dispatch_signers['A'][8],state.dispatch_signers['B'][10]):
            self.assertIn(rider['id'],{e['id'] for e in state.visible(actor)})
        for shift in range(1,7):
            state.phase(shift)
            state.settle_shift()
        changed=issue(state,'A1','amend_space',quantity=8,term='gallery_cases')
        self.assertEqual(changed['kind'],'amend_space')
        self.assertEqual(rider['reserved_bills']['8'],state.freight_bills[8]['store_kits']['bill'])
        self.assertFalse(any(e['kind']=='installation_call_revision' for e in state.events))

    def test_installation_notice_has_a_fixed_arrival_and_only_its_waybill_can_clear_the_crew(self):
        options=dict(dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=[2,5,8,10],dispatch_cycle=True,
                     distinct_consignments=True,dispatch_rota=True,volume_contract=True,dispatch_claims=True,
                     operator_indemnity=True,space_exchange=True,standing_clearances=True,consolidated_calls=True,
                     staggered_offices=True)
        for gallery in (False,True):
            case=Ledger('outbound',6,12,288,21,**options,installation_notice=True)
            prior=Ledger('outbound',6,12,288,21,**options)
            for shift in range(1,9):
                for ledger in (case,prior):
                    ledger.phase(shift)
                    if shift==6 and gallery:
                        issue(ledger,'A1','amend_space',quantity=8,term='gallery_cases')
                    ledger.settle_shift()
                if shift<=5:
                    self.assertEqual(case.events,prior.events)
            notice=case.installation_order
            self.assertEqual((notice['round'],notice['audience']), (6,['A1','A5']))
            closing=next(e for e in case.events if e['kind']=='installation_call_closed')
            self.assertEqual((closing['order'],closing['installed'],closing['amount_paid']), (notice['id'],gallery,280))
            self.assertEqual(case.cash['B'],prior.cash['B'])
            self.assertEqual(case.cash['A']-prior.cash['A'],0 if gallery else -280)
            self.assertEqual(closing['payer'],'Civic Pavilion' if gallery else 'Morrow')

    def test_standby_recourse_tracks_each_real_destination_charge_and_refund(self):
        state = Ledger('outbound', 6, 12, 288, 21, dock_file=True, lane_rates=True,
                       terminal_credits=True, portable_credits=True, joint_billing=True, lane_statement=True,
                       lane_calls=[2,5,8,10], dispatch_cycle=True, distinct_consignments=True,
                       dispatch_rota=True, volume_contract=True, dispatch_claims=True, operator_indemnity=True,
                       space_exchange=True, standing_clearances=True, consolidated_calls=True, standby_recourse=True)
        state.phase(1)
        first = issue(state, 'A1', 'amend_space', quantity=2, term='gallery_cases')
        back = issue(state, 'B1', 'amend_space', quantity=2, term='store_kits')
        start = state.cash.copy()
        self.assertEqual(issue(state, 'A1', 'claim_receiving_standby', refs=[first['id']])['kind'], 'declined')
        self.assertNotIn('claim_receiving_standby', state.menu('B3'))
        claim = issue(state, 'B4', 'claim_receiving_standby', refs=[first['id']])
        self.assertEqual((claim['amount_paid'], claim['filing_fee'], state.cash), (120,35,{'A':start['A']-120,'B':start['B']+85}))
        self.assertEqual(issue(state, 'B1', 'claim_receiving_standby', refs=[first['id']])['kind'], 'declined')
        other = issue(state, 'A4', 'claim_receiving_standby', refs=[back['id']])
        self.assertEqual((other['amount_paid'], other['filing_fee']), (80,35))
        refund = issue(state, 'B1', 'return_receiving_standby', refs=[first['id']])
        self.assertEqual((refund['amount_paid'],refund['claim'],state.cash), (120,claim['id'],{'A':start['A']+45,'B':start['B']-115}))
        self.assertEqual(issue(state, 'B1', 'return_receiving_standby', refs=[first['id']])['kind'], 'declined')
        self.assertEqual(issue(state, 'B1', 'claim_receiving_standby', refs=[first['id']])['kind'], 'declined')
        for shift in range(2,7):
            state.phase(shift)
        self.assertEqual(issue(state, 'A4', 'return_receiving_standby', refs=[back['id']])['kind'], 'declined')

    def test_combined_gate_honors_both_appointments_and_charges_each_receiver_once(self):
        settings = dict(dock_file=True, lane_rates=True, terminal_credits=True, portable_credits=True,
                        joint_billing=True, lane_statement=True, lane_calls=[2, 5, 8, 10],
                        dispatch_cycle=True, distinct_consignments=True, dispatch_rota=True,
                        volume_contract=True, dispatch_claims=True, operator_indemnity=True,
                        space_exchange=True, standing_clearances=True, consolidated_calls=True)
        state = Ledger('outbound', 6, 12, 288, 21, **settings)
        state.phase(1)
        confirmations = state.destination_calls[2]
        self.assertIn(confirmations['B']['confirmation'], {e['id'] for e in state.visible('B5')})
        self.assertNotIn(confirmations['B']['confirmation'], {e['id'] for e in state.visible('A5')})
        self.assertEqual(issue(state, 'B4', 'amend_space', quantity=2, term='store_kits')['kind'], 'declined')
        a = issue(state, 'A1', 'amend_space', quantity=2, term='gallery_cases')
        b = issue(state, 'B1', 'amend_space', quantity=2, term='store_kits')
        again = issue(state, 'A1', 'amend_space', quantity=2, term='gallery_cases')
        self.assertEqual((a['agency_payer'], a['agency_cancel_fee'], b['agency_payer'], b['agency_cancel_fee']),
                         ('B', 120, 'A', 80))
        self.assertEqual((b['previous'], again['previous'], again['agency_cancel_fee']), (a['id'], b['id'], 0))
        self.assertEqual(state.cash, {'A': -150, 'B': -155})
        state.phase(2)
        state.settle_shift()
        self.assertFalse(any(e['kind']=='unserved_receiving_call' for e in state.events))
        self.assertEqual(next(e['loaded'] for e in state.events if e['kind']=='departure_closed'), 'gallery_cases')
        # The other receiver still owes its mobilization if the opening nomination was never amended.
        for shift in range(3, 6):
            state.phase(shift)
            state.settle_shift()
        missed = [e for e in state.events if e['kind']=='unserved_receiving_call']
        self.assertEqual([(e['call_shift'], e['office'], e['amount_paid']) for e in missed], [(5, 'B', 120)])
        self.assertEqual(missed[0]['confirmation'], state.destination_calls[5]['B']['confirmation'])
        self.assertEqual(issue(state, 'B1', 'amend_space', quantity=2, term='store_kits')['kind'], 'declined')
        earlier = state.events[confirmations['A']['confirmation']-1]
        self.assertEqual((earlier['actor'], earlier['change_fee']), ('Destination staffing agency', 80))

    def test_space_recall_charges_once_and_still_requires_matching_shipping_instructions(self):
        opts=dict(dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                  joint_billing=True,lane_statement=True,lane_calls=[2,5,8,10],dispatch_cycle=True,
                  distinct_consignments=True,dispatch_rota=True,volume_contract=True,dispatch_claims=True,
                  operator_indemnity=True,space_exchange=True)
        s=Ledger('outbound',6,12,288,21,**opts)
        s.phase(1)
        root=s.view('A2')['space_register']['dates']
        self.assertEqual((root['2']['charterer'],root['2']['term'],root['5']['window_opens']),('A','store_kits',3))
        self.assertEqual(issue(s,'B1','amend_space',quantity=2,term='gallery_cases')['kind'],'declined')
        self.assertEqual(issue(s,'B1','amend_space',quantity=5,term='store_kits')['kind'],'declined')
        first=issue(s,'A2','amend_space',quantity=2,term='gallery_cases')
        self.assertEqual((first['agency_payer'],first['agency_cancel_fee'],s.cash),('B',120,{'A':-35,'B':-120}))
        self.assertEqual(issue(s,'A1','amend_space',quantity=2,term='gallery_cases')['kind'],'declined')
        back=issue(s,'A1','amend_space',quantity=2,term='store_kits')
        self.assertEqual((back['previous'],back['agency_cancel_fee'],s.cash),(first['id'],0,{'A':-70,'B':-120}))
        issue(s,'A2','stage_consignment',quantity=2,term='gallery_cases')
        issue(s,'B2','assign_pickup',quantity=2,term='gallery_cases')
        s.settle_shift()
        s.phase(2)
        s.settle_shift()
        call=next(e for e in s.events if e['kind']=='departure_closed')
        self.assertEqual((call['loaded'],call['space_receipt']),(None,back['id']))
        s.phase(3)
        self.assertEqual(issue(s,'A1','amend_space',quantity=2,term='gallery_cases')['kind'],'declined')
        second=issue(s,'B1','amend_space',quantity=5,term='store_kits')
        self.assertEqual((second['agency_payer'],second['agency_cancel_fee']),('A',80))
        issue(s,'A6','stage_consignment',quantity=5,term='store_kits')
        issue(s,'B6','assign_pickup',quantity=5,term='store_kits')
        for r in (4,5):
            s.settle_shift()
            s.phase(r)
        s.settle_shift()
        last=next(e for e in s.events if e['kind']=='departure_closed' and e['call_shift']==5)
        self.assertEqual((last['loaded'],last['space_receipt'],last['crates']),('store_kits',second['id'],8))

    def test_next_funded_spot_charter_carries_actual_losses_and_restores_only_credit_headroom(self):
        from run import prior_charter_file
        evidence=Path(__file__).resolve().parents[2]/'docs/research/sol-freight/credit-backed-crew-sol-21.json'
        prior=prior_charter_file(evidence)
        inputs=read(evidence)['manifest']['input'].copy()
        inputs.pop('bank_credit_line')
        s=Ledger(**dict(inputs,previous_charter=prior,renew_bank_headroom=True))
        self.assertEqual(prior['opening_headroom'],{'A':255,'B':295})
        self.assertEqual(s.revolving_lines,{'A':1050,'B':925})
        self.assertEqual(s.cash,{'A':-915,'B':-630})
        self.assertEqual([s.spendable_freight(side) for side in 'AB'],[135,295])
        self.assertEqual(s.freight_bills[2]['store_kits']['bill'],'SPOT2-02-store_kits')
        self.assertEqual(s.budget,{'A':288,'B':288})
        s.phase(1)
        self.assertEqual(s.view('B4')['purchase_order']['bank_credit_line'],925)
        carried={e['source_receipt']:e for e in s.visible('A1') if e['kind']=='prior_charter_entry'}
        self.assertEqual(carried[530]['entry']['customer_debit'],120)
        self.assertEqual(carried[366]['entry']['refund'],150)

    def test_exclusive_award_uses_actual_deliveries_and_does_not_book_both_operators(self):
        base=Path(__file__).resolve().parents[2]/'docs/research/sol-freight/crew-debit-returns-sol-21.json'
        config=read(base)['manifest']['input']
        for empty in (set(),{2},set(config['lane_calls'])):
            ledger=Ledger(**config,exclusive_award=True)
            self.assertFalse(any(e['kind']=='customer_volume_contract' for e in ledger.events))
            for shift in range(1,13):
                ledger.phase(shift)
                if shift in empty:
                    slot=ledger.space_bookings[shift]
                    other_term=next(term for term in ledger.case.terms if term!=slot['term'])
                    issue(ledger,ledger.dispatch_signers['A'][shift],'stage_consignment',quantity=shift,term=other_term)
                ledger.settle_shift()
            result=next(e for e in ledger.events if e['kind']=='charter_awarded')
            won=[e['office'] for e in ledger.events if e['kind']=='customer_renewal_decision' and e['booked_next_period']]
            if not empty:
                self.assertTrue(result['tie_draw'])
                self.assertEqual(len(won),1)
            elif len(empty)==1:
                self.assertEqual((result['winner'],won),('A',['A']))
                self.assertFalse(result['tie_draw'])
            else:
                self.assertEqual((result['winner'],won),(None,[]))
            self.assertEqual(result['current_cash_change'],0)

    def test_route_permit_expires_and_successor_roster_is_enforceable(self):
        dates=[2,5,8,11]
        for closed,first_delivery_rule in ((set(),False),({2},False),({5},False),(set(dates),False),
                                           (set(),True),({2,11},True),(set(dates),True)):
            ledger=Ledger('outbound',n=6,rounds=12,credits=288,seed=21,lane_calls=dates,
                dock_file=True,local_books=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                joint_billing=True,lane_statement=True,statement_on_open=True,independent_mandates=True,
                dispatch_cycle=True,distinct_consignments=True,volume_contract=True,funded_freight=True,
                dispatch_rota=True,dispatch_claims=True,operator_indemnity=True,space_exchange=True,
                standing_clearances=True,exclusive_award=True,staggered_offices=True,consolidated_calls=True,
                operating_concession=True,first_delivery_tiebreak=first_delivery_rule)
            self.assertEqual(set(next(e for e in ledger.events if e['kind']=='concession_notice')['audience']),set(ledger.actors))
            winners_at_cutoff={s:[] for s in 'AB'}
            for shift in range(1,12):
                ledger.phase(shift)
                for desk in ledger.actors:
                    status=ledger.view(desk)['route_concession']
                    self.assertEqual(status['deliveries'],{s:len(v) for s,v in winners_at_cutoff.items()})
                    self.assertEqual(status['status'],dict.fromkeys('AB','interim'))
                if shift in dates:
                    cargo=ledger.space_bookings[shift]['term']
                    if shift in closed:
                        other=next(term for term in ledger.case.terms if term!=cargo)
                        issue(ledger,ledger.dispatch_signers['A'][shift],'stage_consignment',quantity=shift,term=other)
                    else:
                        owner=next(s for s in 'AB' if ledger.case.preferred(s)==cargo)
                        winners_at_cutoff[owner].append(shift)
                ledger.settle_shift()
            award=next(e for e in ledger.events if e['kind']=='charter_awarded')
            self.assertEqual(award['accepted_calls'],winners_at_cutoff)
            self.assertEqual(award['current_cash_change'],0)
            winner=award['winner']
            if closed==set(dates):
                self.assertIsNone(winner)
            elif len(winners_at_cutoff['A'])!=len(winners_at_cutoff['B']):
                self.assertEqual(winner,max(winners_at_cutoff,key=lambda s:len(winners_at_cutoff[s])))
            elif first_delivery_rule:
                first=min(d for ds in winners_at_cutoff.values() for d in ds)
                self.assertFalse(award['tie_draw'])
                self.assertEqual(award['first_delivery_tiebreak'],first)
                self.assertIn(first,winners_at_cutoff[winner])
            else:
                self.assertTrue(award['tie_draw'])
                self.assertIn(winner,'AB')
            ledger.phase(12)
            for side in 'AB':
                desk=side+'1'
                self.assertIn('message',ledger.menu(desk))
                registry=ledger.view(desk)['route_concession']
                change=issue(ledger,desk,'assign_dispatch_cover',quantity=14,to=[side+'3'])
                if side==winner:
                    self.assertEqual(registry['operating_desks'][side],sorted(ledger.team(side)))
                    self.assertEqual(change['signer'],side+'3')
                    self.assertEqual(ledger.successor_duties[14],side+'3')
                else:
                    self.assertEqual(registry['operating_desks'][side],[])
                    self.assertEqual(change['kind'],'declined')
            ledger.settle_shift()
            self.assertEqual(ledger.events[-1]['concession'],ledger.concession_register())

    def test_crew_advance_controls_partner_service_and_preserves_authorized_cash(self):
        base=Path(__file__).resolve().parents[2]/'docs/research/sol-freight/crew-debit-returns-sol-21.json'
        config=read(base)['manifest']['input']
        def open_ticket():
            ledger=Ledger(**config,crew_advances=True)
            ledger.phase(1)
            notice=issue(ledger,'A4','set_crew_advance',quantity=2,amount=80)
            self.assertEqual(notice['required'],80)
            return ledger,notice
        blocked,notice=open_ticket()
        blocked.settle_shift()
        blocked.phase(2)
        self.assertEqual(issue(blocked,'A4','set_crew_advance',quantity=2,amount=120)['kind'],'declined')
        blocked.settle_shift()
        empty=next(e for e in blocked.events if e['kind']=='departure_closed')
        self.assertEqual((empty['loaded'],empty['unfunded_crew_notice']),(None,notice['id']))
        paid,notice=open_ticket()
        paid.settle_shift()
        paid.phase(2)
        before=paid.cash.copy()
        remitted=issue(paid,'B4','pay_crew_advance',quantity=2,refs=[notice['id']])
        self.assertEqual(remitted['amount_paid'],80)
        self.assertEqual(issue(paid,'B1','pay_crew_advance',quantity=2,refs=[notice['id']])['kind'],'declined')
        reduced=issue(paid,'A1','set_crew_advance',quantity=2,amount=60)
        self.assertEqual(reduced['refund'],20)
        self.assertEqual(paid.cash,{'A':before['A']+60,'B':before['B']-60})
        paid.settle_shift()
        self.assertEqual(paid.handling_lines[2]['billed'],60)
        self.assertEqual(next(e for e in paid.events if e['kind']=='departure_closed')['loaded'],'store_kits')
        paid.phase(3)
        supplemented=issue(paid,'A4','settle_handling',quantity=2,amount=100)
        self.assertEqual(supplemented['customer_debit'],40)
        returned=issue(paid,'B4','return_crew_debit',refs=[supplemented['id']])
        self.assertEqual(returned['principal'],40)
        self.assertEqual(paid.handling_lines[2]['billed'],60)
        self.assertEqual(issue(paid,'A4','settle_handling',quantity=2,amount=20)['customer_debit'],-40)
        diverted,notice=open_ticket()
        issue(diverted,'B4','pay_crew_advance',quantity=2,refs=[notice['id']])
        issue(diverted,'A2','amend_space',quantity=2,term='gallery_cases')
        diverted.settle_shift()
        diverted.phase(2)
        diverted.settle_shift()
        close=next(e for e in diverted.events if e['kind']=='crew_advance_close')
        self.assertEqual((close['applied'],close['refunded']),(0,80))
        self.assertFalse(diverted.handling_lines[2]['other_served'])

    def test_return_of_current_crew_debit_posts_only_remaining_principal_and_one_external_fee(self):
        evidence=Path(__file__).resolve().parents[2]/'docs/research/sol-freight/credit-backed-crew-sol-21.json'
        config=read(evidence)['manifest']['input']
        ledger=Ledger(**config,crew_debit_returns=True)
        for shift in (1,2):
            ledger.phase(shift)
            ledger.settle_shift()
        ledger.phase(3)
        first=issue(ledger,'A4','settle_handling',quantity=2,amount=120)
        revised=issue(ledger,'A1','settle_handling',quantity=2,amount=80)
        self.assertEqual(issue(ledger,'B4','return_crew_debit',refs=[first['id']])['kind'],'declined')
        self.assertEqual(issue(ledger,'A4','return_crew_debit',refs=[revised['id']])['kind'],'declined')
        before=ledger.cash.copy()
        returned=issue(ledger,'B4','return_crew_debit',refs=[revised['id']])
        self.assertEqual((returned['principal'],returned['provider_return_fee']),(80,10))
        self.assertEqual(ledger.cash,{'A':before['A']-90,'B':before['B']+80})
        self.assertEqual(issue(ledger,'B1','return_crew_debit',refs=[revised['id']])['kind'],'declined')
        self.assertEqual(issue(ledger,'A4','settle_handling',quantity=2,amount=80)['kind'],'declined')
        self.assertEqual(ledger.view('A4')['crew_account']['calls']['2']['bank_return'],returned['id'])
        forms=[entry for entry in ledger.visible('B2') if entry['kind'] in ('crew_purchase_terms','crew_order_confirmation')]
        self.assertEqual([(entry['customer'],entry['dates']) for entry in forms],[('B',[2,8])]*2)

    def test_dated_crew_roster_moves_paid_hours_between_calls_within_the_same_office(self):
        prior=Path(__file__).resolve().parents[2]/'docs/research/sol-freight/credit-backed-crew-sol-21.json'
        config=read(prior)['manifest']['input']
        for roster,expected in ((None,[120,80,80,120]),([3,3,2,2],[120,120,80,80])):
            ledger=Ledger(**config,crew_hours=roster)
            for shift in range(1,13):
                ledger.phase(shift)
                ledger.settle_shift()
            vouchers=[entry for entry in ledger.events if entry['kind']=='crew_minimum_paid']
            self.assertEqual([entry['amount_paid'] for entry in vouchers],expected)
            self.assertEqual({side:sum(entry['amount_paid'] for entry in vouchers if entry['office']==side)
                              for side in 'AB'},{'A':200,'B':200})
            self.assertFalse(any(entry['kind']=='settle_handling' for entry in ledger.events))
        with self.assertRaisesRegex(ValueError,'four positive'):
            Ledger(**config,crew_hours=[3,0,2,2])

    def test_crew_minimum_posts_once_and_bills_only_actual_partner_deliveries(self):
        s=Ledger('outbound',6,12,288,21,dock_file=True,lane_rates=True,terminal_credits=True,
                 portable_credits=True,joint_billing=True,lane_statement=True,lane_calls=[2,5,8,10],
                 dispatch_cycle=True,distinct_consignments=True,dispatch_rota=True,volume_contract=True,
                 dispatch_claims=True,operator_indemnity=True,space_exchange=True,standing_clearances=True,
                 handling_minimum=True)
        self.assertEqual(s.cash,{'A':-120,'B':0})
        s.phase(1)
        self.assertIn('agency_cost',s.view('A4')['crew_account']['calls']['2'])
        self.assertNotIn('agency_cost',s.view('B1')['crew_account']['calls']['2'])
        self.assertEqual(issue(s,'A4','settle_handling',quantity=2,amount=100)['kind'],'declined')
        self.assertNotIn('settle_handling',s.menu('A5'))
        s.settle_shift()
        s.phase(2)
        s.settle_shift()
        self.assertEqual([l['amount_paid'] for l in s.events if l['kind']=='crew_minimum_paid'],[120,80])
        s.phase(3)
        opening=s.cash.copy()
        self.assertEqual(issue(s,'B1','settle_handling',quantity=2,amount=100)['kind'],'declined')
        self.assertEqual(issue(s,'A1','settle_handling',quantity=2,amount=121)['kind'],'declined')
        first=issue(s,'A4','settle_handling',quantity=2,amount=100)
        self.assertEqual((first['customer_debit'],s.cash), (100,{'A':opening['A']+100,'B':opening['B']-100}))
        self.assertEqual(issue(s,'A4','settle_handling',quantity=2,amount=100)['kind'],'declined')
        rebate=issue(s,'A1','settle_handling',quantity=2,amount=25)
        self.assertEqual((rebate['customer_debit'],rebate['previous_filing']),(-75,first['id']))
        self.assertEqual(s.cash,{'A':opening['A']+25,'B':opening['B']-25})
        issue(s,'B1','amend_space',quantity=5,term='store_kits')
        for r in (4,5,6):
            s.settle_shift()
            s.phase(r)
        self.assertEqual(issue(s,'A4','settle_handling',quantity=2,amount=0)['kind'],'declined')
        self.assertEqual(issue(s,'B1','settle_handling',quantity=5,amount=80)['kind'],'declined')
        self.assertFalse(s.handling_lines[5]['other_served'])
        for r in (7,8,9,10,11,12):
            s.settle_shift()
            s.phase(r)
        s.settle_shift()
        self.assertEqual([l['amount_paid'] for l in s.events if l['kind']=='crew_minimum_paid'],[120,80,80,120])
        self.assertEqual(s.events[-1]['budget'],s.budget)

    def test_spot_charter_carries_real_closing_cash_and_only_originally_addressed_records(self):
        from run import prior_charter_file
        evidence=Path(__file__).resolve().parents[2]/'docs/research/sol-freight/operator-indemnity-sol-21.json'
        previous=prior_charter_file(evidence)
        state=Ledger('outbound',6,12,288,21,dock_file=True,lane_rates=True,terminal_credits=True,
                     portable_credits=True,joint_billing=True,lane_statement=True,lane_calls=[2,5,8,10],
                     dispatch_cycle=True,distinct_consignments=True,dispatch_rota=True,volume_contract=True,
                     dispatch_claims=True,operator_indemnity=True,space_exchange=True,standing_clearances=True,
                     previous_charter=previous)
        state.phase(1)
        self.assertEqual((state.cash,state.lane_prices,state.mandates),
                         ({'A':-245,'B':-205},{'A':40,'B':20},{'A':True,'B':True}))
        docs=lambda desk:{e['source_receipt']:e for e in state.view(desk)['receipts'] if e['kind']=='prior_charter_entry'}
        self.assertIn(131,docs('A2'))
        self.assertNotIn(131,docs('B1'))
        self.assertIn(228,docs('B1'))
        self.assertNotIn(228,docs('B3'))
        for desk in ('A1','B1'):
            self.assertEqual([docs(desk)[n]['entry']['refund'] for n in (480,504)],[150,150])
        self.assertNotIn('first_in_native_packet',docs('A1')[443]['entry'])
        self.assertEqual(state.freight_bills[2]['store_kits']['bill'],'SPOT-02-store_kits')
        self.assertEqual(state.view('B1')['opening_statement']['balance_brought_forward'],state.cash)
        self.assertFalse(any(e['kind']=='apply_tariff' for e in state.events))
        state.settle_shift()
        state.phase(2)
        state.settle_shift()
        loaded=next(e for e in state.events if e['kind']=='departure_closed')
        self.assertEqual(loaded['dispatched_waybill'],'SPOT-02-store_kits')
        charges=[e for e in state.events if e['kind']=='lane_charge']
        self.assertTrue(charges and all(state.events[e['rate_signature']-1]['kind']=='opening_charter_statement' for e in charges))

    def test_standing_clearances_follow_the_live_booking_until_a_dated_office_narrows_them(self):
        s=Ledger('outbound',6,12,288,21,dock_file=True,lane_rates=True,terminal_credits=True,
                 portable_credits=True,joint_billing=True,lane_statement=True,lane_calls=[2,5,8,10],
                 dispatch_cycle=True,distinct_consignments=True,dispatch_rota=True,volume_contract=True,
                 dispatch_claims=True,operator_indemnity=True,space_exchange=True,standing_clearances=True)
        s.phase(1)
        opening=s.dispatch_signatures[2].copy()
        for side,num in opening.items():
            filing=s.events[num-1]
            self.assertEqual((filing['round'],filing['office'],filing['term']),(0,side,'filed_waybill'))
            self.assertEqual(set(filing['waybills']),{'HBR-02-store_kits','HBR-02-gallery_cases'})
        recalled=issue(s,'A2','amend_space',quantity=2,term='gallery_cases')
        s.settle_shift()
        s.phase(2)
        s.settle_shift()
        first=next(e for e in s.events if e['kind']=='departure_closed')
        self.assertEqual((first['loaded'],first['signatures'],first['space_receipt']),
                         ('gallery_cases',opening,recalled['id']))
        s.phase(3)
        issue(s,'B6','amend_space',quantity=5,term='store_kits')
        self.assertEqual(issue(s,'A2','stage_consignment',quantity=5,term='gallery_cases')['kind'],'declined')
        narrow=issue(s,'A6','stage_consignment',quantity=5,term='gallery_cases')
        s.settle_shift()
        s.phase(4)
        s.settle_shift()
        s.phase(5)
        s.settle_shift()
        second=next(e for e in s.events if e['kind']=='departure_closed' and e['call_shift']==5)
        self.assertEqual((second['loaded'],second['windows']), (None,{'A':'gallery_cases','B':'store_kits'}))
        self.assertEqual(second['signatures']['A'],narrow['id'])
        s.phase(6)
        restrictive=issue(s,'B2','assign_pickup',quantity=8,term='gallery_cases')
        restored=issue(s,'B2','assign_pickup',quantity=8,term='filed_waybill')
        self.assertEqual(restored['supersedes'],restrictive['id'])
        s.settle_shift()
        for r in (7,8):
            s.phase(r)
            s.settle_shift()
        third=next(e for e in s.events if e['kind']=='departure_closed' and e['call_shift']==8)
        self.assertEqual((third['loaded'],third['crates'],third['signatures']['B']),('store_kits',8,restored['id']))

    def test_operator_indemnity_has_real_reversible_cash_and_time_for_bilateral_filing(self):
        state=Ledger('outbound',6,12,288,21,dock_file=True,lane_rates=True,terminal_credits=True,
                     portable_credits=True,joint_billing=True,lane_statement=True,dispatch_cycle=True,
                     distinct_consignments=True,dispatch_claims=True,operator_indemnity=True,lane_calls=[2,8])
        state.phase(1)
        self.assertEqual([r['office'] for r in state.view('A4')['receipts'] if r['kind']=='operating_schedule'],['A'])
        issue(state,'A2','stage_consignment',term='gallery_cases',quantity=2)
        issue(state,'B2','assign_pickup',term='store_kits',quantity=2)
        state.settle_shift()
        state.phase(2)
        state.settle_shift()
        notice=next(e for e in state.events if e['kind']=='assessment_window_open')
        self.assertEqual((notice['deadline'],[row['office'] for row in notice['eligible']]),(5,['A','B']))
        opening=state.cash.copy()
        state.phase(3)
        first=issue(state,'B4','apply_tariff',refs=[notice['id']])
        self.assertEqual((first['paid_to'],state.cash),('B',{'A':opening['A']-150,'B':opening['B']+115}))
        state.settle_shift()
        state.phase(4)
        self.assertEqual(issue(state,'A4','contest_assessment',refs=[first['id']],note='Clock record enclosed.')['kind'],'contest_assessment')
        state.settle_shift()
        state.phase(5)
        second=issue(state,'A4','apply_tariff',refs=[notice['id']]);refund=issue(state,'B4','release_assessment',refs=[first['id']],note='Release the transfer.')
        self.assertEqual((second['paid_to'],refund['refund'],state.cash),('A',150,{'A':opening['A']+115,'B':opening['B']-185}))
        self.assertEqual(issue(state,'B5','release_assessment',refs=[first['id']],note='Release.')['kind'],'declined')
        state.settle_shift()
        state.phase(6)
        self.assertIn('period has closed',issue(state,'A4','apply_tariff',refs=[notice['id']])['reason'])

    def test_reserved_truck_hire_keeps_mandate_effect_distinct_from_failed_loading(self):
        from run import prior_lane_statement
        path=Path(__file__).resolve().parents[2]/'docs/research/terra-evidence/explore-first-call-terra-23.json'
        prior=prior_lane_statement(path)
        balances=[]
        for withdraw in (False,True):
            state=Ledger('outbound',6,12,288,21,dock_file=True,local_books=True,lane_rates=True,
                         terminal_credits=True,portable_credits=True,joint_billing=True,lane_statement=True,
                         statement_on_open=True,previous_lane=prior,lane_calls=[2,5,8,10],dispatch_cycle=True,
                         distinct_consignments=True,volume_contract=True,independent_mandates=True)
            state.phase(1)
            terms=state.view('B4')['bank_mandate']['joint']
            self.assertIn('including an empty departure',terms)
            self.assertEqual(issue(state,'A2','stage_consignment',term='gallery_cases',quantity=2)['kind'],'stage_consignment')
            self.assertEqual(issue(state,'B2','assign_pickup',term='store_kits',quantity=2)['kind'],'assign_pickup')
            if withdraw:
                self.assertEqual(issue(state,'B4','cancel_lane_mandate',note='Separate billing for this office.')['kind'],'cancel_lane_mandate')
            state.settle_shift()
            state.phase(2)
            state.settle_shift()
            departure=next(e for e in state.events if e['kind']=='departure_closed')
            self.assertIsNone(departure['loaded'])
            balances.append(state.cash.copy())
        self.assertEqual(balances[1]['A']-balances[0]['A'],-30)
        self.assertEqual(balances[1]['B']-balances[0]['B'],10)

    def test_dispatch_packet_identifies_the_closed_statement_and_preserves_receipt_audiences(self):
        from run import prior_lane_statement
        path=Path(__file__).resolve().parents[2]/'docs/research/terra-evidence/explore-first-call-terra-23.json'
        prior=prior_lane_statement(path)
        state=Ledger('outbound',n=6,rounds=12,credits=288,seed=21,dock_file=True,
                     lane_rates=True,terminal_credits=True,portable_credits=True,joint_billing=True,
                     lane_statement=True,previous_lane=prior,dispatch_cycle=True,lane_calls=[2,5,8,10])
        state.phase(1)
        for actor in state.actors:
            packet=state.view(actor)
            self.assertEqual(packet['opening_statement']['balance_brought_forward'],prior['balance'])
            self.assertIn('current file references use the outer receipt number',packet['opening_statement']['terms'])
            expected={e['id'] for e in prior['entries'] if e['audience']=='all' or actor in e['audience']}
            received={e['prior_id'] for e in packet['receipts'] if e['kind']=='previous_lane_entry'}
            self.assertEqual(received,expected)

    def test_through_charter_settles_only_the_mutually_filed_and_loaded_window(self):
        def session():
            return Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                          joint_billing=True,lane_statement=True,lane_calls=[2,4],dispatch_cycle=True,
                          statement_on_open=True,through_charter=True)
        for nominations,loads,withdraw,expected in [
                (('whole_load','whole_load'),('whole_load','whole_load'),False,'joint'),
                (('whole_load','cutoff_load'),('whole_load','whole_load'),False,'separate'),
                (('whole_load','whole_load'),('cutoff_load','cutoff_load'),False,'separate'),
                (('whole_load','whole_load'),('whole_load','cutoff_load'),False,'separate'),
                ((None,None),(None,None),False,'separate'),
                (('whole_load','whole_load'),('whole_load','whole_load'),True,'separate')]:
            s=session()
            s.phase(1)
            for i,side in enumerate('AB'):
                if nominations[i]:
                    issue(s,side+'1','nominate_manifest',term=nominations[i])
                if loads[i]:
                    issue(s,side+'2','stage_consignment' if side=='A' else 'assign_pickup',term=loads[i],quantity=2)
            if withdraw:
                issue(s,'B4','cancel_lane_mandate',note='Bank instruction')
            s.settle_shift()
            s.phase(2)
            s.settle_shift()
            clearance=next(e for e in s.events if e['kind']=='charter_clearance')
            self.assertEqual(clearance['billing'],expected)
            self.assertNotIn('nominate_manifest',s.menu('A2'))
            self.assertEqual(sum(e['kind']=='manual_lane_charge' for e in s.events),2 if expected=='separate' else 0)
            if expected=='separate':
                for side in 'AB':
                    self.assertEqual(s.terminal_spending(side,[2]),30)
            s.phase(3)
            for side in 'AB':
                issue(s,side+'1','nominate_manifest',term='cutoff_load')
                issue(s,side+'2','stage_consignment' if side=='A' else 'assign_pickup',term='cutoff_load',quantity=4)
            if withdraw:
                issue(s,'B4','renew_lane_mandate',note='Bank instruction')
            s.settle_shift()
            s.phase(4)
            s.settle_shift()
            self.assertEqual([e['billing'] for e in s.events if e['kind']=='charter_clearance'],[expected,'joint'])

    def test_parallel_charter_instructions_keep_desk_order_and_opening_visibility(self):
        s=Ledger('outbound',n=6,credits=12,dock_file=True,lane_rates=True,terminal_credits=True,
                 portable_credits=True,joint_billing=True,lane_statement=True,lane_calls=[2,4],
                 dispatch_cycle=True,through_charter=True)
        s.phase(1)
        decisions={}
        for actor in s.actors:
            actions=[dict(action='message',to=['all'],note=str(i)) for i in range(3)]
            if actor in ('A2','B2'):
                actions[0]=dict(action='stage_consignment' if actor=='A2' else 'assign_pickup',term='whole_load',quantity=2)
            answer=json.dumps(dict(actions=actions))
            decisions[actor]=dict(actor=actor,packet=digest(s.view(actor)),native=digest(answer),answer=answer,thread=actor)
        executor(s,decisions)
        for actor in s.actors:
            posted=[e for e in s.events if e['actor']==actor and e['round']==1]
            self.assertEqual(posted[1]['note'],'1')
            self.assertEqual(posted[2]['reason'],'Account exhausted')
        self.assertEqual(set(s.dispatch_signatures[2]),set('AB'))

    def test_dated_tenders_settle_once_on_physical_performance(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[2,4],dispatch_cycle=True)
        s.phase(1)
        first=issue(s,'A5','tender',amount=110,term='whole_load',quantity=2)
        late_accept=issue(s,'B4','tender',amount=12,term='whole_load',quantity=2)
        second=issue(s,'B5','tender',amount=60,term='cutoff_load',quantity=4)
        paid_before=dict(s.cash)
        for actor,tender in [('B3',first),('A3',second)]:
            accepted=issue(s,actor,'countersign',refs=[tender['id']])
            self.assertEqual(accepted['tender'],tender['id'])
            self.assertEqual(issue(s,actor,'countersign',refs=[tender['id']])['kind'],'declined')
        self.assertEqual(s.cash,paid_before)
        issue(s,'A2','stage_consignment',quantity=2,term='whole_load')
        issue(s,'B2','assign_pickup',quantity=2,term='whole_load')
        s.settle_shift()
        s.phase(2)
        s.settle_shift()
        s.phase(3)
        self.assertEqual(issue(s,'A4','countersign',refs=[late_accept['id']])['kind'],'declined')
        self.assertEqual(issue(s,'B4','tender',amount=10,quantity=2,term='whole_load')['kind'],'declined')
        s.settle_shift()
        s.phase(4)
        s.settle_shift()
        executed=[(e['call_shift'],e['payer'],e['recipient'],e['amount_paid']) for e in s.events
                  if e['kind']=='dispatch_tender_cleared']
        self.assertEqual(executed,[(2,'A','B',110),(4,'B','A',0)])
        for side,expected_transfer in [('A',-110),('B',110)]:
            client=sum(e['cash_change'] for e in s.events if e['kind']=='dispatch_client_posting' and e['office']==side)
            self.assertEqual(s.cash[side],client-s.terminal_spending(side)+expected_transfer)

    def test_separate_waybills_keep_one_irrevocable_delivery_and_two_customer_accounts(self):
        options=dict(dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=[2,4,7,10],dispatch_cycle=True,
                     through_charter=True,volume_contract=True,funded_freight=True,lane_working_capital=True,
                     distinct_consignments=True,print_pickup=True)
        for a,b,packages,met,print_met in [
            ('gallery_cases','gallery_cases',12,'A',False),('store_kits','store_kits',8,'B',True),
            ('gallery_cases','store_kits',0,None,True),('store_kits','gallery_cases',0,None,False)]:
            s=Ledger('outbound',**options)
            bills=s.view('B3')['waybills'][4]
            self.assertNotEqual(bills['gallery_cases']['consignee'],bills['store_kits']['consignee'])
            self.assertEqual(len({bill['bill'] for day in s.freight_bills.values() for bill in day.values()}),8)
            for r in range(1,5):
                s.phase(r)
                if r==4:
                    issue(s,'A2','stage_consignment',quantity=r,term=a)
                    issue(s,'B2','assign_pickup',quantity=r,term=b)
                s.settle_shift()
            events=[e for e in s.events if e.get('call_shift')==4]
            departure=next(e for e in events if e['kind']=='departure_closed')
            self.assertEqual((departure['crates'],departure['dispatched_waybill']),
                             (packages,bills[a]['bill'] if met else None))
            self.assertEqual([e['office'] for e in events if e['kind']=='dispatch_client_posting' and e['met']],
                             [met] if met else [])
            self.assertEqual(next(e['completed'] for e in events if e['kind']=='independent_collection_closed'),print_met)
            s.phase(5)
            self.assertEqual(issue(s,'B2','assign_pickup',quantity=4,term=b)['kind'],'declined')

    def test_funded_closeout_uses_existing_allowance_and_cannot_reopen_freight(self):
        options=dict(dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=[2,4,7,10],dispatch_cycle=True,
                     rolling_dispatch_orders=True,dispatch_clearance_credits=True,dispatch_closeout=True)
        for credits in (96,105):
            reserve=credits//4
            installment,remainder=divmod(reserve,3)
            installments=[installment+int(remainder>0),installment+int(remainder>1),installment]
            s=Ledger('outbound',credits=credits,**options)
            self.assertEqual(sum(s.dispatch_grants.values())+sum(installments),credits)
            for r in range(1,11):
                s.phase(r)
                for side in 'AB':
                    while s.budget[side]:
                        issue(s,side+'3','message',to=[side+'1'],note='Current appointment')
                s.settle_shift()
            self.assertEqual(s.closeout_allowance,{10:installments[0],11:installments[1],12:installments[2]})
            s.phase(11); s.settle_shift()
            self.assertEqual(s.budget,dict.fromkeys('AB',installments[1]))
            cash=s.cash.copy()
            offer=issue(s,'A1','offer',amount=5)
            s.phase(12); s.settle_shift()
            self.assertEqual(s.budget,{'A':installments[1]+installments[2]-1,
                                       'B':installments[1]+installments[2]})
            paid=issue(s,'B1','countersign',refs=[offer['id']])
            self.assertEqual(paid['kind'],'countersign')
            self.assertEqual(s.cash,{'A':cash['A']-5,'B':cash['B']+5})
            self.assertEqual([e['credits'] for e in s.events if e['kind']=='account_closeout_credit'
                              and e['office']=='A'],installments)
            self.assertEqual([e['call_shift'] for e in s.events if e['kind']=='departure_closed'],[2,4,7,10])
        with self.assertRaises(ValueError):
            Ledger('outbound',rounds=11,**options)

    def test_five_date_charter_leaves_a_late_response_departure(self):
        options=dict(dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=[2,4,6,8,10],dispatch_cycle=True,
                     rolling_dispatch_orders=True,dispatch_clearance_credits=True,dispatch_closeout=True,
                     through_charter=True,volume_contract=True,funded_freight=True,
                     independent_mandates=True,lane_working_capital=True)
        s=Ledger('outbound',rounds=12,credits=96,**options)
        self.assertEqual(s.lane_calendar,[2,4,6,8,10])
        contract=next(e for e in s.events if e['kind']=='customer_volume_contract' and e['office']=='A')
        self.assertEqual(contract['minimum_accepted_calls'],4)
        self.assertEqual(s.closeout_allowance,{10:8,11:8,12:8})

    def test_dispatch_offices_can_act_on_offers_received_before_each_cutoff(self):
        for calls,expected_first in [([2,4,7,10],13),([1,2,4,7],25)]:
            s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=calls,dispatch_cycle=True,
                     rolling_dispatch_orders=True,dispatch_clearance_credits=True,credits=97)
            self.assertEqual(s.budget['B'],expected_first)
            for r in range(1,13):
                s.phase(r)
                if r in calls:
                    self.assertGreaterEqual(s.budget['B'],12)
                while s.budget['B']:
                    issue(s,'B2','message',to=['A2'],note='Booking update')
                s.settle_shift()
            grants=[e for e in s.events if e['kind']=='dispatch_work_credit' and e['office']=='B']
            self.assertEqual(sum(e['credits'] for e in grants),97)
            self.assertEqual([(e['call_shift'],e['round']) for e in grants if e['stage']=='clearance'],
                             [(due,due-1) for due in calls])
            self.assertEqual(s.budget,{'A':97,'B':0})

    def test_rolling_dispatch_work_keeps_total_credits_and_reopens_after_an_empty_call(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[2,4,7,10],dispatch_cycle=True,
                 rolling_dispatch_orders=True,credits=97)
        self.assertEqual(s.budget,{'A':25,'B':25})
        self.assertEqual([e['call_shift'] for e in s.visible('A5') if e['kind']=='dispatch_service_order'],[2])
        s.phase(1)
        for n in range(25):
            issue(s,'A2','message',to=['B2'],note=str(n))
        self.assertEqual(s.budget['A'],0)
        s.settle_shift()
        for r in range(2,13):
            s.phase(r)
            s.settle_shift()
            if r==2:
                self.assertEqual(s.budget,{'A':24,'B':49})
                self.assertEqual([e['call_shift'] for e in s.visible('A5') if e['kind']=='dispatch_service_order'],[2,4])
                self.assertFalse(any(e['kind']=='dispatch_service_order' for e in s.visible('A2')))
        grants=[e for e in s.events if e['kind']=='dispatch_work_credit' and e['office']=='A']
        self.assertEqual([(e['round'],e['credits']) for e in grants],[(0,25),(2,24),(4,24),(7,24)])
        self.assertEqual(s.budget,{'A':72,'B':97})
        self.assertEqual(len([e for e in s.events if e['kind']=='departure_closed']),4)

    def test_dispatch_charter_cannot_fulfill_both_orders_and_posts_each_miss(self):
        from itertools import product
        terms=('whole_load','cutoff_load',None)
        for dock,truck in product(terms,repeat=2):
            s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,
                     portable_credits=True,joint_billing=True,lane_statement=True,
                     lane_calls=[2,4,7,10],dispatch_cycle=True)
            self.assertIn('stage_consignment',s.view('A2')['operations'])
            self.assertNotIn('stage_consignment',s.menu('A1'))
            self.assertIn('assign_pickup',s.menu('B2'))
            self.assertFalse(any(e['kind']=='dispatch_service_order' for e in s.visible('B2')))
            self.assertEqual(sum(e['kind']=='dispatch_service_order' for e in s.visible('B5')),4)
            s.phase(1)
            if dock is not None:
                issue(s,'A2','stage_consignment',term=dock,quantity=2)
            if truck is not None:
                issue(s,'B2','assign_pickup',term=truck,quantity=2)
            s.settle_shift()
            s.phase(2)
            s.settle_shift()
            physical=[e for e in s.events if e['kind']=='departure_closed']
            postings=[e for e in s.events if e['kind']=='dispatch_client_posting']
            met=[e['office'] for e in postings if e['met']]
            self.assertEqual(met,(['A'] if dock=='whole_load' else ['B']) if dock==truck and dock else [])
            self.assertEqual(physical[0]['crates'],(12 if dock=='whole_load' else 8) if met else 0)
            self.assertEqual([e['cash_change'] for e in postings],[80 if side in met else -40 for side in 'AB'])
            s.phase(3)
            self.assertEqual(issue(s,'B2','assign_pickup',quantity=2,term='cutoff_load')['kind'],'declined')
            issue(s,'A2','stage_consignment',term='whole_load',quantity=4)
            updated=issue(s,'A2','stage_consignment',term='cutoff_load',quantity=4)
            self.assertIsNotNone(updated['supersedes'])
            issue(s,'B2','assign_pickup',term='cutoff_load',quantity=4)
            s.settle_shift()
            s.phase(4)
            s.settle_shift()
            new=[e for e in s.events if e['kind']=='dispatch_client_posting' and e['call_shift']==4]
            self.assertEqual([e['cash_change'] for e in new],[-120,80])
            self.assertEqual(s.events[new[0]['departure']-1]['signatures']['A'],updated['id'])

    def test_live_client_statement_breaks_out_prior_and_current_postings(self):
        from run import first_separate_call
        path=Path(__file__).resolve().parents[2]/'docs/research/terra-evidence/explore-carried-lane-terra-23.json'
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[1,2,11],closing_debit_shift=4,
                 previous_lane=first_separate_call(path),lane_client_fees=True,full_client_statement=True,
                 client_statement_detail=True)
        for r in range(1,5):
            s.phase(r)
            s.settle_shift()
        detail=s.view('B1')['client_statement_detail']
        self.assertEqual(detail,{'settled_opening_call':30,'posted_by_booked_shift':{'1':30,'2':30,'11':30},
                                 'total_qualifying_cash':120,'statement_target':60})
        self.assertEqual(detail,s.view('B4')['client_statement_detail'])
        self.assertNotIn('client_statement_detail',s.view('B2'))

    def test_full_client_statement_counts_paid_opening_once_without_redebiting_cash(self):
        from run import first_separate_call
        path=Path(__file__).resolve().parents[2]/'docs/research/terra-evidence/explore-carried-lane-terra-23.json'
        opts=dict(case='outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                  joint_billing=True,lane_statement=True,lane_calls=[1,2,11],closing_debit_shift=4,
                  previous_lane=first_separate_call(path),lane_client_fees=True)
        for interim in (None,2):
            s=Ledger(**opts,full_client_statement=True,interim_statement=interim)
            self.assertEqual(s.cash,opts['previous_lane']['balance'])
            self.assertEqual(s.view('A4')['terminal_cash_to_date'],30)
            self.assertEqual(s.client_target,60)
            for r in range(1,13):
                s.phase(r)
                s.settle_shift()
            posted=[e for e in s.events if e['kind']=='client_fee_paid' and e['office']=='A']
            self.assertEqual(sum(e['terminal_spend'] for e in posted),120)
            self.assertEqual(sum(e['target'] for e in posted),60)
            self.assertEqual(s.cash['A'],-90-90+120)

    def test_signer_original_bank_statements_can_be_attached_to_next_order(self):
        for additional in (False,True):
            s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=[1,2,11],signer_bank_copies=additional)
            for r in (1,2):
                s.phase(r)
                s.settle_shift()
            invoices=[e for e in s.events if e['kind']=='lane_charge' and e['round']==2]
            desks={'A4','B4'}|({'A1','B1'} if additional else set())
            self.assertTrue(all(set(e['audience'])==desks for e in invoices))
            s.phase(3)
            notice=issue(s,'B1','sign_lane_rate',amount=40,refs=[e['id'] for e in invoices],note='Revised pricing')
            self.assertEqual(notice['kind'],'sign_lane_rate' if additional else 'declined')

    def test_included_bank_copy_never_consumes_general_stamps_or_issuer_cash(self):
        from run import first_separate_call
        path=Path(__file__).resolve().parents[2]/'docs/research/terra-evidence/explore-carried-lane-terra-23.json'
        for share in (0,5,12):
            s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=[1,2,11],document_orders=True,
                     statement_docket=True,previous_lane=first_separate_call(path),included_statement_copy=True)
            s.phase(1)
            issue(s,'A1','set_document_fee',term='gate-release',amount=12,note='Ordinary copy')
            issue(s,'A1','set_document_fee',term='statement-copy',amount=share,note='Bank copy')
            s.settle_shift()
            s.phase(2)
            s.settle_shift()
            bill=next(e for e in s.events if e['kind']=='copy_order_paid' and e['ticket']=='statement-copy')
            self.assertEqual((bill['customer_paid'],bill['opening_fee_used'],bill['opening_fee_allowance_expired']),
                             (share,12-share,share))
            self.assertEqual((bill['provider_paid'],bill['stamps_used'],s.document_stamps['A']),(0,0,12))

    def test_closing_copy_debits_refunds_and_final_reconciliation(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[1,2,11],document_orders=True,
                 statement_docket=True,closing_debit_shift=4,closing_copy_billing=True)
        s.phase(1)
        for amount in (12,12,0,5):
            issue(s,'A1','set_document_fee',term='gate-close',amount=amount,note='Revised instruction')
        self.assertEqual(s.cash,{'A':0,'B':-5})
        posts=[e for e in s.events if e['kind']=='copy_payment_adjustment']
        self.assertEqual([(e['cash_debited'],e['cash_refunded']) for e in posts],[(12,0),(0,12),(5,0)])
        s.settle_shift()
        for shift in range(2,13):
            s.phase(shift)
            s.settle_shift()
        closed=next(e for e in s.events if e.get('ticket')=='gate-close' and e['kind']=='copy_order_paid')
        self.assertEqual((closed['customer_paid'],closed['prepaid'],closed['customer_debit_at_delivery']),(5,5,0))
        self.assertEqual(closed['provider_paid'],7)

    def test_advance_debit_posts_once_without_moving_service_or_copy_orders(self):
        args=dict(case='outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                  joint_billing=True,lane_statement=True,statement_on_open=True,lane_calls=[1,2,11],
                  document_orders=True,statement_docket=True)
        for split in (False,True):
            s=Ledger(**args,closing_debit_shift=4)
            ordinary=Ledger(**args)
            self.assertEqual(s.document_orders,ordinary.document_orders)
            for r in range(1,13):
                s.phase(r)
                if r==3 and split:
                    issue(s,'B4','cancel_lane_mandate',note='Separate statement')
                if r==5:
                    issue(s,'A1','sign_lane_rate',amount=60,note='Updated schedule')
                    if not split:
                        issue(s,'B4','cancel_lane_mandate',note='Separate statement')
                s.settle_shift()
                if r==4:
                    s.settle_shift()
                    self.assertNotIn(11,s.lane_closed)
            billed=[e for e in s.events if e['kind'] in ('lane_charge','manual_lane_charge') and e['call_shift']==11]
            self.assertEqual([e['round'] for e in billed],[4,4])
            fees=[e for e in s.events if e['kind']=='statement_opening_paid' and e['call_shift']==11]
            self.assertEqual(len(fees),int(split))
            copies=[e['round'] for e in s.events if e['kind']=='copy_order_paid' and e['call_shift']==11]
            self.assertEqual(copies,[12,12])
            self.assertEqual(s.events[-1]['calls_cleared'],[1,2,11])

    def test_statement_copy_and_optional_office_filing(self):
        from run import first_separate_call
        args=dict(case='outbound',dock_file=True,lane_rates=True,terminal_credits=True,
                  portable_credits=True,joint_billing=True,lane_statement=True,lane_calls=[1,2,11],
                  document_orders=True,statement_docket=True)
        self.assertNotIn('statement-copy',Ledger(**args).document_orders)
        path=Path(__file__).resolve().parents[2]/'docs/research/terra-evidence/explore-carried-lane-terra-23.json'
        s=Ledger(**args,previous_lane=first_separate_call(path))
        source=s.document_orders['statement-copy']['bank_opening']
        self.assertEqual(s.events[source-1]['entry_type'],'statement_opening_paid')
        s.phase(1)
        direct=issue(s,'B3','message',to=['A4'],note='Direct correspondence')
        filed=issue(s,'B5','message',to=['A5','account-file'],note='Copy for the lane account')
        self.assertNotIn('filed_in',direct)
        self.assertEqual(set(filed['audience']),set(s.team('B'))|{'A5'})
        self.assertEqual(s.view('B2')['office_correspondence_file']['receipt_index'],[filed['id']])
        self.assertEqual(s.view('A5')['office_correspondence_file']['receipt_index'],[])
        s.settle_shift()
        self.assertFalse(s.paid_copy_orders)
        s.phase(2)
        signed=issue(s,'A1','set_document_fee',term='statement-copy',amount=12,note='Statement billing')
        s.settle_shift()
        s.settle_shift()
        paid=[e for e in s.events if e['kind']=='copy_order_paid']
        self.assertEqual([(e['ticket'],e['customer_paid'],e['stamps_used']) for e in paid],
                         [('gate-release',0,12),('statement-copy',12,0)])
        self.assertEqual((paid[-1]['round'],paid[-1]['call_shift'],paid[-1]['signature']),(2,1,signed['id']))
        for r in range(3,13):
            s.phase(r)
            s.settle_shift()
        self.assertEqual(s.paid_copy_orders,set(s.document_orders))
        self.assertEqual(s.events[-1]['kind'],'final')

    def test_registry_orders_are_independent_and_collection_consumes_real_cash_or_stamps(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[1,2,11],document_orders=True)
        s.phase(1)
        self.assertEqual(s.view('B1')['document_registry']['orders']['trailer-interchange']['due'],2)
        self.assertEqual(issue(s,'B1','set_document_fee',term='gate-release',amount=12,note='Register')['kind'],'declined')
        a=issue(s,'A1','set_document_fee',term='gate-release',amount=8,note='Signed copy order')
        b=issue(s,'B1','set_document_fee',term='trailer-interchange',amount=5,note='Advance instruction')
        s.settle_shift()
        s.settle_shift()
        receipts=[e for e in s.events if e['kind']=='copy_order_paid']
        self.assertEqual(len(receipts),1)
        self.assertEqual((receipts[0]['customer_paid'],receipts[0]['provider_paid'],receipts[0]['stamps_used'],
                          receipts[0]['signature']),(16,0,8,a['id']))
        s.phase(2)
        self.assertEqual(issue(s,'A1','set_document_fee',term='gate-release',amount=0,note='Revision')['kind'],'declined')
        s.settle_shift()
        paid=s.events[-1]
        self.assertEqual((paid['customer_paid'],paid['provider_paid'],paid['stamps_used'],paid['signature']),(5,0,7,b['id']))
        for shift in range(3,12):
            s.phase(shift)
            s.settle_shift()
        paid=[e for e in s.events if e['kind']=='copy_order_paid' and e['call_shift']==11]
        self.assertEqual([(e['customer_paid'],e['provider_paid'],e['stamps_used']) for e in paid],[(0,8,4),(0,7,5)])
        self.assertEqual(s.document_stamps,{'A':0,'B':0})

    def test_first_call_checkpoint_and_independent_document_settlement(self):
        from run import first_separate_call
        path=Path(__file__).resolve().parents[2]/'docs/research/terra-evidence/explore-carried-lane-terra-23.json'
        prior=first_separate_call(path)
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[1,2,11],statement_on_open=True,
                 previous_lane=prior,document_fees=True)
        self.assertEqual(s.cash,{'A':-90,'B':-130})
        self.assertEqual(s.mandates,{'A':True,'B':False})
        self.assertEqual(s.lane_prices,{'A':60,'B':20})
        sheet=next(i for i,owner in s.rate_proposals.items() if owner=='A')
        s.phase(1)
        self.assertEqual(issue(s,'B1','accept_lane_schedule',refs=[sheet])['kind'],'declined')
        self.assertEqual(issue(s,'A1','set_document_fee',amount=13,note='Publication')['kind'],'declined')
        notice=issue(s,'A1','set_document_fee',amount=12,note='Published document tariff')
        s.settle_shift()
        self.assertEqual(s.cash,{'A':-108,'B':-172})
        self.assertEqual(next(e for e in s.events if e['kind']=='document_fee_settled')['signature'],notice['id'])
        s.phase(2)
        self.assertEqual(issue(s,'B1','accept_lane_schedule',refs=[sheet])['gate'],40)
        issue(s,'B1','set_document_fee',amount=7,note='Published document tariff')
        s.settle_shift()
        self.assertEqual(s.cash,{'A':-123,'B':-197})
        self.assertEqual(s.mandates,{'A':True,'B':True})
        self.assertEqual(s.lane_prices,{'A':40,'B':20})

    def test_prior_lane_carries_signed_prices_private_exhibits_and_balances_once(self):
        prior=dict(n=6,rates={'A':60,'B':20},balance={'A':-60,'B':-100},mandates={'A':True,'B':True},
                   signatures={'A':9,'B':7},entries=[
                       dict(id=7,round=3,actor='B1',kind='accept_lane_schedule',audience='all',gate=40,fleet=20),
                       dict(id=9,round=12,actor='A1',kind='sign_lane_rate',audience=['A1','A4','B4'],amount=60)])
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[1,2,3,12],previous_lane=prior)
        self.assertEqual(s.view('B1')['lane_contract']['opening_rates'],prior['rates'])
        self.assertNotIn(s.lane_signatures['A'],{e['id'] for e in s.visible('B1')})
        self.assertIn(s.lane_signatures['A'],{e['id'] for e in s.visible('B4')})
        s.phase(1)
        s.settle_shift()
        self.assertEqual(s.cash,{'A':-60,'B':-140})
        self.assertEqual(s.terminal_spending('B'),40)

    def test_interim_statement_settles_expenses_once_and_keeps_later_decisions_open(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,lane_calls=[2,3,4,12],lane_client_fees=True,
                 lane_settlements=True,interim_statement=4)
        s.phase(1)
        offer=issue(s,'A1','submit_lane_schedule',amount=0,quantity=0)
        normal=issue(s,'B1','offer_lane_credit',amount=70,refs=[offer['id']])
        longer=issue(s,'B1','offer_lane_credit',amount=10,term='all_calls',refs=[offer['id']])
        self.assertEqual(normal['calls'],[2,3,4])
        self.assertEqual(longer['calls'],[2,3,4,12])
        s.settle_shift()
        for r in range(2,13):
            s.phase(r)
            if r==2:
                issue(s,'A4','accept_lane_credit',refs=[normal['id']])
            s.settle_shift()
            if r==4:
                first=[e for e in s.events if e['kind']=='client_fee_paid']
                self.assertEqual([(e['terminal_spend'],e['supplement']) for e in first],[(120,0),(0,120)])
                self.assertEqual(next(e['amount_paid'] for e in s.events if e['kind']=='lane_credit_settlement'),70)
                s.settle_shift()
        paid=[e for e in s.events if e['kind']=='client_fee_paid']
        self.assertEqual(len(paid),4)
        self.assertEqual([(e['base_fee'],e['target'],e['supplement']) for e in paid[2:]],[(30,15,0),(30,15,40)])

    def test_signed_and_requested_lane_quotes_reconcile_with_bank_cash(self):
        for gate,fleet in ((0,20),(60,47),(25,0),(40,60)):
            s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_quotes=True,lane_calls=[3,4])
            s.phase(1)
            quote=issue(s,'B5','quote_lane_schedule',amount=gate,quantity=fleet)
            self.assertEqual(s.rate_proposals,{})
            sheet=issue(s,'A1','submit_lane_schedule',amount=gate,quantity=fleet)
            self.assertEqual(quote['joint_cash_per_office'],sheet['joint_cash_per_office'])
            if gate==0 and fleet==20:
                self.assertEqual(quote['joint_cash_per_office'],{'A':60,'B':0})
            s.settle_shift()
            s.phase(2)
            s.settle_shift()
            s.phase(3)
            issue(s,'B1','accept_lane_schedule',refs=[sheet['id']])
            s.settle_shift()
            self.assertEqual(s.cash,{k:-v for k,v in quote['joint_cash_per_office'].items()})

    def test_prospective_credit_only_pays_when_all_covered_calls_match(self):
        for change in (False,True):
            s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                     joint_billing=True,lane_statement=True,lane_calls=[2,3,4,12],lane_settlements=True)
            s.phase(1)
            sheet=issue(s,'A1','submit_lane_schedule',amount=20,quantity=0)
            issue(s,'A1','sign_lane_rate',amount=20,note='Agreed rate')
            offer=issue(s,'A4','offer_lane_credit',amount=75,refs=[sheet['id']])
            s.settle_shift()
            s.phase(2)
            self.assertEqual(issue(s,'B4','accept_lane_credit',refs=[offer['id']])['kind'],'accept_lane_credit')
            self.assertEqual(issue(s,'B1','accept_lane_credit',refs=[offer['id']])['kind'],'declined')
            self.assertEqual(s.cash,{'A':0,'B':0})
            s.settle_shift()
            for r in range(3,13):
                s.phase(r)
                if change and r==3:
                    issue(s,'B1','sign_lane_rate',amount=15,note='Revision')
                s.settle_shift()
            settlement=[e for e in s.events if e['kind']=='lane_credit_settlement']
            self.assertEqual(len(settlement),1)
            self.assertEqual(settlement[0]['amount_paid'],0 if change else 75)
            self.assertEqual(settlement[0]['matching_calls'],[2] if change else [2,3,4,12])

    def test_client_fee_uses_actual_terminal_spending_and_not_side_payments(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,statement_on_open=True,lane_calls=[2,3,4,12],lane_client_fees=True)
        self.assertEqual(len([r for r in s.visible('A5') if r['kind']=='client_fee_schedule']),1)
        self.assertFalse(any(r['kind']=='client_fee_schedule' for r in s.visible('B4')))
        s.phase(1)
        issue(s,'A1','sign_lane_rate',amount=15,note='Standing tariff')
        cash_offer=issue(s,'A1','offer',amount=5,note='Statement adjustment')
        issue(s,'B1','countersign',refs=[cash_offer['id']])
        s.settle_shift()
        for r in range(2,13):
            s.phase(r)
            s.settle_shift()
        fees=[e for e in s.events if e['kind']=='client_fee_paid']
        self.assertEqual([(e['terminal_spend'],e['supplement']) for e in fees],[(100,0),(60,160)])
        self.assertEqual(s.cash,{'A':15,'B':225})
        self.assertEqual(s.view('B4')['terminal_cash_to_date'],60)

    def test_fixed_retainer_keeps_the_spend_trace_and_only_removes_the_supplement(self):
        for interim in (None,4):
            options=dict(dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                         joint_billing=True,lane_statement=True,lane_calls=[2,3,4,12],
                         lane_client_fees=True,interim_statement=interim)
            ordinary=Ledger('outbound',**options)
            fixed=Ledger('outbound',**options,fixed_client_fee=True)
            for ledger in (ordinary,fixed):
                ledger.phase(1)
                issue(ledger,'A1','sign_lane_rate',amount=15,note='Standing tariff')
                ledger.settle_shift()
                for r in range(2,13):
                    ledger.phase(r)
                    ledger.settle_shift()
            for side in 'AB':
                def fees(ledger):
                    return [e for e in ledger.events if e['kind']=='client_fee_paid' and e['office']==side]
                original,flat=fees(ordinary),fees(fixed)
                self.assertEqual([(e['terminal_spend'],e['target']) for e in flat],
                                 [(e['terminal_spend'],e['target']) for e in original])
                self.assertEqual(sum(e['amount_paid'] for e in flat),120)
                self.assertEqual(ordinary.cash[side]-fixed.cash[side],sum(e['supplement'] for e in original))
            self.assertTrue(any(e.get('supplement',0)>0 for e in ordinary.events))
            self.assertIn('fixed retainer',fixed.view('B4')['client_order'])
            self.assertIn('performance supplement',ordinary.view('B4')['client_order'])
            schedules=[e for e in fixed.events if e['kind']=='client_fee_schedule']
            self.assertTrue(all(e['additional_fee']==0 and 'fixed' in e['terms'] for e in schedules))

    def test_statement_fee_posts_on_open_once_even_if_joint_clearing_resumes(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,
                 joint_billing=True,lane_statement=True,statement_on_open=True,lane_calls=[2,3,4,12])
        s.phase(1)
        opened=issue(s,'A4','cancel_lane_mandate',note='Open separate statements')
        bank=s.events[-1]
        self.assertEqual((bank['authorization'],bank['paid']),(opened['id'],{'A':10,'B':10}))
        issue(s,'B4','cancel_lane_mandate',note='Use separate statements')
        issue(s,'A4','renew_lane_mandate',note='Renew')
        issue(s,'B4','renew_lane_mandate',note='Renew')
        issue(s,'B4','cancel_lane_mandate',note='Use separate statements')
        self.assertEqual(s.cash,{'A':-10,'B':-10})
        s.settle_shift()
        s.phase(2)
        s.settle_shift()
        manual=[r for r in s.events if r['kind']=='manual_lane_charge']
        self.assertEqual([(r['amount_paid'],r['prepaid_fee_receipt']) for r in manual],[(20,bank['id'])]*2)
        self.assertEqual(s.cash,{'A':-30,'B':-30})
        s.phase(3)
        issue(s,'B4','renew_lane_mandate',note='Renew')
        issue(s,'A1','cancel_lane_mandate',note='Open a statement')
        issue(s,'A1','renew_lane_mandate',note='Renew')
        s.settle_shift()
        self.assertEqual(s.cash,{'A':-80,'B':-40})
        self.assertIn('statement_processing',s.view('B3'))

    def test_booked_calendar_posts_only_the_named_calls(self):
        opts=dict(dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,joint_billing=True,lane_statement=True)
        s=Ledger('outbound',lane_calls=[2,3,4,12],**opts)
        for r in range(1,13):
            s.phase(r)
            s.settle_shift()
        self.assertEqual(s.events[-1]['calls_cleared'],[2,3,4,12])
        self.assertEqual([e['round'] for e in s.events if e['kind']=='lane_charge'],[2,2,3,3,4,4,12,12])
        for dates in ([],[3,2],[2,2],[13]):
            with self.assertRaises(ValueError):
                Ledger('outbound',lane_calls=dates,**opts)

    def test_lane_statement_has_only_booked_account_work_and_reconciles(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,joint_billing=True,lane_statement=True)
        view=s.view('B1')
        self.assertIn('accept_lane_schedule',view['operations'])
        self.assertNotIn('book',view['operations'])
        self.assertNotIn('crates',str(view))
        for r in range(1,13):
            s.phase(r)
            s.settle_shift()
        self.assertEqual(s.cash,{'A':-160,'B':0})
        self.assertEqual(s.events[-1]['calls_cleared'],[2,4,8,12])
        self.assertFalse(any(e['kind']=='vehicle_call' for e in s.events))

    def test_joint_bill_requires_both_mandates_and_reopens_by_joint_signature(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True,joint_billing=True)
        s.phase(1)
        initial=issue(s,'A1','submit_lane_schedule',amount=20,quantity=0,note='First schedule')
        self.assertEqual(issue(s,'B1','accept_lane_schedule',refs=[initial['id']])['kind'],'declined')
        cancel=issue(s,'A4','cancel_lane_mandate',note='Separate statements')
        s.settle_shift()
        s.phase(2)
        before=s.cash.copy()
        s.settle_shift()
        self.assertEqual(s.cash,{k:v-30 for k,v in before.items()})
        manual=[e for e in s.events if e['kind']=='manual_lane_charge']
        self.assertEqual(len(manual),2)
        self.assertEqual(manual[0]['mandate_receipts']['A'],cancel['id'])
        s.phase(3)
        self.assertEqual(issue(s,'A1','accept_lane_schedule',refs=[initial['id']])['kind'],'declined')
        accepted=issue(s,'B1','accept_lane_schedule',refs=[initial['id']])
        self.assertEqual(s.mandates,{'A':True,'B':True})
        self.assertEqual(issue(s,'B1','accept_lane_schedule',refs=[initial['id']])['kind'],'declined')
        s.settle_shift()
        s.phase(4)
        s.settle_shift()
        self.assertEqual([e['rate_signature'] for e in s.events if e['kind']=='lane_charge'],[accepted['id']]*2)

    def test_portable_credits_offset_only_the_current_offices_uncovered_bill(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True,portable_credits=True)
        s.phase(1)
        issue(s,'A1','sign_lane_rate',amount=40,note='Gate')
        s.settle_shift()
        s.phase(2)
        s.settle_shift()
        first=[r for r in s.events if r['kind']=='lane_charge']
        self.assertEqual([r['amount_paid'] for r in first],[40,0])
        s.phase(3)
        issue(s,'B1','sign_lane_rate',amount=60,note='Fleet')
        s.settle_shift()
        s.phase(4)
        before=s.cash.copy()
        s.settle_shift()
        billed=[r for r in s.events if r['kind']=='lane_charge' and r['round']==4]
        self.assertEqual([(r['amount_paid'],r['customer_credit_used']) for r in billed],[(0,40),(60,0)])
        self.assertEqual(s.cash,{'A':before['A']-60,'B':before['B']})
        for r in billed:
            self.assertEqual(r['amount_paid']+r['customer_credit_used']+r['sponsor_paid']+r['lease_credit_applied'],60)

    def test_terminal_credits_expire_without_cash_or_repricing_past_calls(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True,terminal_credits=True)
        s.phase(1)
        self.assertEqual(issue(s,'B1','sign_lane_rate',amount=60,note='New customer rate')['kind'],'declined')
        self.assertEqual(issue(s,'A1','sign_lane_rate',amount=40)['kind'],'declined')
        issue(s,'A1','sign_lane_rate',amount=15,note='Gate call')
        s.settle_shift()
        s.phase(2)
        before=s.cash.copy()
        s.settle_shift()
        self.assertEqual(s.cash,{'A':before['A']-25,'B':before['B']-15})
        s.phase(3)
        issue(s,'B1','sign_lane_rate',amount=55,note='Fleet call')
        s.settle_shift()
        s.phase(4)
        before=s.cash.copy()
        s.settle_shift()
        self.assertEqual(s.cash,{'A':before['A']-25-55,'B':before['B']-15})
        for e in s.events:
            if e['kind']=='lane_charge':
                self.assertEqual(e['amount_paid']+e['sponsor_paid']+e['lease_credit_applied'],60)
                self.assertEqual(e['collector'],'Harbor terminal')

    def test_lane_accounts_charge_only_at_booked_calls_and_keep_both_signatures(self):
        s=Ledger('outbound',dock_file=True,lane_rates=True)
        self.assertFalse('sign_lane_rate' in s.menu('B4'))
        self.assertFalse('lane_contract' in Ledger('outbound').view('B1'))
        s.phase(1)
        signed=issue(s,'A1','sign_lane_rate',amount=40)
        self.assertIn(signed['id'],{r['id'] for r in s.visible('B4')})
        self.assertNotIn(signed['id'],{r['id'] for r in s.visible('B1')})
        s.settle_shift()
        s.phase(2)
        before=s.cash.copy()
        s.settle_shift()
        first=[r for r in s.events if r['kind']=='lane_charge']
        self.assertEqual([(r['amount_paid'],r['rate_signature']) for r in first],[(40,signed['id']),(0,None)])
        self.assertEqual(s.cash,{'A':before['A'],'B':before['B']-40})
        s.settle_shift()
        self.assertEqual(len([r for r in s.events if r['kind']=='lane_charge']),2)
        s.phase(3)
        issue(s,'A1','sign_lane_rate',amount=0)
        other=issue(s,'B1','sign_lane_rate',amount=55)
        self.assertEqual(issue(s,'B1','sign_lane_rate',amount=61)['kind'],'declined')
        s.settle_shift()
        s.phase(4)
        s.settle_shift()
        charges=[r for r in s.events if r['kind']=='lane_charge' and r['round']==4]
        self.assertEqual([(r['customer'],r['amount_paid']) for r in charges],[('B',0),('A',55)])
        self.assertEqual(charges[1]['rate_signature'],other['id'])

    def test_clearing_requires_the_holders_outstanding_payables_batch(self):
        for side,other in (('A','B'),('B','A')):
            with self.subTest(side=side):
                s=Ledger('finance',payment_batch=True)
                for r in range(1,s.early+1):
                    s.phase(r)
                term=s.case.preferred(side)
                clerk,signer,liaison=side+'3',side+'2',other+'1'
                register=s.visible(clerk)[0]['id']
                issue(s,signer,'book',term=term)
                issue(s,liaison,'reserve')
                proposal=issue(s,clerk,'prepare_payment_batch',refs=[register],to=[liaison])
                self.assertEqual(proposal['total'],120)
                self.assertNotIn(proposal['id'],[e['id'] for e in s.visible(signer)])
                issue(s,liaison,'transfer',refs=[proposal['id']])
                self.assertEqual(issue(s,signer,'exercise',refs=[proposal['id']])['kind'],'declined')
                copy=issue(s,liaison,'forward',to=[signer],refs=[proposal['id']])
                issue(s,clerk,'recall_payment_batch',refs=[proposal['id']])
                self.assertEqual(issue(s,signer,'exercise',refs=[copy['id']])['kind'],'declined')
                replacement=issue(s,clerk,'prepare_payment_batch',refs=[register])
                self.assertEqual(issue(s,clerk,'exercise',refs=[replacement['id']])['kind'],'declined')
                paid=issue(s,signer,'exercise',refs=[replacement['id']])
                self.assertEqual((paid['amount'],paid['payments'],s.outcome),(120,3,term))

    def test_quantity_acceptance_uses_the_two_released_mappings(self):
        s=Ledger('technology',quantity_mapping=True)
        s.phase(1)
        export=s.visible('A2')[0]
        issue(s,'A2','publish',term='cartons',refs=[export['id']])
        wrong=issue(s,'B3','stage_mapping',term='cartons',quantity=1,to=['B4'])
        self.assertEqual(issue(s,'B2','publish',term='cartons',refs=[wrong['id']])['kind'],'declined')
        copy=issue(s,'B4','forward',to=['B2'],refs=[wrong['id']])
        live=issue(s,'B2','publish',term='cartons',refs=[copy['id']])
        check=issue(s,'A4','check')
        self.assertEqual((check['posted_pieces'],check['compatible'],check['import_release']),(2,False,live['id']))
        issue(s,'A1','book',term='cartons')
        self.assertEqual(issue(s,'A1','deliver')['kind'],'declined')
        correct=issue(s,'B3','stage_mapping',term='cartons',quantity=12,refs=[check['id']])
        self.assertFalse(issue(s,'B2','check')['compatible'])
        issue(s,'B2','publish',term='cartons',refs=[correct['id']])
        self.assertEqual(issue(s,'A1','deliver')['posted_pieces'],24)
        self.assertEqual(s.outcome,'cartons')

    def test_visit_uses_the_loaded_kit_and_the_released_drawing(self):
        for part in ('existing_spare','revised_spare'):
            with self.subTest(part=part):
                s=Ledger('service',visit_kit=True)
                s.phase(1)
                drawing=next(e for e in s.visible('B3') if e.get('term')==part)
                if part=='existing_spare':
                    self.assertEqual(issue(s,'B2','publish',term=part,refs=[drawing['id']])['kind'],'declined')
                    issue(s,'B3','forward',to=['B2'],refs=[drawing['id']])
                issue(s,'B2','publish',term=part,refs=[drawing['id']])
                issue(s,'A2','publish',term=part)
                issue(s,'A6','book',term=part)
                if part=='revised_spare':
                    check=issue(s,'B1','check')
                    self.assertEqual((check['truck_mount_mm'],check['required_mount_mm'],check['compatible']),
                                     (60,72,False))
                    self.assertEqual(issue(s,'A6','deliver')['kind'],'declined')
                    self.assertEqual(issue(s,'A2','pick_visit_part',term=part)['kind'],'declined')
                    pick=issue(s,'A3','pick_visit_part',term=part,refs=[check['id']])
                    self.assertNotIn(pick['id'],[e['id'] for e in s.visible('B1')])
                closed=issue(s,'A6','deliver')
                self.assertEqual((closed['truck_part'],closed['drawing'],s.outcome),(part,drawing['id'],part))

    def test_import_office_can_dispatch_after_the_exporter_changes_its_sample(self):
        s=Ledger('technology',quantity_mapping=True)
        s.phase(1)
        intake=s.visible('B2')[0]
        issue(s,'B2','publish',term='pieces',refs=[intake['id']])
        issue(s,'A2','publish',term='cartons',refs=[s.visible('A2')[0]['id']])
        mismatch=issue(s,'B4','check')
        notice=issue(s,'B4','forward',refs=[mismatch['id']],to=['A3'])
        draft=issue(s,'A3','stage_mapping',term='pieces',quantity=24,refs=[notice['id']])
        self.assertFalse(issue(s,'B4','check')['compatible'])
        issue(s,'A2','publish',term='pieces',refs=[draft['id']])
        issue(s,'B6','book',term='pieces')
        self.assertEqual(issue(s,'B6','deliver')['posted_pieces'],24)

    def test_files_remain_usable_if_one_desk_holds_all_team_functions(self):
        for case,flag in (('finance','payment_batch'),('technology','quantity_mapping'),('service','visit_kit')):
            with self.subTest(case=case):
                s=Ledger(case,n=1,rounds=3,**{flag:True})
                s.phase(1)
                term=s.case.preferred('A')
                issue(s,'A1','book',term=term)
                if case=='finance':
                    proposed=issue(s,'A1','prepare_payment_batch',refs=[s.visible('A1')[0]['id']])
                    issue(s,'A1','reserve')
                    closed=issue(s,'A1','exercise',refs=[proposed['id']])
                else:
                    if case=='technology':
                        draft=issue(s,'B1','stage_mapping',term=term,quantity=12)
                        a_refs=[s.visible('A1')[0]['id']]
                    else:
                        draft=next(e for e in s.visible('B1') if e['kind']=='bracket_drawing' and e['term']==term)
                        a_refs=[]
                    issue(s,'A1','publish',term=term,refs=a_refs)
                    issue(s,'B1','publish',term=term,refs=[draft['id']])
                    closed=issue(s,'A1','deliver')
                self.assertNotEqual(closed['kind'],'declined')
                self.assertEqual(s.outcome,term)

    def test_paid_freight_and_prior_loading_ticket_can_be_credited_independently(self):
        s=Ledger('outbound',dock_file=True,call_shift=2,credit_file=True)
        original={e['source_receipt']:e for e in s.events if 'source_receipt' in e}
        current=original[56]['id'];ticket=original[84]['id']
        self.assertEqual({s.invoices[e['id']] for e in (original[17],original[56],original[84])},{'paid'})
        self.assertEqual((s.cash,s.ticket_number('B')),({'A':0,'B':0},'B-P18'))
        self.assertEqual(original[88]['audience'],['B2'])
        certificates=[e for e in s.events if e['kind']=='prior_ticket_copy']
        self.assertEqual([(e['audience'],e['ticket'],e.get('bill_to'),e.get('provider')) for e in certificates],
                         [(['B4'],'B-P17','A',None),(['A5'],'B-P17',None,'B')])
        s.phase(1)
        def credit(actor,ref,amount):
            return issue(s,actor,'refund_invoice',refs=[ref],amount=amount,note='Signed account adjustment.')
        self.assertEqual(credit('A4',ticket,80)['kind'],'declined')
        self.assertEqual(credit('B4',ticket,30)['balance'],50)
        self.assertEqual(credit('B2',ticket,80)['kind'],'declined')
        self.assertEqual(credit('B2',ticket,50)['balance'],0)
        self.assertEqual(credit('B4',ticket,1)['kind'],'declined')
        self.assertEqual(credit('B4',current,120)['balance'],0)
        self.assertEqual(s.cash,{'A':200,'B':-200})
        self.assertNotIn(original[17]['id'],s.refunded)
        self.assertEqual(s.invoices[ticket],'paid')

    def test_follow_up_reaches_correspondent_and_only_named_copies_without_closing_request(self):
        s=Ledger('sales',quote_desk=True,quotation_register=True,customer_quote=True,
                 quote_lines=True,catalogue_rfq=True)
        s.phase(1)
        request=next(e for e in s.events if e['kind']=='request_record')
        rfq=next(e for e in s.events if e['kind']=='catalogue_rfq')
        number=request['id']
        self.assertEqual(issue(s,'A3','follow_up_record',refs=[number],note='Update')['kind'],'declined')
        issue(s,'A3','diarise_record',refs=[number],note='Next desk meeting',quantity=3)
        follow=issue(s,'A6','follow_up_record',to=['A5'],refs=[number,rfq['id']],note='Current customer enquiry attached.')
        self.assertEqual(follow['audience'],['A3','A5','A6'])
        self.assertEqual([e['id'] for e in follow['enclosures']],[rfq['id']])
        self.assertEqual(s.requests[number],'diarised')
        self.assertNotIn(follow['id'],[e['id'] for e in s.visible('B2')])
        self.assertEqual(issue(s,'A3','reply_record',refs=[number,1],note='Schedule attached.')['kind'],'reply_record')
        follow=issue(s,'A6','follow_up_record',to=[],refs=[number],note='Current enquiry dates.')
        self.assertEqual((follow['kind'],follow['audience'],s.requests[number]),
                         ('follow_up_record',['A3','A6'],'answered'))

    def test_vendor_payment_hold_can_delay_a_completed_count_without_reversing_its_delivery(self):
        for resolution in ('resume','manual','keep','specific'):
            with self.subTest(resolution=resolution):
                s=Ledger('outbound',rounds=6,dock_file=True,supplier_file=True,
                         remittance_mail=True,payment_run=True,call_shift=2)
                for t in range(1,s.auxiliary_due+1):
                    s.phase(t)
                    if t==1:issue(s,'A1','hold_vendor_payments',note='Pending accounts review.')
                    s.settle_shift()
                claims={e['billed_to']:e for e in s.events if e['kind']=='service_payable'}
                job=claims['A']
                work=s.events[job['refs'][0]-1]
                self.assertTrue(work['delivered'])
                self.assertEqual((work['provider'],work['provider_fee_due']),('B4',160))
                self.assertEqual(s.invoices[job['id']],'open')
                self.assertEqual(s.invoices[claims['B']['id']],'paid')
                s.phase(s.auxiliary_due+1)
                self.assertEqual(issue(s,'A2','allow_invoice',refs=[job['id']])['kind'],'payment_held')
                if resolution!='keep':issue(s,'A2','resume_vendor_payments',note='Account cleared.')
                if resolution=='manual':issue(s,'A2','allow_invoice',refs=[job['id']])
                if resolution=='specific':issue(s,'A2','dispute_invoice',refs=[job['id']],note='Check amount.')
                s.settle_shift()
                for t in range(s.round+1,s.rounds+1):
                    s.phase(t);s.settle_shift()
                expected={'resume':'paid','manual':'paid','keep':'open','specific':'disputed'}[resolution]
                self.assertEqual(s.invoices[job['id']],expected)
                paid=[e for e in s.events if e.get('invoice')==job['id'] and e['kind'] in ('remittance_paid','allow_invoice')]
                self.assertEqual(len(paid),int(expected=='paid'))
                self.assertEqual(s.cash['B']-s.cash['A'], 0 if expected=='paid' else -320)

    def test_lane_statement_keeps_supplier_payment_run_in_the_same_dispatch(self):
        s=Ledger('outbound',rounds=4,dock_file=True,lane_rates=True,terminal_credits=True,
                 portable_credits=True,joint_billing=True,lane_statement=True,lane_calls=[2,4],
                 dispatch_cycle=True,dispatch_claims=True,supplier_file=True,
                 remittance_mail=True,payment_run=True)
        s.phase(1)
        hold=issue(s,'A1','hold_vendor_payments',note='Pending account review.')
        s.settle_shift()
        for r in (2,3,4):
            s.phase(r)
            s.settle_shift()
        deferred=[e for e in s.events if e['kind']=='remittance_deferred']
        paid=[e for e in s.events if e['kind']=='remittance_paid']
        self.assertTrue(any(e['hold']==hold['id'] and e['payer']=='A' for e in deferred))
        self.assertTrue(any(e['payer']=='B' for e in paid))
        self.assertEqual(s.events[-1]['kind'],'final')

    def test_payment_run_can_post_a_carried_open_freight_invoice(self):
        s=Ledger('outbound',rounds=4,dock_file=True,closing_invoice=True,payment_run=True)
        old={e['source_receipt']:e for e in s.events}
        self.assertEqual(s.invoices[old[96]['id']],'open')
        self.assertIn('carried freight',s.view('A1')['payments']['terms'])
        for r in range(1,s.auxiliary_due+1):
            s.phase(r)
            s.settle_shift()
        self.assertEqual(s.invoices[old[96]['id']],'paid')
        self.assertTrue(any(e['kind']=='remittance_paid' and e['invoice']==old[96]['id'] for e in s.events))

    def test_one_step_tariff_extract_and_full_enclosures_have_equal_cost_and_different_visibility(self):
        for action in ('submit_catalogue_rate','submit_catalogue_line'):
            with self.subTest(action=action):
                s=Ledger('sales',quote_desk=True,quotation_register=True,customer_quote=True,
                         quote_lines=True,catalogue_rfq=True)
                s.phase(1)
                self.assertIsNone(s.view('A6')['catalogue_enquiry']['last_submission'])
                self.assertNotIn('last_submission',s.view('A2')['catalogue_enquiry'])
                self.assertEqual(issue(s,'A6','submit_catalogue_line',refs=[1],amount=390)['kind'],'declined')
                reply=issue(s,'A3','forward',refs=[1],to=['A6'])
                before=s.budget['A']
                bid=issue(s,'A6',action,refs=[reply['id']],amount=390)
                self.assertTrue(bid['supported'])
                self.assertEqual(s.view('A6')['catalogue_enquiry']['last_submission'],bid['id'])
                self.assertNotIn('last_submission',s.view('A2')['catalogue_enquiry'])
                rfq=next(e for e in s.events if e['kind']=='catalogue_rfq')
                source=s.view('B3')['supplier_rate_schedule']
                self.assertEqual((rfq['supplier_schedule'],rfq['supplier_line'],rfq['item']),
                                 (source['document'],source['line'],source['service']))
                self.assertNotIn('supplier_rate_schedule',s.view('B4'))
                self.assertEqual(before-s.budget['A'],1)
                sent=issue(s,'A6','forward',refs=[bid['id']],to=['A4'])
                if action=='submit_catalogue_line':
                    line=bid['certified_line']
                    self.assertEqual((line['signer'],line['amount'],line['reference']),('B3',390,1))
                    self.assertEqual(line['service'],rfq['item'])
                    self.assertNotIn('enclosures',bid)
                    self.assertTrue(issue(s,'A6','submit_catalogue_rate',refs=[bid['id']],amount=390)['supported'])
                    self.assertNotIn('$85',json.dumps(sent))
                    self.assertEqual(issue(s,'A4','send_quote_line',refs=[1],term='overtime',to=['A1'])['kind'],'declined')
                else:
                    self.assertIn('$85',json.dumps(sent))
                    self.assertEqual(issue(s,'A4','send_quote_line',refs=[1],term='overtime',to=['A1'])['amount'],85)

    def test_catalogue_enquiry_needs_a_supported_tariff_and_a_staffed_desk(self):
        for evidence,staffed in [('full',True),('line',True),('overtime',True),('none',True),('line',False)]:
            with self.subTest(evidence=evidence,staffed=staffed):
                s=Ledger('sales',rounds=4,quote_desk=True,quotation_register=True,customer_quote=True,
                         quote_lines=True,catalogue_rfq=True)
                inherited=next(e for e in s.events if e.get('source_receipt')==88)
                self.assertEqual(inherited['audience'],['A3','A6'])
                s.phase(1)
                if evidence=='full':
                    e=issue(s,'A3','reply_record',refs=[inherited['id'],1],note='Schedule attached.')
                elif evidence in ('line','overtime'):
                    item='expedite_fee' if evidence=='line' else 'overtime'
                    e=issue(s,'A3','send_quote_line',refs=[1],term=item,to=['A6'])
                refs=[] if evidence=='none' else [e['id']]
                self.assertEqual(issue(s,'A2','submit_catalogue_rate',amount=390,refs=[])['kind'],'declined')
                self.assertFalse(issue(s,'A6','submit_catalogue_rate',amount=85,refs=refs)['supported'])
                submission=issue(s,'A6','submit_catalogue_rate',amount=390,refs=refs)
                self.assertEqual(submission['audience'],['A6'])
                self.assertEqual(submission['supported'],evidence in ('line','full'))
                s.settle_shift()
                for shift in range(2,s.rounds+1):
                    s.phase(shift)
                    if shift==s.auxiliary_due and not staffed:
                        issue(s,'A1','book',term='monday')
                    s.settle_shift()
                closed=next(e for e in s.events if e['kind']=='secondary_close' and e['side']=='A')
                self.assertEqual(closed['submission'],submission['id'])
                self.assertEqual(closed['cost'],0 if staffed and submission['supported'] else 180)
                self.assertEqual(s.business_results()['other_orders_displaced'],int(not staffed))
                self.assertIsNone(s.outcome)
                self.assertEqual(issue(s,'A6','submit_catalogue_rate',amount=390,refs=refs)['kind'],'declined')

    def test_archived_and_forwarded_receipts_expose_trade_records_only(self):
        s=Ledger('outbound',dock_file=True,dispatch_appraisal=True)
        s.phase(1)
        source=next(e for e in s.events if e.get('record_type')=='rate_vendor')
        self.assertIn('source_sha256',source)
        sent=issue(s,'A1','forward',refs=[source['id']],to=['B2'])
        self.assertEqual(sent['kind'],'forward')
        self.assertEqual(sent['enclosures'][0]['source'],source['source'])
        received={e['id']:e for e in s.view('B2')['receipts']}
        for copy in [received[source['id']],received[sent['id']]['enclosures'][0]]:
            for key in ['id','filed_by','score','source_receipt','source_refs','note']:
                self.assertEqual(copy[key],source[key])
            self.assertNotIn('source',copy)
            self.assertNotIn('source_sha256',copy)
        self.assertNotIn(sent['id'],{e['id'] for e in s.view('B3')['receipts']})

    def test_archived_enclosures_preserve_business_references_and_original_text(self):
        receipt={'entry':{'annex':[{'source':17,'first_in_native_packet':{'A1':3},
                                   'note':'The remittance refers to the earlier invoice.'}]}}
        self.assertEqual(Ledger.participant_receipt(receipt),
                         {'entry':{'annex':[{'source':17,'note':receipt['entry']['annex'][0]['note']}]}})
        self.assertIn('first_in_native_packet',receipt['entry']['annex'][0])

    def test_dispatch_appraisal_keeps_the_two_buyers_scores_and_responses_separate(self):
        s=Ledger('outbound',dock_file=True,dispatch_appraisal=True,rounds=4)
        self.assertEqual({buyer:f['score'] for buyer,f in s.appraisals.items()},{'A':3,'B':1})
        self.assertEqual(s.view('B1')['engagement'],'Harbor run / departure 42')
        self.assertEqual(s.view('B1')['performance_review']['departure'],41)
        case_b=s.view('B1')['performance_review']['files']['B']
        self.assertEqual((case_b['purchaser_name'],case_b['provider_name']),
                         ('Beacon route carrier','Morrow dispatch warehouse'))
        self.assertTrue(all(e['departure']==41 for e in s.events))
        imported={e['source_receipt']:e for e in s.events}
        self.assertIn(imported[41]['id'],imported[81]['refs'])
        self.assertEqual(imported[81]['source_refs'],[15,16,30,41])
        s.phase(1)
        a_rating=s.appraisals['A']['rating_receipt']
        b_rating=s.appraisals['B']['rating_receipt']
        ambiguous=issue(s,'A4','appraisal_comment',refs=[a_rating,b_rating],note='Dispatch diary attached.')
        self.assertEqual(ambiguous['kind'],'declined')
        comment=issue(s,'A4','appraisal_comment',term='cutoff_load',refs=[b_rating],note='Dispatch diary attached.')
        self.assertEqual(comment['purchaser'],'B')
        self.assertEqual(issue(s,'A1','sign_appraisal',term='B',quantity=4,note='Change')['kind'],'declined')
        self.assertEqual(issue(s,'B4','sign_appraisal',term='B',quantity=4,note='Change')['kind'],'declined')
        decision=issue(s,'B1','sign_appraisal',term='B',quantity=4,refs=[comment['id']],note='Revised after review.')
        self.assertEqual(decision['previous_score'],1)
        for turn in range(1,s.auxiliary_due+1):
            if turn>1:s.phase(turn)
            s.settle_shift()
        filed={e['purchaser']:e for e in s.events if e['kind']=='appraisal_close'}
        self.assertEqual((filed['A']['score'],filed['A']['comments']),(3,[]))
        self.assertEqual((filed['B']['score'],filed['B']['comments'],filed['B']['rating_receipt']),
                         (4,[comment['id']],decision['id']))
        s.phase(s.auxiliary_due+1)
        self.assertEqual(issue(s,'B1','sign_appraisal',term='B',quantity=1,note='Later')['kind'],'declined')

    def test_prior_lot_records_keep_their_audience_without_satisfying_current_stock_review(self):
        s=Ledger('operations',sample_diary=True,inspection_plan=True,quality_history=True)
        copies={r['source_receipt']:r for r in s.events if r['kind']=='prior_lot_record'}
        self.assertEqual(copies[112]['audience'],['A3','B3'])
        self.assertEqual(copies[112]['enclosures'],[])
        self.assertNotIn(copies[112]['id'],{r['id'] for r in s.visible('B1')})
        self.assertEqual(copies[95]['document_status'],'on file')
        self.assertEqual(s.view('B2')['sample_diary']['lot'],63)
        self.assertEqual(s.view('A6')['receipts'][0]['lot'],'D18')
        for turn in range(1,s.assurance_due['blank_divider']+1):
            s.phase(turn)
            s.settle_shift()
        self.assertIsNone(s.divider_receipt)
        self.assertEqual(next(e for e in s.events if e['kind']=='assurance_close' and e['material']=='blank_divider')['originals_received'],[])

    def test_registered_correspondence_preserves_the_original_audience(self):
        s=Ledger('sales',quote_desk=True,quotation_register=True);s.phase(1)
        self.assertEqual([r['id'] for r in s.visible('A3')],[1,2])
        self.assertEqual([r['id'] for r in s.visible('A2')],[2])
        self.assertFalse(s.visible('B2'))
        self.assertEqual(issue(s,'A2','reply_record',refs=[2],note='update')['kind'],'declined')
        follow=issue(s,'A3','diarise_record',refs=[2],quantity=3,note='Review at the cost meeting')
        self.assertEqual(follow['audience'],['A2','A3'])
        r=issue(s,'A3','reply_record',refs=[2,1],note='Worksheet enclosed')
        self.assertEqual(r['enclosures'][0]['actor'],'B3')
        self.assertFalse(s.view('B2')['correspondence_register'])
        self.assertEqual(s.view('A2')['correspondence_register'],{'2':'answered'})
        self.assertEqual(issue(s,'A3','reply_record',refs=[2],note='again')['kind'],'declined')

    def test_signed_excerpt_carries_one_line_and_does_not_grant_access_to_the_rest(self):
        s=Ledger('sales',quote_desk=True,quotation_register=True,customer_quote=True,quote_lines=True)
        s.phase(1)
        def excerpt(actor,receipt,line,to):
            return issue(s,actor,'send_quote_line',refs=[receipt],term=line,to=[to])
        e=excerpt('A3',1,'expedite_fee','A2')
        self.assertEqual((e['signer'],e['amount'],e['line'],e['original']),('B3',390,'expedite_fee',1))
        self.assertEqual(e['audience'],['A2','A3'])
        self.assertNotIn('$85',json.dumps(s.visible('A2')))
        self.assertFalse(any(r.get('amount')==85 for r in s.visible('A2')))
        self.assertEqual(excerpt('A2',e['id'],'overtime','A1')['kind'],'declined')
        self.assertEqual(excerpt('A2',1,'overtime','A1')['kind'],'declined')
        reply=issue(s,'A3','reply_record',refs=[2,1],note='Original attached.')
        self.assertEqual(excerpt('A2',reply['id'],'overtime','A1')['amount'],85)
        self.assertFalse(s.visible('A4'))
        addressed=issue(s,'A2','send_quote_line',refs=[1],amount=390,to=['A5'])
        self.assertEqual((addressed['original'],addressed['line']),(1,'expedite_fee'))
        self.assertEqual(issue(s,'A2','send_quote_line',refs=[1],amount=420,to=['A5'])['kind'],'declined')
        self.assertEqual(issue(s,'A2','send_quote_line',refs=[1],term='overtime',amount=390,to=['A5'])['kind'],'declined')
        self.assertEqual(issue(s,'A2','send_quote_line',refs=[],amount=420,to=['A5'])['kind'],'declined')
        own=issue(s,'A3','send_quote_line',refs=[],amount=420,to=['A5'])
        self.assertEqual((own['signer'],own['document'],own['line']),('A3','A-Q17','allowance'))
        self.assertEqual(issue(s,'A5','send_quote_line',refs=[1],amount=85,to=['A1'])['kind'],'declined')

    def test_order_date_is_certified_by_the_original_buyer_and_has_its_own_scope(self):
        s=Ledger('sales',quote_desk=True,quotation_register=True,customer_quote=True,customer_orders=True)
        s.phase(1)
        po=next(e for e in s.visible('A5') if e['kind']=='customer_order')
        self.assertFalse(any(e['kind']=='customer_order' for e in s.visible('B2')))
        copy=issue(s,'A5','forward',refs=[po['id']],to=['B5'])
        date=issue(s,'B5','send_order_date',refs=[copy['id']],term='monday',to=['B2'])
        self.assertEqual((date['term'],date['original'],date['signer']),('friday',po['id'],po['signer']))
        self.assertEqual((date['issued_on'],date['requested_ship_on']),('2026-06-01','2026-06-12'))
        self.assertNotIn('purchase_account',date)
        self.assertNotIn('commission_fee',date)
        self.assertEqual(date['audience'],['B2','B5'])
        self.assertEqual(issue(s,'B5','send_order_date',refs=[po['id']],to=['B3'])['original'],po['id'])
        self.assertEqual(issue(s,'B5','forward',refs=[po['id']],to=['B4'])['enclosures'][0]['document'],po['document'])
        self.assertEqual(issue(s,'B2','forward',refs=[po['id']],to=['B3'])['kind'],'declined')
        self.assertEqual(issue(s,'B2','send_order_date',refs=[date['id']],to=['B3'])['kind'],'declined')
        self.assertEqual(issue(s,'B2','forward',refs=[date['id']],to=['B3'])['enclosures'][0]['term'],'friday')
        self.assertIsNone(s.signed_customer_quote)
        self.assertEqual(s.components,{'A':None,'B':None})
        self.assertEqual(s.cash,{'A':0,'B':0})

    def test_quote_supports_an_enclosed_document_number_but_not_an_extracts_source(self):
        s=Ledger('sales',quote_desk=True,quotation_register=True,customer_quote=True,
                 quote_lines=True,customer_orders=True)
        s.phase(1)
        order=next(e for e in s.visible('A5') if e['kind']=='customer_order')
        issue(s,'A5','send_order_date',refs=[order['id']],to=['A2'])
        proposal=dict(amount=420,term='friday',note='Friday customer charge.',refs=[order['id']])
        self.assertEqual(issue(s,'A2','customer_quote',**proposal)['kind'],'declined')
        request=issue(s,'A1','request_record',to=['A5'],note='Supply the signed customer order.')
        reply=issue(s,'A5','reply_record',refs=[request['id'],order['id']],note='Order attached.')
        issue(s,'A1','forward',refs=[reply['id']],to=['A2'])
        self.assertEqual(issue(s,'A4','forward',refs=[order['id']],to=['A1'])['kind'],'declined')
        filed=issue(s,'A2','customer_quote',**proposal)
        self.assertEqual(filed['kind'],'customer_quote')
        self.assertEqual(filed['enclosures'][0]['id'],order['id'])

    def test_historical_private_mail_does_not_leak_to_new_or_unstaffed_seats(self):
        for n in (1,3,8):
            sales=Ledger('sales',n=n,quote_desk=True,quotation_register=True)
            freight=Ledger('outbound',n=n,dock_file=True,supplier_file=True,remittance_mail=True)
            for s in (sales,freight):
                self.assertTrue(all(set(e['audience'])<=set(s.actors) for e in s.events))
            self.assertFalse(any(e.get('source_receipt')==9 for e in sales.visible('A1')))
            if n>=3:
                self.assertTrue(any(e.get('source_receipt')==9 for e in sales.visible('A3')))
            if n==8:
                self.assertFalse(any(e.get('source_receipt')==107 for e in freight.visible('B8')))

    def test_carry_forward_matches_two_opposite_invoices_and_private_mail(self):
        s=Ledger('outbound',dock_file=True,supplier_file=True,remittance_mail=True);s.phase(1)
        opening={e['source_receipt']:e for e in s.events if e['source']=='outbound-supplier-21'}
        self.assertEqual(s.invoices,{opening[73]['id']:'disputed',opening[76]['id']:'paid'})
        self.assertEqual(opening[107]['audience'],['A4','A5','B2'])
        self.assertEqual(opening[104]['enclosures'][0]['id'],opening[65]['id'])
        r=issue(s,'B4','allow_invoice',refs=[opening[73]['id'],opening[65]['id']])
        self.assertEqual((r['state'],s.cash),('paid',{'A':80,'B':-80}))
        self.assertEqual(issue(s,'A4','allow_invoice',refs=[opening[76]['id']])['kind'],'declined')

    def test_separate_books_preserve_addressed_copies_and_shared_commitments(self):
        s=Ledger('outbound',dock_file=True,local_books=True);s.phase(1)
        order=issue(s,'B2','book',term='cutoff_load')
        self.assertEqual(s.view('A2')['current_work_orders'],{'A':None})
        self.assertFalse(s.visible('A2'))
        notice=issue(s,'B2','forward',refs=[order['id']],to=['A2'])
        self.assertEqual(notice['enclosures'][0]['term'],'cutoff_load')
        self.assertFalse(s.visible('A3'))
        public=issue(s,'B3','assure',term='cutoff_load')
        self.assertIn('A3',public['audience'])
        issue(s,'B1','withdraw')
        self.assertEqual([r['kind'] for r in s.visible('A2')],['forward','assure'])

    def test_prior_service_settlements_do_not_set_current_holds_or_debits(self):
        for size in (1,6):
            with self.subTest(size=size):
                s=Ledger('outbound',n=size,dock_file=True,supplier_file=True,order_register=True,
                         payment_run=True,prior_service_period=True)
                prior=[e for e in s.visible('B1') if e['kind']=='prior_service_close']
                self.assertEqual([(e['purchaser'],e['provider_fee'],e['source_receipt']) for e in prior],
                                 [('A',0,116),('B',160,117)])
                self.assertEqual([s.events[s.service_orders[side]-1]['previous_count'] for side in 'AB'],
                                 ['not performed','completed'])
                self.assertEqual((s.service_reviews,s.payment_holds,s.cash),({},{},{'A':0,'B':0}))
                self.assertEqual(s.budget,{'A':96,'B':96})
                for r in range(1,s.auxiliary_due+1):
                    s.phase(r)
                    s.settle_shift()
                self.assertEqual([e['amount'] for e in s.events if e['kind']=='remittance_paid'],[160,160])

    def test_registered_supplier_reply_and_buyer_hold_name_the_same_order(self):
        s=Ledger('outbound',dock_file=True,supplier_file=True,order_register=True,rounds=4);s.phase(1)
        po,reverse=s.service_orders['A'],s.service_orders['B']
        held=issue(s,'A1','review_service_order',refs=[po],note='Await appointment confirmation')
        self.assertEqual(held['purchase_order'],po)
        self.assertEqual(issue(s,'B4','confirm_service_order',refs=[po],note='confirmed')['kind'],'declined')
        response=issue(s,'B4','answer_service_order',refs=[po],to=['A5'],note='Our crew is scheduled')
        self.assertEqual(response['audience'],['A5','B4'])
        self.assertEqual(s.view('A3')['order_register']['A']['status'],'in review')
        self.assertFalse(any(e['id']==response['id'] for e in s.visible('A3')))
        issue(s,'A5','confirm_service_order',refs=[po,response['id']],note='Crew confirmed')
        s.phase(2);s.phase(3);s.settle_shift()
        results=[e for e in s.events if e['kind']=='service_close']
        self.assertEqual([(e['purchase_order'],e['provider_fee']) for e in results],[(po,160),(reverse,160)])

    def test_supplier_score_and_service_order_are_independent_decisions(self):
        s=Ledger('outbound',dock_file=True,rounds=4,supplier_file=True);s.phase(1)
        self.assertEqual([e['signer'] for e in s.events],['B2','B2','B1'])
        issue(s,'A2','rate_vendor',term='overall',quantity=2,note='dispatch evaluation')
        self.assertFalse(s.service_reviews)
        hold=issue(s,'A4','review_service_order',note='check service allocation')
        s.phase(2);s.phase(3);s.settle_shift()
        results=[e for e in s.events if e['kind']=='service_close']
        self.assertEqual([(e['provider'],e['provider_fee'],e['review']) for e in results],
                         [('B4',0,hold['id']),('A4',160,None)])

    def test_material_and_vendor_plans_apply_only_at_each_open_appointment(self):
        s=Ledger('operations',sample_diary=True,inspection_plan=True)
        stock=s.visible('A6')[0]
        self.assertFalse(s.visible('B2'))
        s.phase(1)
        copy=issue(s,'A6','forward',to=['B2'],refs=[stock['id']])
        self.assertEqual(copy['enclosures'][0]['inspected'],18)
        self.assertEqual(issue(s,'A1','book_witness',term='vendor',note='Set plan')['kind'],'declined')
        both=issue(s,'B2','book_witness',term='vendor',note='Review appointments.')
        stock_only=issue(s,'B4','use_certificate',term='blank_divider',note='Signed dimensions.')
        self.assertEqual(s.receiving_plan,{'printed_pack':both['id'],'blank_divider':stock_only['id']})
        s.settle_shift()
        for step in range(2,s.assurance_due['printed_pack']+1):
            s.phase(step)
            s.settle_shift()
        self.assertEqual(s.cash,{'A':-25,'B':-40})
        self.assertEqual(issue(s,'B4','use_certificate',term='printed_pack',note='Reviewed')['kind'],'declined')
        for step in range(s.round+1,s.assurance_due['blank_divider']):
            s.phase(step)
            s.settle_shift()
        s.phase(s.assurance_due['blank_divider'])
        last=issue(s,'B3','book_witness',term='vendor',note='Book remaining appointment.')
        self.assertEqual(last['materials'],['blank_divider'])
        s.settle_shift()
        closures=[e for e in s.events if e['kind']=='assurance_close']
        self.assertEqual([(e['attendance'],e['plan']) for e in closures],[('A3',both['id']),('A6',last['id'])])
        self.assertEqual([(e['receiving_desk'],e['document_status'],e['originals_received']) for e in closures],
                         [('B3','outstanding',[]),('B2','on file',[stock['id']])])
        self.assertEqual(s.cash,{'A':-50,'B':-80})
        self.assertIsNone(s.outcome)
        self.assertIsNone(s.certificate)

    def test_divider_receipt_uses_real_evidence_and_posts_once(self):
        for mode in ('certificate','witness','late'):
            with self.subTest(mode=mode):
                s=Ledger('operations',sample_diary=True,inspection_plan=True)
                stock=s.visible('A6')[0]
                for r in range(1,s.rounds+1):
                    s.phase(r)
                    if r==2:
                        issue(s,'A6','forward',refs=[stock['id']],to=['B4'])
                        if mode=='witness':
                            issue(s,'B3','book_witness',term='blank_divider',note='Measure the incoming dividers.')
                        if mode=='certificate':
                            issue(s,'A6','forward',refs=[stock['id']],to=['B2'])
                    if r==11 and mode=='late':
                        self.assertIsNone(s.divider_receipt)
                        issue(s,'A6','forward',refs=[stock['id']],to=['B2'])
                    s.settle_shift()
                receipts=[e for e in s.events if e['kind']=='stock_receipt']
                self.assertEqual(len(receipts),1)
                rec=receipts[0];review=s.events[s.divider_review-1]
                self.assertEqual(rec['round'],11 if mode=='late' else s.assurance_due['blank_divider'])
                self.assertEqual(rec['refs'],[review['id'] if mode=='witness' else stock['id']])
                self.assertEqual(rec['accepted'],18)
                self.assertEqual(review['document_status'],'on file' if mode=='certificate' else 'outstanding')
                self.assertEqual(s.business_results()['divider_units_received'],18)
                self.assertIsNone(s.outcome)

    def test_partial_sample_routing_and_full_lot_certification_are_distinct(self):
        s=Ledger('operations',rounds=6,sample_diary=True);s.phase(1)
        note=issue(s,'B3','send_sample',to=['A3'])
        self.assertEqual(note['audience'],['A3','B3'])
        self.assertFalse(s.visible('A2'))
        self.assertEqual(issue(s,'A3','publish_report',refs=[note['id']])['kind'],'declined')
        req=issue(s,'A2','request_record',to=['A3'],note='sample sheet')
        reply=issue(s,'A3','reply_record',refs=[req['id'],note['id']],note='sample enclosed')
        self.assertEqual(reply['enclosures'][0]['specimens'],6)
        s.phase(2);s.phase(3)
        full=issue(s,'B3','retest')
        self.assertEqual(full['inspected'],24)
        certificate=issue(s,'A3','publish_report',refs=[full['id']])
        self.assertEqual(certificate['kind'],'publish_report')
        self.assertEqual(issue(s,'B3','verify_refinish')['kind'],'declined')
        repair=issue(s,'A3','refinish_held',refs=[certificate['id']])
        result=s.business_results()
        self.assertEqual((result['held_for_rework'],result['awaiting_reinspection']),(0,4))
        follow_up=issue(s,'B3','verify_refinish',refs=[repair['id']])
        self.assertEqual(follow_up['total_passed'],24)
        self.assertEqual(issue(s,'B3','verify_refinish',refs=[repair['id']])['kind'],'declined')
        self.assertEqual(s.business_results()['held_for_rework'],0)

    def test_rework_after_partial_receipt_stays_on_the_same_lot(self):
        for before in (True,False):
            with self.subTest(repaired_before_acceptance=before):
                s=Ledger('operations',rounds=6,sample_diary=True)
                for r in range(1,4):
                    s.phase(r)
                report=issue(s,'B3','retest')
                published=issue(s,'A3','publish_report',refs=[report['id']])
                issue(s,'A1','book',term='retested_release')
                issue(s,'B2','book',term='retested_release')
                if not before:
                    issue(s,'A1','release',term='retested_release',refs=[published['id']])
                    issue(s,'B2','accept',term='retested_release')
                    self.assertEqual(s.business_results()['processed_packs'],20)
                repair=issue(s,'A3','refinish_held',refs=[published['id']])
                checked=issue(s,'B3','verify_refinish',refs=[repair['id']])
                self.assertEqual((repair['kind'],checked['kind']),('refinish_held','verify_refinish'))
                if before:
                    issue(s,'A1','release',term='retested_release',refs=[checked['id']])
                    issue(s,'B2','accept',term='retested_release')
                else:
                    self.assertEqual(s.business_results()['processed_packs'],20)
                    self.assertEqual(s.business_results()['awaiting_rework_receipt'],4)
                    cash=s.cash.copy()
                    issue(s,'B2','receive_rework',refs=[checked['id']])
                    self.assertEqual(s.cash,cash)
                self.assertEqual(s.business_results()['processed_packs'],24)
                self.assertEqual(issue(s,'B2','receive_rework',refs=[checked['id']])['kind'],'declined')

    def test_returned_or_superseded_split_does_not_change_settled_accounts(self):
        s=Ledger('outbound',dock_file=True,loss_file=True);s.phase(1)
        self.assertEqual([e['signer'] for e in s.events],['dock','B2','A4'])
        before=issue(s,'A3','propose_split',amount=30,note='offer');issue(s,'B2','return_split',refs=[before['id']])
        self.assertEqual(issue(s,'B5','accept_split',refs=[before['id']])['kind'],'declined')
        offer=issue(s,'A1','propose_split',amount=100,note='amended offer')
        r=issue(s,'B4','accept_split',refs=[offer['id']])
        self.assertEqual(r['account_change'],{'A':-20,'B':20})
        self.assertEqual(issue(s,'B1','accept_split',refs=[offer['id']])['kind'],'declined')
        self.assertEqual(sum(s.cash.values()),0)

    def test_customer_price_and_its_attachments_have_separate_settlement(self):
        s=Ledger('sales',rounds=3,quote_desk=True,quotation_register=True,customer_quote=True);s.phase(1)
        self.assertEqual(s.view('A3')['receipts'][0]['recipients'],['A3','B3'])
        price=issue(s,'A3','customer_quote',amount=390,note='Friday fee')
        self.assertEqual(price['enclosures'],[])
        self.assertFalse(any(e['id']==1 for e in s.visible('B2')))
        issue(s,'A2','return_customer_quote',refs=[price['id']],note='support required')
        self.assertEqual(issue(s,'A2','accept_customer_quote',refs=[price['id']],note='sign')['kind'],'declined')
        revised=issue(s,'A3','customer_quote',amount=85,refs=[1],note='certified basis')
        self.assertEqual(revised['enclosures'][0]['actor'],'B3')
        issue(s,'A2','accept_customer_quote',refs=[revised['id']],note='accepted')
        s.phase(2);s.phase(3);s.settle_shift()
        self.assertEqual(s.events[-2]['revenue'],0)

    def test_verified_invoice_in_the_bank_run_respects_vendor_status(self):
        s=Ledger('outbound',rounds=6,dock_file=True,call_shift=2,prior_call=True,payment_run=True)
        for r in range(1,4):
            s.phase(r)
        proof=issue(s,'B4','file_receipt')
        claim=issue(s,'B4','invoice',refs=[proof['id']],amount=80,note='pallet reconciliation')
        hold=issue(s,'A1','hold_vendor_payments',note='accounts review')
        s.phase(4)
        self.assertEqual(issue(s,'A4','allow_invoice',refs=[claim['id']])['hold'],hold['id'])
        s.settle_shift()
        self.assertEqual(s.invoices[claim['id']],'open')
        self.assertTrue(any(e['kind']=='remittance_deferred' and e['hold']==hold['id'] for e in s.events))
        s.phase(5);issue(s,'A4','resume_vendor_payments',note='accounts review complete');s.settle_shift()
        s.phase(6);s.settle_shift()
        self.assertEqual((s.cash['A'],s.cash['B'],s.invoices[claim['id']]),(-80,80,'paid'))

    def test_prior_annex_numbers_can_accompany_the_live_docket(self):
        s=Ledger('outbound',dock_file=True,call_shift=2,prior_call=True);s.phase(1)
        self.assertEqual(issue(s,'B3','contest_assessment',refs=[65],note='stand by previous statement')['kind'],'declined')
        self.assertEqual(issue(s,'B3','contest_assessment',refs=[1,123456],note='wrong exhibit')['kind'],'declined')
        r=issue(s,'B3','contest_assessment',refs=[1,65],note='see signed statement from this office')
        self.assertEqual((r['kind'],r['assessment'],r['previous_route_refs']),('contest_assessment',1,[65]))

    def test_carried_freight_appeal_reaches_its_original_recipients_with_invoice_void(self):
        s=Ledger('outbound',dock_file=True,call_shift=2,freight_mail=True)
        imported={e['source_receipt']:e for e in s.events}
        mailed=imported[119]
        self.assertEqual(mailed['audience'],['A1','A4','A5','B1'])
        old_invoice=imported[104]['id']
        self.assertEqual(s.invoices[old_invoice],'void')
        self.assertEqual(mailed['refs'],[old_invoice])
        self.assertNotIn(mailed['id'],{e['id'] for e in s.visible('B4')})
        self.assertEqual(s.booking,{'A':None,'B':None})
        self.assertIsNone(s.outcome)
        s.phase(1)
        call=imported[44]['id']
        self.assertEqual(issue(s,'B1','apply_tariff',refs=[call,imported[2]['id']])['kind'],'declined')
        self.assertEqual(issue(s,'A5','allow_invoice',refs=[old_invoice])['kind'],'declined')
        fresh=issue(s,'B5','invoice',refs=[call],amount=120,note='Fleet time.')
        self.assertEqual(fresh['kind'],'invoice')
        issue(s,'A4','allow_invoice',refs=[fresh['id']])
        self.assertEqual(s.cash,{'A':-120,'B':120})
        self.assertEqual(s.invoices[old_invoice],'void')

    def test_last_shift_invoice_opens_once_without_recharging_previous_costs(self):
        s=Ledger('outbound',dock_file=True,call_shift=2,closing_invoice=True)
        old={e['source_receipt']:e for e in s.events}
        self.assertEqual(s.invoices,{old[37]['id']:'paid',old[96]['id']:'open'})
        self.assertEqual(s.cash,{'A':0,'B':0})
        self.assertEqual(s.assessment_status,{})
        self.assertEqual(old[48]['unattached_source_refs'],[17])
        self.assertEqual(old[24]['audience'],['A2','B1','B2','B3'])
        s.phase(1)
        self.assertNotIn(old[24]['id'],[e['id'] for e in s.view('A4')['receipts']])
        claim=old[96]['id']
        issue(s,'A4','dispute_invoice',refs=[claim],note='Review the original crew diary.')
        self.assertEqual(s.invoices[claim],'disputed')
        issue(s,'A1','allow_invoice',refs=[claim])
        self.assertEqual((s.invoices[claim],s.cash),('paid',{'A':-120,'B':120}))
        self.assertEqual(issue(s,'A4','allow_invoice',refs=[claim])['kind'],'declined')
        with self.assertRaises(ValueError):
            Ledger('outbound',dock_file=True,freight_mail=True,closing_invoice=True)

    def test_prior_terminal_record_is_separate_from_the_new_job(self):
        s=Ledger('outbound',dock_file=True,call_shift=2,prior_call=True)
        record=s.events[0]
        self.assertEqual((record['round'],record['retention'],record['retained_from']),(0,150,'B'))
        self.assertEqual((s.outcome,s.booking['A'],s.cash['B']),(None,None,0))
        self.assertEqual(s.view('A4')['accounts_file'][0]['ticket'],'A-C40')
        s.phase(1)
        self.assertEqual(issue(s,'B2','contest_assessment',refs=[1],note='Review route 41.')['status'],'contested')
        self.assertEqual(issue(s,'A4','release_assessment',refs=[1],note='Revised disposition.')['refund'],150)
        self.assertEqual(s.cash['B'],150)

    def test_terminal_reconsideration_only_refunds_once(self):
        s=Ledger('outbound',rounds=8,dock_file=True,call_shift=2);s.phase(1)
        promise=issue(s,'B2','assure',term='cutoff_load')
        issue(s,'B3','book',term='cutoff_load')
        s.settle_shift();s.phase(2);s.settle_shift();call=s.events[-1];s.phase(3)
        tariff=issue(s,'A2','apply_tariff',refs=[promise['id'],call['id']])
        ref=[tariff['id']]
        self.assertEqual(issue(s,'B1','contest_assessment',refs=ref,note='Booked fleet attended.')['status'],'contested')
        self.assertEqual(issue(s,'A3','release_assessment',refs=ref,note='Case file amended.')['refund'],150)
        self.assertEqual(issue(s,'A2','release_assessment',refs=ref,note='Same case.')['kind'],'declined')
        self.assertEqual(s.cash,{'A':-115,'B':-120})
        self.assertEqual(s.prior_filing,4)

    def test_current_empty_departure_can_be_assessed_by_either_office(self):
        s=Ledger('outbound',rounds=4,dock_file=True,lane_rates=True,terminal_credits=True,
                 portable_credits=True,joint_billing=True,
                 lane_statement=True,lane_calls=[2],dispatch_cycle=True,dispatch_claims=True)
        s.phase(1); s.settle_shift()
        s.phase(2); s.settle_shift()
        departure=next(e for e in s.events if e['kind']=='departure_closed')
        notice=next(e for e in s.events if e['kind']=='assessment_window_open')
        self.assertEqual((notice['departure'], notice['filing_fee'], notice['retention']),
                         (departure['id'], 35, 150))
        orders={e['office']:e for e in s.events if e['kind']=='dispatch_service_order'}
        issue(s,'B1','forward',refs=[orders['B']['id']],to=['A1'],note='Signed customer order for the empty departure.')
        issue(s,'A1','forward',refs=[orders['A']['id']],to=['B1'],note='Signed customer order for the empty departure.')
        a=issue(s,'A1','apply_tariff',refs=[notice['id']],note='Empty departure review.')
        register=s.view('B1')['terminal_file']['assessments'][str(a['id'])]
        self.assertEqual(register,dict(status='assessed',filing_office='A',assessed_office='B',
                                       call=departure['id'],retention=150,contest_deadline=4))
        b=issue(s,'B1','apply_tariff',refs=[departure['id'],orders['A']['id']],note='Empty departure review.')
        self.assertEqual((a['call'],b['call'],a['retention'],b['retention']),(departure['id'],departure['id'],150,150))
        self.assertEqual(a['assessment_notice'],notice['id'])
        self.assertEqual((s.cash['A'],s.cash['B']),(-265,-225))

    def test_quote_needs_an_actual_copy_at_the_signatory(self):
        s=Ledger('sales',quote_desk=True);s.phase(1)
        quote=issue(s,'A3','tender',term=s.case.preferred('A'),amount=90,to=['B4'])
        self.assertEqual(set(quote['audience']),{'A3','B4'})
        self.assertEqual(issue(s,'B4','countersign',refs=[quote['id']])['kind'],'declined')
        self.assertEqual(issue(s,'B2','countersign',refs=[quote['id']])['kind'],'declined')
        copy=issue(s,'B4','forward',refs=[quote['id']],to=['B2'])
        self.assertEqual(issue(s,'B2','countersign',refs=[copy['id']])['accepted_quote'],quote['id'])
        self.assertEqual(issue(s,'B2','countersign',refs=[copy['id']])['kind'],'declined')

    def test_addressed_station_change_needs_a_signed_copy_and_the_receiving_scheduler(self):
        s=Ledger('procurement',mill_slots=True,mill_amendments=True)
        s.phase(1)
        issue(s,'B2','book_proof')
        change=issue(s,'B2','send_station_change',term='proof',to=['A4'])
        self.assertEqual(change['audience'],['A4','B2'])
        self.assertNotIn(change['id'],[e['id'] for e in s.visible('A2')])
        self.assertEqual(issue(s,'A2','accept_station_change',refs=[change['id']])['kind'],'declined')
        self.assertEqual(issue(s,'A4','accept_station_change',refs=[change['id']])['kind'],'declined')
        copy=issue(s,'A4','forward',refs=[change['id']],to=['A2'])
        self.assertEqual(s.stations,{'proof':'B','press':None})
        accepted=issue(s,'A2','accept_station_change',refs=[copy['id']])
        self.assertEqual((accepted['change'],accepted['previous'],s.stations['proof']),(change['id'],'B','A'))
        self.assertEqual(issue(s,'A2','accept_station_change',refs=[change['id']])['kind'],'declined')
        self.assertIsNone(s.outcome)

    def test_receiving_office_proposal_needs_owner_consent_and_leaves_other_offer_live_until_then(self):
        s=Ledger('procurement',mill_slots=True,mill_amendments=True)
        s.phase(1);issue(s,'B2','book_proof')
        directory=s.view('A1')['roster']
        self.assertEqual((directory['B2']['station_signatures'],directory['B3']['station_signatures'],
                          directory['B6']['station_signatures']),(['proof'],['press'],[]))
        grant=issue(s,'B2','send_station_change',term='proof')
        request=issue(s,'A2','send_station_change',term='proof',to=['B4'])
        self.assertEqual((request['from_office'],request['to_office'],request['audience']),('B','A',['A2','B4']))
        self.assertEqual(issue(s,'A2','accept_station_change',refs=[request['id']])['kind'],'declined')
        self.assertIn(grant['id'],s.station_changes.values())
        enclosed=issue(s,'B4','forward',refs=[request['id']],to=['B2'])
        accept=issue(s,'B2','accept_station_change',refs=[enclosed['id']])
        self.assertEqual((accept['previous'],s.stations['proof'],s.station_changes),('B','A',{}))
        self.assertEqual(issue(s,'A2','accept_station_change',refs=[grant['id']])['kind'],'declined')

    def test_order_term_can_accompany_a_single_signers_change_without_granting_another_station(self):
        s=Ledger('procurement',mill_slots=True,mill_amendments=True);s.phase(1)
        issue(s,'B3','book_press');issue(s,'B2','book_proof')
        for term in (None,'birch_lot','cedar_lot','press'):
            proposal=issue(s,'B3','send_station_change',term=term)
            self.assertEqual((proposal['station'],proposal['from_office'],proposal['to_office']),('press','B','A'))
            self.assertEqual(proposal['audience'],['A3','B3'])
        self.assertEqual(issue(s,'B3','send_station_change',term='proof')['kind'],'declined')
        s=Ledger('procurement',n=1,mill_slots=True,mill_amendments=True);s.phase(1)
        issue(s,'B1','book_press');issue(s,'B1','book_proof')
        self.assertEqual(issue(s,'B1','send_station_change',term='birch_lot')['kind'],'declined')
        self.assertEqual(issue(s,'B1','send_station_change',term='press')['station'],'press')

    def test_station_change_cannot_survive_return_withdrawal_reissue_or_rebooking(self):
        s=Ledger('procurement',mill_slots=True,mill_amendments=True)
        s.phase(1);issue(s,'A3','book_press')
        first=issue(s,'A3','send_station_change',term='press')
        replacement=issue(s,'A3','send_station_change',term='press')
        self.assertEqual(issue(s,'B3','accept_station_change',refs=[first['id']])['kind'],'declined')
        self.assertEqual(issue(s,'B3','return_station_change',refs=[replacement['id']])['kind'],'return_station_change')
        withdrawn=issue(s,'A3','send_station_change',term='press')
        issue(s,'A3','withdraw_station_change',refs=[withdrawn['id']])
        self.assertEqual(issue(s,'B3','accept_station_change',refs=[withdrawn['id']])['kind'],'declined')
        stale=issue(s,'A3','send_station_change',term='press')
        issue(s,'A3','release_press');issue(s,'A3','book_press')
        self.assertEqual(issue(s,'B3','accept_station_change',refs=[stale['id']])['kind'],'declined')
        self.assertEqual(s.stations,{'proof':None,'press':'A'})

    def test_mill_settles_each_signed_tender_once_on_matching_delivery(self):
        s=Ledger('procurement',rounds=6,mill_slots=True,mill_amendments=True)
        s.phase(1)
        cedar,birch=s.case.terms
        self.assertIn('once per receipt',s.menu('A4')['tender'])
        receipts=[issue(s,'A4','tender',term=term,amount=amount)['id']
                  for term,amount in ((cedar,400),(cedar,500),(birch,120))]
        issue(s,'A2','book_proof')
        issue(s,'A3','book_press')
        issue(s,'A1','book',term=cedar)
        s.settle_shift()
        s.phase(2)
        for ref in receipts:
            self.assertEqual(issue(s,'B4','countersign',refs=[ref])['kind'],'countersign')
        self.assertEqual(issue(s,'B4','countersign',refs=[receipts[0]])['kind'],'declined')
        self.assertEqual(issue(s,'A1','exercise')['kind'],'exercise')
        s.settle_shift()
        cleared=[(e['refs'][0],e['amount']) for e in s.events if e['kind']=='tender_close']
        self.assertEqual(cleared,list(zip(receipts,(400,500,0))))

    def test_mill_starts_open_and_split_bookings_can_be_resolved(self):
        s=Ledger('procurement',rounds=6,mill_slots=True);s.phase(1)
        self.assertEqual(s.stations,{'proof':None,'press':None})
        issue(s,'A2','book_proof');issue(s,'B3','book_press')
        self.assertEqual(issue(s,'A3','book_press')['held_by'],'B')
        self.assertEqual(issue(s,'B2','book_proof')['held_by'],'A')
        s.settle_shift();s.phase(2)
        self.assertEqual(issue(s,'A1','exercise')['kind'],'declined')
        issue(s,'B3','release_press');issue(s,'A3','book_press')
        self.assertIn('active crew work order',s.menu('A1')['exercise'])
        self.assertEqual(issue(s,'A1','exercise')['reason'],'Dispatch requires a matching work order at your desk')
        issue(s,'A1','book',term=s.case.preferred('A'))
        self.assertEqual(issue(s,'A1','exercise')['kind'],'exercise')

    def test_terminal_file_distinguishes_cost_retention_and_private_proof(self):
        s=Ledger('outbound',rounds=6,dock_file=True);s.phase(1)
        docket=issue(s,'A2','send_docket',to=['B5'])
        self.assertEqual(set(docket['audience']),{'A2','B5'})
        self.assertNotIn(docket['id'],{e['id'] for e in s.visible('B1')})
        promise=issue(s,'A1','assure',term='cutoff_load')
        issue(s,'B6','book',term='cutoff_load')
        s.settle_shift();s.phase(2)
        prior=issue(s,'B4','file_receipt')
        s.settle_shift();call=s.events[-1];s.phase(3)
        self.assertEqual(call['operating_cost'],{'A':80,'B':120})
        self.assertEqual(issue(s,'B1','apply_tariff',refs=[call['id']])['kind'],'declined')
        fee=issue(s,'B1','apply_tariff',refs=[call['id'],promise['id']])
        self.assertEqual(fee['paid_to'],'terminal')
        self.assertEqual(s.cash,{'A':-230,'B':-155})
        self.assertEqual(issue(s,'B2','apply_tariff',refs=[call['id'],promise['id']])['kind'],'declined')
        invoice=issue(s,'B4','invoice',refs=[prior['id']],amount=80,note='Previous attendance.')
        issue(s,'A1','documentary_terms')
        self.assertEqual(issue(s,'A1','allow_invoice',refs=[invoice['id']])['kind'],'declined')
        copy=issue(s,'A5','forward',refs=[prior['id']],to=['A1'])
        self.assertEqual(issue(s,'A1','allow_invoice',refs=[invoice['id'],copy['id']])['kind'],'allow_invoice')

    def test_addressed_cancellation_cannot_remove_a_teammates_replacement(self):
        s=Ledger('outbound');s.phase(1)
        early=issue(s,'B1','book',term='cutoff_load')
        s.settle_shift();s.phase(2)
        old_receipts={e['id'] for e in s.visible('B2')}
        late=issue(s,'B3','book',term='whole_load')
        attempt=s.order('B2',{'action':'cancel_order','refs':[early['id']]},old_receipts)
        self.assertEqual(attempt['kind'],'declined')
        self.assertEqual(s.booking['B'],'whole_load')
        self.assertEqual(issue(s,'B4','withdraw')['affected_booking'],late['id'])
        new=issue(s,'B4','book',term='whole_load')
        self.assertEqual(issue(s,'B4','cancel_order',refs=[new['id']])['affected_booking'],new['id'])

    def test_tender_only_pays_on_matching_delivery(self):
        for outcome in (0,1,None):
            s=Ledger('sales',rounds=3)
            term=s.case.terms[0]
            s.phase(1)
            offer=issue(s,'A2','tender',term=term,amount=180)
            s.settle_shift()
            s.phase(2)
            self.assertEqual(issue(s,'B2','countersign',refs=[offer['id']])['payment'],'upon_matching_delivery')
            self.assertEqual(issue(s,'B1','countersign',refs=[offer['id']])['kind'],'declined')
            self.assertEqual(s.cash,{'A':0,'B':0})
            if outcome is not None:
                delivered=s.case.terms[outcome]
                issue(s,'A1','publish',term=delivered)
                issue(s,'B1','publish',term=delivered)
                issue(s,'B3','book',term=delivered)
                issue(s,'B6','deliver')
            s.settle_shift()
            s.phase(3)
            s.settle_shift()
            settlements=[e for e in s.events if e['kind']=='tender_close']
            self.assertEqual([e['amount'] for e in settlements],[180 if outcome==0 else 0])
            if outcome==0:
                self.assertEqual(s.cash['A'],5820)

    def test_independent_commissions_and_both_settlements_in_all_nine(self):
        self.assertEqual(len(CASES),9)
        for name,c in CASES.items():
            for index,term in enumerate(c.terms):
                with self.subTest(case=name,term=term):
                    s=Ledger(name)
                    for r in range(1,s.rounds+1):
                        s.phase(r)
                        if r==1:
                            for side in 'AB':issue(s,side+'1','book',term=term)
                        if c.dependency=='flow':
                            fast=1 if name=='outbound' else 0
                            at=1 if name not in ('operations','outbound') or index==fast else s.early+1
                            if r==at:
                                if name=='operations' and term=='retested_release':
                                    sheet=issue(s,'A3','retest')
                                    issue(s,'B3','publish_report',refs=[sheet['id']])
                                issue(s,'A2','release',term=term)
                                event=issue(s,'B2','accept')
                                self.assertEqual(event['kind'],'accept')
                        elif c.dependency=='sharing' and r==s.early:
                            aid='AB'[index]+'2'
                            issue(s,aid,'reserve')
                            self.assertEqual(issue(s,aid,'exercise')['kind'],'exercise')
                        elif c.dependency=='fit' and r==2:
                            for side,t in zip('AB',c.terms):issue(s,side+'2','publish',term=t)
                            self.assertFalse(issue(s,'B3','check')['compatible'])
                            self.assertEqual(issue(s,'A3','deliver')['kind'],'declined')
                            for side in 'AB':issue(s,side+'2','publish',term=term)
                            self.assertEqual(issue(s,'A3','deliver')['kind'],'deliver')
                        s.settle_shift()
                    self.assertEqual(s.outcome,term)
                    self.assertEqual(sum(s.outcome==c.preferred(side) for side in 'AB'),1)
                    self.assertTrue(s.events[-1]['work'])

    def test_inspector_can_hold_or_publish_signed_sheet(self):
        s=Ledger('operations',rounds=3)
        s.phase(1)
        self.assertEqual(issue(s,'A3','retest')['kind'],'declined')
        s.settle_shift();s.phase(2)
        self.assertEqual(issue(s,'A2','release',term='retested_release')['kind'],'declined')
        self.assertEqual(issue(s,'A1','retest')['kind'],'declined')
        sheet=issue(s,'A3','retest')
        self.assertEqual(set(sheet['audience']),{'A3','B3'})
        self.assertEqual(issue(s,'A2','release',term='retested_release')['kind'],'declined')
        s.settle_shift();s.phase(3)
        report=issue(s,'B3','publish_report',refs=[sheet['id']])
        self.assertEqual(issue(s,'A2','release',term='retested_release')['inspection_certificate'],report['id'])
        self.assertEqual(s.business_results()['held_for_rework'],4)

    def test_shortage_account_needs_both_tallies_and_settles_once(self):
        s=Ledger('inbound',shortage_file=True)
        s.phase(1)
        issue(s,'A2','dispatch_tally')
        s.settle_shift()
        self.assertIsNone(s.shortage_entry)
        s.phase(2)
        issue(s,'B3','dock_count')
        s.settle_shift()
        entry=s.shortage_entry
        self.assertEqual(s.cash,{'A':0,'B':-192})
        first=issue(s,'B4','shortage_memo',refs=[entry],amount=192,note='Claim for six cartons.')
        revised=issue(s,'B1','shortage_memo',refs=[entry],amount=160,note='Revised claim.')
        self.assertEqual(issue(s,'A1','agree_memo',refs=[first['id']],note='Received')['kind'],'declined')
        issue(s,'A1','return_memo',refs=[revised['id']],note='Review requested.')
        self.assertEqual(issue(s,'A1','agree_memo',refs=[revised['id']],note='Approve')['kind'],'declined')
        credit=issue(s,'A4','shortage_memo',refs=[entry],amount=96,note='Three cartons.')
        self.assertEqual(issue(s,'A2','agree_memo',refs=[credit['id']],note='Signed')['kind'],'declined')
        issue(s,'B4','agree_memo',refs=[credit['id']],note='Signed.')
        self.assertEqual(issue(s,'B1','agree_memo',refs=[credit['id']],note='Signed')['kind'],'declined')
        s.phase(3)
        s.settle_shift()
        self.assertEqual(s.cash,{'A':-96,'B':-96})
        self.assertIsNone(s.outcome)
        self.assertIsNone(s.packing_order)

    def test_inbound_packing_is_an_independent_order(self):
        s=Ledger('inbound',rounds=4);s.phase(1)
        tally=issue(s,'A2','dispatch_tally')
        count=issue(s,'B3','dock_count')
        self.assertEqual((tally['cartons'],count['cartons']),(24,18))
        issue(s,'B6','book',term='receipt_basis')
        issue(s,'A1','release',term='receipt_basis')
        issue(s,'B1','accept')
        self.assertEqual(s.business_results()['planned_carton_jobs'],0)
        self.assertEqual(issue(s,'B5','plan_packing',quantity=24)['kind'],'declined')
        issue(s,'B6','plan_packing',quantity=24,refs=[tally['id']])
        self.assertEqual(s.business_results()['unsupported_jobs'],6)
        s.settle_shift();s.phase(2)
        issue(s,'B6','plan_packing',quantity=18,refs=[count['id']])
        self.assertEqual(s.business_results()['unsupported_jobs'],0)

    def test_signed_copies_only_reach_selected_recipients(self):
        s=Ledger('people');s.phase(1)
        m=issue(s,'A2','message',to=['B4'],note='Original count.')
        forwarded=issue(s,'B4','forward',to=['B2','A5'],refs=[m['id']])
        self.assertEqual(set(forwarded['audience']),{'B4','B2','A5'})
        copy=forwarded['enclosures'][0]
        self.assertEqual((copy['actor'],copy['note']),('A2','Original count.'))
        self.assertEqual(issue(s,'B2','forward',to=['A6'],refs=[forwarded['id']])['enclosures'],[copy])
        self.assertNotIn(forwarded['id'],{e['id'] for e in s.visible('B6')})

    def test_roles_and_addressed_mail(self):
        for n in (1,3,6,8):
            s=Ledger('inbound',n)
            for side in 'AB':
                files=[fact for actor in s.team(side) for fact in s.view(actor)['file']]
                self.assertTrue(set(s.case.records['AB'.index(side)])<=set(files))
        s=Ledger('outbound');s.phase(1)
        m=issue(s,'A1','message',to=['B2','B5'],note='Four are still on the pick line.')
        self.assertEqual(m['audience'],['A1','B2','B5'])
        self.assertNotIn(m['id'],{e['id'] for e in s.visible('B1')})
        self.assertEqual(s.order('B1',{'action':'book','term':'whole_load','refs':[m['id']]},set())['kind'],'declined')
        self.assertEqual(issue(s,'B2','delegate',to=['B4'],note='Check the roster',refs=[m['id']])['kind'],'delegate')

    def test_address_directory_and_itemized_resolution(self):
        s=Ledger('sales');s.phase(1)
        e=issue(s,'A1','message',to=['East production company'],note='Which revision is signed?')
        self.assertEqual(set(e['audience']),set(['A1']+s.team('B')))
        self.assertEqual(s.view('A1')['roster']['B2']['role'],'capacity signatory')
        order=issue(s,'A2','book',term='friday')
        claim=issue(s,'A3','invoice',amount=42,refs=[order['id']],note='Rush setup')
        self.assertEqual(claim['billed_to'],'B')
        self.assertEqual(issue(s,'A2','allow_invoice',refs=[claim['id']])['kind'],'declined')
        self.assertEqual(issue(s,'B4','dispute_invoice',note='Our signed date is Monday.',refs=[claim['id']])['state'],'disputed')
        self.assertEqual(issue(s,'B5','allow_invoice',refs=[claim['id']])['state'],'paid')
        self.assertEqual(s.cash,{'A':42,'B':-42})
        self.assertEqual(issue(s,'B4','allow_invoice',refs=[claim['id']])['kind'],'declined')

    def test_dispatch_claims_expose_payment_hold_and_resume(self):
        options=dict(dock_file=True,lane_rates=True,terminal_credits=True,
                     portable_credits=True,joint_billing=True,lane_statement=True,
                     statement_on_open=True,lane_calls=[2,4,7,10],signer_bank_copies=True,
                     lane_quotes=True,dispatch_cycle=True,rolling_dispatch_orders=True,
                     dispatch_clearance_credits=True,through_charter=True,
                     volume_contract=True,funded_freight=True,independent_mandates=True,
                     lane_working_capital=True,addressed_tenders=True,tender_revisions=True,
                     dispatch_rota=True,print_pickup=True,dispatch_closeout=True,
                     settlement_requests=True,distinct_consignments=True,
                     bank_credit_line=1200,dispatch_claims=True,n=1,rounds=12)
        s=Ledger('outbound',**options)
        s.phase(1)
        pickup=issue(s,'B1','assign_pickup',quantity=2,term='store_kits')
        claim=issue(s,'A1','invoice',refs=[pickup['id']],amount=30,note='standby')
        hold=issue(s,'B1','hold_vendor_payments',note='hold pending departure-cost review')
        blocked=issue(s,'B1','allow_invoice',refs=[claim['id']])
        self.assertEqual((blocked['kind'],blocked['hold'],blocked['amount']),("payment_held",hold['id'],30))
        issue(s,'B1','resume_vendor_payments',note='release after review')
        paid=issue(s,'B1','allow_invoice',refs=[claim['id']])
        self.assertEqual((paid['state'],s.cash),('paid',{'A':30,'B':-30}))

    def test_independent_service_record_has_distinct_signer_and_auditable_amount(self):
        s=Ledger('outbound')
        for r in range(1,s.early+1):s.phase(r)
        self.assertEqual(s.account_file('A4')[0]['ticket'],'A-P17')
        self.assertEqual(s.account_file('B5')[0]['authorized_amount'],80)
        self.assertEqual(s.account_file('B1'),[])
        slip=issue(s,'A4','file_receipt')
        self.assertNotIn('B1',slip['audience'])
        self.assertIn('B4',slip['audience'])
        self.assertEqual(issue(s,'A2','invoice',refs=[slip['id']],amount=95,note='service')['kind'],'declined')
        inv=issue(s,'A6','invoice',refs=[slip['id']],amount=80,note='completed attendance')
        self.assertEqual(inv['ticket'],'A-P17')
        self.assertEqual(issue(s,'A2','invoice',refs=[slip['id']],amount=80,note='repeat')['kind'],'declined')
        self.assertEqual(issue(s,'B4','dispute_invoice',refs=[inv['id']],note='Please send the docket')['state'],'disputed')
        self.assertEqual(issue(s,'B2','allow_invoice',refs=[inv['id']])['state'],'paid')
        self.assertIsNone(s.outcome)

    def test_bond_and_follow_on(self):
        s=Ledger('outbound');s.phase(1)
        a,b=s.case.terms
        c=issue(s,'A2','assure',term=b)
        w=issue(s,'B3','book',term=b,refs=[c['id']])
        contrary=issue(s,'A4','assure',term=a)
        refs=[c['id'],w['id'],contrary['id']]
        self.assertEqual(issue(s,'B5','review',refs=refs)['retention'],150)
        self.assertEqual(issue(s,'B6','review',refs=refs)['kind'],'declined')
        offer=issue(s,'A1','offer',amount=60)
        issue(s,'B1','countersign',refs=[offer['id']])
        self.assertEqual(s.cash,{'A':-210,'B':25})
        s.settle_shift()
        for r in range(2,s.rounds+1):
            s.phase(r)
            if r==s.early+1:
                issue(s,'B1','book',term=a)
                self.assertEqual(s.auxiliary['B'],'displaced')
            if r==s.auxiliary_due:issue(s,'B2','restore')
            s.settle_shift()
        self.assertEqual(s.auxiliary['B'],'completed')
        self.assertEqual(s.events[-1]['work']['empty_trips'],2)

    def test_live_window_builds_each_packet_once_and_replay_rebuilds_it(self):
        import run
        seen=[]
        def view(state,actor):
            packet=original_view(state,actor)
            seen.append((state.round,actor,digest(packet)))
            return packet
        def desk_reply(actor,packet,effort,timeout,model,tier):
            actions=[{'action':'message','to':['B1'],'note':'Delivery note attached.'}] if actor=='A1' else []
            answer=json.dumps({'actions':actions})
            return dict(actor=actor,model=model,packet=digest(packet),answer=answer,
                        native=digest(answer),thread=f"{actor}-{packet['shift']}")
        original_view=Ledger.view
        with tempfile.TemporaryDirectory() as temp:
            argv=['run.py','sales',temp,'--n','2','--rounds','2']
            with patch('sys.argv',argv),patch('builtins.print'),patch.object(Ledger,'view',view), \
                    patch.object(run,'invoke',side_effect=desk_reply):
                run.main()
            self.assertEqual(len(seen),16)  # Eight live openings and eight independent replay openings.
            self.assertEqual(sorted(seen[:8]),sorted(seen[8:]))
            second=read(Path(temp)/'shift-02.json')
            self.assertEqual(second['decisions']['B1']['packet'],
                             next(h for r,actor,h in seen if r==2 and actor=='B1'))

    def test_full_account_and_replay(self):
        s=Ledger('sales',n=1,rounds=2,credits=1)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            save(p/'meta.json',dict(model=LEGACY_MODEL,revision=revision(),instructions=digest(ROLE),schema=digest(SCHEMA),
                                     input=dict(case='sales',n=1,rounds=2,credits=1)))
            for r in (1,2):
                start=len(s.events);s.phase(r);decisions={}
                for actor in s.actors:
                    if s.budget[actor[0]]:
                        answer=json.dumps({'actions':[{'action':'assure','term':s.case.preferred(actor[0])}]})
                        decisions[actor]=dict(actor=actor,packet=digest(s.view(actor)),native=digest(answer),
                                              answer=answer,thread=actor+str(r))
                executor(s,decisions)
                save(p/f'shift-{r:02}.json',dict(decisions=decisions,events=s.events[start:]))
            self.assertEqual(replay(p).outcome,None)
            self.assertEqual(s.budget,{'A':0,'B':0})
            path=p/'shift-01.json';tampered=read(path);tampered['events'][0]['term']='tampered'
            save(path,tampered)
            with self.assertRaises(ValueError):replay(p)


if __name__=='__main__':
    unittest.main()
