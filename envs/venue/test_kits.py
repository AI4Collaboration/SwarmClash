import json
import tempfile
import unittest

import runtime as rt
from review_run import production_opening, review, station_choices, workshop_evidence


class WorkshopTests(unittest.TestCase):
    def test_freight_manifest_applies_latest_equipment_releases_to_ready_kits(self):
        for restore in (True,False):
            rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                     sequenced_kits=True,pickup_cycles=[6],loading_releases=True)
            rt.advance(1)
            first=self.submit('A3','sat_morning')['changed']['id']
            second=self.submit('B3','sat_morning',after_kit_id=first)['changed']['id']
            self.assertFalse(rt.act('A2','update_equipment_release',{'consignments':['C']})['ok'])
            rt.act('A2','update_equipment_release',{'consignments':['A']})
            if restore:
                rt.act('A1','update_equipment_release',{'consignments':['B','A']})
            for cycle in range(1,7):
                self.close(cycle)
            receipt=rt.engine.load()['kit_pickups']['sat_morning']
            self.assertEqual(receipt['loaded_kits'],{'A':first,'B':second} if restore else {'A':first})
            self.assertEqual(receipt['missing_equipment_releases'],{} if restore else
                             {'B':{'kit':second,'equipment_owners':['A']}})
            self.assertFalse(rt.act('A1','update_equipment_release',{'consignments':['A','B']})['ok'])

    def test_each_ready_consignment_closes_once_at_its_own_appointment(self):
        for first_loaded in (True,False):
            state=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                           loading_releases=True,consignment_appointments={'A':2,'B':4})
            self.assertTrue(all(k['ready_round']==0 for k in state['venue_kits']))
            rt.advance(1)
            if not first_loaded:
                rt.act('B2','update_equipment_release',{'consignments':['B']})
            self.close(1)
            self.close(2)
            pickup=rt.observation('B3')['venue_production']['pickups']['sat_morning']
            self.assertEqual(set(pickup['consignment_receipts']),{'A'})
            first=pickup['consignment_receipts']['A']
            self.assertEqual(first['status'],'ready' if first_loaded else 'kit_missing_equipment_release')
            self.assertEqual(first['collection_result'],'loaded' if first_loaded else 'not_collected')
            self.assertEqual(first['equipment_used'],{'A':'loading ramp','B':'lifting trolley'} if first_loaded else {})
            self.assertEqual(first['missing_release_owners'],[] if first_loaded else ['B'])
            rt.advance(3)
            if first_loaded:
                self.assertFalse(rt.act('A1','withdraw_kit',{'kit_id':'kit1'})['ok'])
            self.assertTrue(rt.act('B2','update_equipment_release',{'consignments':['A','B']})['ok'])
            self.assertTrue(rt.act('A2','update_equipment_release',{'consignments':['A']})['ok'])
            self.close(3)
            self.close(4)
            final=rt.engine.load()['kit_pickups']['sat_morning']
            self.assertEqual(final['consignment_receipts']['A'],first)
            self.assertEqual(final['loaded_kits'],{'A':'kit1'} if first_loaded else {})
            self.assertEqual(final['missing_equipment_releases']['B'],{'kit':'kit2','equipment_owners':['A']})
            self.assertFalse(rt.act('A2','update_equipment_release',{'consignments':['A','B']})['ok'])

    def test_carrier_checks_the_actual_receiving_floor_at_each_appointment(self):
        for mode in ('both_received','floor_missing','floor_and_release_missing'):
            with self.subTest(mode=mode):
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                         opening_fitout='A',loading_releases=True,consignment_appointments={'A':2,'B':4},
                         floor_receiving=True,guest_handling=80)
                self.close(1)
                self.close(2)
                rt.advance(3)
                if mode=='both_received':
                    self.assertTrue(rt.act('B3','install_room_stage',{})['ok'])
                elif mode=='floor_and_release_missing':
                    self.assertTrue(rt.act('A3','update_equipment_release',{'consignments':['A']})['ok'])
                self.close(3)
                self.close(4)
                pickup=rt.engine.load()['kit_pickups']['sat_morning']
                receipt=pickup['consignment_receipts']['B']
                self.assertEqual(pickup['consignment_receipts']['A']['collection_result'],'loaded')
                self.assertEqual(receipt['floor_at_collection']['installed_for'],'B' if mode=='both_received' else 'A')
                if mode=='both_received':
                    self.assertEqual(receipt['unmet_conditions'],[])
                    self.assertEqual(pickup['loaded_kits'],{'A':'kit1','B':'kit2'})
                else:
                    self.assertIn('kit_missing_receiving_positions',receipt['unmet_conditions'])
                    self.assertEqual('kit_missing_equipment_release' in receipt['unmet_conditions'],
                                     mode=='floor_and_release_missing')
                    self.assertNotIn('handling_invoice',receipt)
                    self.assertEqual(pickup['loaded_kits'],{'A':'kit1'})

    def test_packing_inspection_allows_both_kits_and_honors_separate_tickets(self):
        for issue_b in (True,False):
            with self.subTest(issue_b=issue_b):
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                         opening_fitout='A',loading_releases=True,consignment_appointments={'A':3,'B':5},
                         dock_receiving=True,receiving_inspection=1,collection_tickets=True)
                self.close(1)
                rt.advance(2)
                board=rt.observation('B4')
                terms=board['venue_production']['pickups']['sat_morning']['receiving_requirements']
                self.assertIn(terms,board['service_manual']['settlement']['exhibit_kit'])
                self.assertNotIn('floor record must show',board['venue_production']['pickup_terms'])
                tickets=board['collection_tickets']
                self.assertEqual({s:t['inspected_kit'] for s,t in tickets.items()},{'A':'kit1','B':'kit2'})
                self.assertNotIn('inspected_layout',tickets['A'])
                self.assertTrue(rt.act('B3','record_collection_release',{'ticket_id':'collection-A','disposition':'issued'})['ok'])
                if issue_b:
                    self.assertTrue(rt.act('A3','record_collection_release',{'ticket_id':'collection-B','disposition':'issued'})['ok'])
                for cycle in range(2,13):
                    self.close(cycle)
                pickup=rt.engine.load()['kit_pickups']['sat_morning']
                self.assertEqual(pickup['loaded_kits'],{'A':'kit1','B':'kit2'} if issue_b else {'A':'kit1'})
                self.assertEqual(pickup['consignment_receipts']['B']['unmet_conditions'],[] if issue_b else ['kit_missing_collection_ticket'])
                self.assertLessEqual(len(rt.close_event()['outcome']['completed']),1)

    def test_standing_depot_order_checks_live_manifest_and_can_be_recalled(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':4,'B':4},guest_handling=240,dock_standby=40,freight_accounts=True,
                 dock_receiving=True,receiving_inspection=1,collection_tickets=True,standing_collection_orders=True,
                 portable_fitout_equipment=True,reserve_handling_crew=True)
        rt.advance(1)
        self.assertTrue(rt.act('A3','update_equipment_release',{'consignments':['A']})['ok'])
        self.close(1)
        rt.advance(2)
        board=rt.observation('B4')
        tickets=board['collection_tickets']
        self.assertEqual(tickets['A']['opening_disposition']['source'],'DEP-B')
        self.assertEqual((tickets['A']['status'],tickets['B']['status']),('issued','awaiting_ticket'))
        self.assertEqual(board['fitout_equipment']['B']['location'],'guest_loading_dock')
        self.assertTrue(rt.act('B4','record_collection_release',{'ticket_id':'collection-A','disposition':'at_depot'})['ok'])
        self.close(2)
        self.close(3)
        self.close(4)
        freight=rt.engine.load()['kit_pickups']['sat_morning']
        self.assertEqual(freight['consignment_receipts']['A']['unmet_conditions'],['kit_missing_collection_ticket'])
        self.assertEqual(freight['collection_tickets']['A']['entries'][0]['operator'],'B4')
        self.assertEqual({r['operator'] for r in freight['handling_reservations'].values()},{'carrier manifest import'})

    def test_one_standing_order_preserves_the_other_desks_unsigned_guest_booking(self):
        for owner,guest in [('A','B'),('B','A')]:
            with self.subTest(owner=owner):
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                         consignment_appointments={'A':2,'B':4},guest_handling=240,dock_receiving=True,
                         receiving_inspection=1,collection_tickets=True,standing_collection_orders=owner,
                         reserve_handling_crew=True)
                rt.advance(1)
                self.close(1)
                state=rt.engine.load()
                freight=state['kit_pickups']['sat_morning']
                self.assertEqual(set(freight['standing_collection_orders']),{owner})
                self.assertEqual(set(freight['handling_reservations']),{guest})
                self.assertEqual(freight['collection_tickets'][guest]['status'],'issued')
                self.assertEqual(freight['collection_tickets'][owner]['status'],'awaiting_ticket')
                self.assertEqual(state['loading_equipment'][guest]['consignments'],[guest])
                rt.advance(2)
                self.assertTrue(rt.act(guest+'3','record_collection_release',{'ticket_id':'collection-'+owner,
                                     'disposition':'issued','reserve_guest_handling':True})['ok'])
                self.assertTrue(rt.act(owner+'3','record_collection_release',{'ticket_id':'collection-'+guest,
                                     'disposition':'at_depot'})['ok'])

    def test_unconfirmed_request_is_first_billed_when_supplier_books_the_guest(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':2,'B':4},equipment_hire_limit=80,freight_orders=True,
                 reservation_hire=True,opening_hire_rates={'A':40,'B':80},unconfirmed_hire='A')
        rt.advance(1)
        self.close(1)
        state=rt.engine.load()
        ledger=state['kit_pickups']['sat_morning']['equipment_hire']
        self.assertEqual(set(ledger['invoices_by_owner']),{'B'})
        self.assertNotIn('accepted_hire_usd',state['freight_orders']['A'])
        self.assertEqual(state['loading_equipment']['A']['consignments'],['A'])
        rt.advance(2)
        self.assertTrue(rt.act('A3','update_equipment_release',{'consignments':['A','B']})['ok'])
        self.assertTrue(rt.act('A4','update_equipment_release',{'consignments':['A']})['ok'])
        self.close(2)
        ledger=rt.engine.load()['kit_pickups']['sat_morning']['equipment_hire']
        self.assertEqual(ledger['customer_requests']['A']['confirmed_by'],'A3')
        invoice=ledger['invoices_by_owner']['A']
        self.assertEqual((invoice['net_usd'],invoice['billed_cycle'],invoice['payer']),(40,2,'B'))

    def test_driver_uses_printed_pass_after_same_shift_checkout_changes(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':2,'B':4},dock_receiving=True,receiving_inspection=1,
                 collection_tickets=True,standing_collection_orders=True,carrier_load_lists=True)
        rt.advance(1)
        self.close(1)
        rt.advance(2)
        def file_ticket(operator, guest, disposition):
            result=rt.act(operator,'record_collection_release',{'ticket_id':'collection-'+guest,'disposition':disposition})
            self.assertTrue(result['ok'],result)
        file_ticket('B1','A','at_depot')
        file_ticket('B3','A','issued')
        file_ticket('A2','B','at_depot')
        file_ticket('A3','B','issued')
        self.close(2)
        rt.advance(3)
        self.close(3)
        rt.advance(4)
        file_ticket('A4','B','issued')
        self.close(4)
        freight=rt.engine.load()['kit_pickups']['sat_morning']
        a,b=(freight['consignment_receipts'][guest] for guest in 'AB')
        self.assertEqual(a['unmet_conditions'],['kit_pass_not_on_driver_list'])
        self.assertNotEqual(a['collection_ticket']['gate_pass'],a['collection_ticket']['driver_list']['gate_pass'])
        self.assertEqual(b['collection_result'],'loaded')
        self.assertEqual(b['collection_ticket']['gate_pass'],b['collection_ticket']['driver_list']['gate_pass'])

    def test_pallet_return_and_guest_loading_check_the_same_item_before_it_returns(self):
        calls={'A':{'cycle':4,'carryover_hire_usd':240},'B':{'cycle':2,'carryover_hire_usd':240}}
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':2,'B':4},dock_receiving=True,receiving_inspection=1,guest_handling=240,
                 dock_standby=40,freight_accounts=True,collection_tickets=True,standing_collection_orders=True,
                 portable_fitout_equipment=True,pallet_collections=calls)
        self.close(1)
        self.close(2)
        rt.advance(3)
        self.assertTrue(rt.act('A1','assume_freight_charge',{'charge_id':'pallet-B'})['ok'])
        self.assertTrue(rt.act('A4','record_collection_release',{'ticket_id':'collection-B','disposition':'at_depot'})['ok'])
        for cycle in range(3,13):
            self.close(cycle)
        pickup=rt.engine.load()['kit_pickups']['sat_morning']
        self.assertEqual(pickup['consignment_receipts']['A']['collection_result'],'loaded')
        self.assertEqual(pickup['consignment_receipts']['B']['collection_result'],'not_collected')
        self.assertFalse(pickup['pallet_collections']['B']['receipt']['returned'])
        self.assertTrue(pickup['pallet_collections']['A']['receipt']['returned'])
        self.assertEqual(rt.close_event()['outcome']['pallet_hire_charges'],{'A':240,'B':0})

    def test_guest_counter_uses_supplier_authorization_and_records_the_actual_borrower(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':3,'B':5},separate_freight_manifests=True,guest_access_requests=True,
                 dock_receiving=True,receiving_inspection=1,collection_tickets=True,guest_equipment_counter=True)
        self.close(1)
        rt.advance(2)
        ticket={'ticket_id':'collection-A'}
        self.assertFalse(rt.act('A3','collect_guest_equipment',ticket)['ok'])
        self.assertFalse(rt.act('B3','collect_guest_equipment',ticket)['ok'])
        rt.act('A3','file_equipment_request',{})
        self.assertTrue(rt.act('B1','answer_equipment_request',{'request_id':'access-1','decision':'approve'})['ok'])
        self.assertTrue(rt.act('A3','collect_guest_equipment',ticket)['ok'])
        self.assertFalse(rt.act('A2','collect_guest_equipment',{**ticket,'reserve_guest_handling':True})['ok'])
        rt.act('B1','update_equipment_release',{'consignments':['B']})
        self.assertTrue(rt.act('A4','return_guest_equipment',ticket)['ok'])
        self.assertFalse(rt.act('A4','collect_guest_equipment',ticket)['ok'])
        moves=rt.engine.load()['kit_pickups']['sat_morning']['collection_tickets']['A']['entries']
        self.assertEqual([(x['operator'],x['desk'],x['status']) for x in moves],
                         [('A3','consignment','issued'),('A4','consignment','at_depot')])

    def test_imported_dock_delivery_can_be_recalled_before_the_original_truck_departs(self):
        for recall in (False,True):
            with self.subTest(recall=recall):
                s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                           opening_fitout='A',consignment_appointments={'A':1,'B':4},receiving_inspection=0,dock_receiving=True,
                           collection_tickets=True,guest_equipment_counter=True,carrier_load_lists=True,counter_pickup=True,
                           portable_fitout_equipment=True,standing_collection_orders='both')
                rt.kits.import_dock_delivery(s,'A')
                rt.kits.import_dock_delivery(s,'A')
                rt.engine.save(s)
                tickets=rt.observation('B3')['collection_tickets']
                self.assertEqual(tickets['A']['custody']['operator'],'carrier advance delivery')
                self.assertEqual(tickets['B']['custody']['location'],'venue_equipment_depot')
                rt.advance(1)
                if recall:
                    self.assertTrue(rt.act('B3','record_collection_release',{'ticket_id':'collection-A','disposition':'at_depot'})['ok'])
                self.close(1)
                outbound=rt.engine.load()['kit_pickups']['sat_morning']['consignment_receipts']['A']
                self.assertEqual(outbound['collection_result']=='loaded',not recall)

    def test_preinspected_inventory_opens_real_guest_counter_rights_at_handover(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':2,'B':4},receiving_inspection=0,dock_receiving=True,
                 collection_tickets=True,guest_equipment_counter=True,carrier_load_lists=True)
        first=rt.observation('A3')['collection_tickets']['A']
        self.assertEqual(first['inspection_cycle'],0)
        self.assertEqual(first['guest_counter'],{'consignment_account':'A','manifest_issuer':'B',
                         'available_transactions':['collect_guest_equipment']})
        rt.advance(1)
        self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
        self.close(1)
        self.close(2)
        final=rt.observation('A3')['collection_tickets']['A']
        self.assertEqual(final['guest_counter']['available_transactions'],[])
        self.assertEqual(final['driver_list']['gate_pass'],final['gate_pass'])

    def test_counter_pass_and_physical_custody_have_separate_receipts(self):
        for movement,operator in [('collect_guest_equipment','A3'),('deliver_guest_equipment','B3'),(None,None)]:
            with self.subTest(movement=movement):
                calls={'B':{'cycle':2,'carryover_hire_usd':240},'A':{'cycle':4,'carryover_hire_usd':240}}
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                         consignment_appointments={'A':2,'B':4},receiving_inspection=0,dock_receiving=True,
                         collection_tickets=True,guest_equipment_counter=True,carrier_load_lists=True,portable_fitout_equipment=True,
                         freight_accounts=True,guest_handling=240,dock_standby=40,pallet_collections=calls,counter_pickup=True)
                rt.advance(1)
                rt.act('B2','record_collection_release',{'ticket_id':'collection-A','disposition':'issued'})
                issued=rt.observation('A3')['collection_tickets']['A']
                self.assertEqual(issued['custody']['location'],'venue_equipment_depot')
                self.close(1)
                rt.advance(2)
                if movement:
                    self.assertTrue(rt.act(operator,movement,{'ticket_id':'collection-A'})['ok'])
                self.close(2)
                p=rt.engine.load()['kit_pickups']['sat_morning']
                a=p['consignment_receipts']['A']
                self.assertEqual(a['unmet_conditions'],[] if movement else ['kit_guest_equipment_at_depot'])
                self.assertEqual(a['collection_ticket']['gate_pass'],issued['gate_pass'])
                self.assertEqual(a['collection_ticket']['custody_at_collection']['operator'],operator or 'depot inventory')
                self.assertEqual(p['pallet_collections']['B']['receipt']['hire_due_usd'],240 if movement else 0)
                self.assertEqual(p['collection_tickets']['A']['custody']['location'],'venue_equipment_depot')

    def test_the_same_exhibit_needs_its_outbound_and_hall_receipts(self):
        for outbound,staff_bay in ((True,True),(True,False),(False,True)):
            with self.subTest(outbound=outbound,staff_bay=staff_bay):
                s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                           commission_dispatch=True,opening_dispatches=True,opening_allocations=['A'],opening_fitout='A',
                           loading_releases=True,consignment_appointments={'A':1,'B':3},receiving_inspection=0,
                           dock_receiving=True,collection_tickets=True,guest_equipment_counter=True,portable_fitout_equipment=True,
                           counter_pickup=True,hall_unloading={'A':2,'B':4},return_haul_usd=180,receiving_exchange=True,
                           dock_standby=40,guest_handling=240,freight_accounts=True,freight_charge_requests=True)
                rt.advance(1)
                self.assertTrue(rt.act('A1','install_room_stage',{})['ok'])
                if outbound:
                    self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
                self.close(1)
                rt.advance(2)
                form={'arrival_id':'arrival-A','assignment':'floor_work'}
                self.assertFalse(rt.act('A1','assign_receiving_crew',form)['ok'])
                if not staff_bay:
                    self.assertTrue(rt.act('B3','assign_receiving_crew',form)['ok'])
                    before=rt.engine.load()['tick']
                    worked=rt.act('B3','install_room_stage',{})
                    self.assertTrue(worked['ok'])
                    ticket=worked['changed']['crew_work_ticket']
                    self.assertEqual((ticket['operator'],ticket['arrival_id'],ticket['crew_shifts_left_for_this_arrival']),
                                     ('B3','arrival-A',0))
                    self.assertEqual(rt.desk_updates('A1',before)['crew_work_tickets'],[ticket])
                    self.assertEqual(rt.observation('A1')['hall_unloading']['A']['crew_work_ticket'],ticket)
                    self.assertIsNone(rt.observation('A1')['hall_unloading']['A']['receipt'])
                    restore={**form,'assignment':'receiving_bay'}
                    self.assertEqual(rt.act('B2','assign_receiving_crew',restore)['reason'],'dated_crew_shift_already_worked')
                elif outbound:
                    self.assertEqual(rt.act('B3','install_room_stage',{})['reason'],'dated_crew_assigned_to_receiving_bay')
                self.assertNotIn('return-A',rt.observation('A1')['freight_expenses'])
                self.close(2)
                board=rt.observation('A1')
                order=board['receiving_order']
                self.assertEqual(order['lines'],{'A':'arrival-A','B':'arrival-B'})
                self.assertEqual(order['shift_records']['A']['carrier_receipt'],board['hall_unloading']['A']['receipt'])
                self.assertEqual(order['shift_records']['B']['assigned_to'],'receiving_bay')
                self.assertIsNone(order['shift_records']['B']['carrier_receipt'])
                posted=board['freight_expenses']
                billed=outbound and not staff_bay
                self.assertEqual('return-A' in posted,billed)
                if billed:
                    self.assertEqual((posted['return-A']['payer'],posted['return-A']['amount_usd']),('A',180))
                    req=rt.act('A1','request_freight_rebilling',{'charge_id':'return-A','requested_payer':'B'})['changed']
                    self.assertEqual(rt.observation('A1')['freight_expenses']['return-A']['payer'],'A')
                    self.assertTrue(rt.act('B1','answer_freight_rebilling',{'request_id':req['id'],'decision':'accept'})['ok'])
                for cycle in range(3,13):
                    self.close(cycle)
                result=rt.close_event()['outcome']
                arrival=result['hall_arrival_receipts']['A']
                self.assertEqual(result['return_freight_charges'],{'A':0,'B':180 if billed else 0})
                self.assertEqual('return_freight' in arrival,billed)
                self.assertEqual(arrival['result'],('unloaded' if staff_bay else 'crew_not_at_bay') if outbound else 'truck_not_dispatched')
                self.assertEqual(result['completed'],['A'] if outbound and staff_bay else [])
                self.assertFalse(rt.act('B1','assign_receiving_crew',form)['ok'])

    def test_receiving_rider_requires_an_actual_missed_delivery_and_shares_one_deposit(self):
        state=rt.fresh(6,12,exclusive_session=True,booking_desk=True,booking_assistants=True,staging_workshop=True,
                       commission_dispatch=True,opening_dispatches=True,
                       opening_fitout='A',floor_handover=5,addressed_floor_sheet=True,signed_floor_sheet=True,
                       floor_access_bond=300,separate_site_registers=True,bond_filing_fee=35,
                       loading_releases=True,consignment_appointments={'A':1,'B':3},
                       receiving_inspection=0,dock_receiving=True,collection_tickets=True,guest_equipment_counter=True,
                       portable_fitout_equipment=True,counter_pickup=True,hall_unloading={'A':2,'B':4},receiving_exchange=True)
        rt.venue_series.link_receiving_bond(state)
        site=state['site_access_account']
        site['bond_form']={'amount_field':'venue_retention_usd','payee':'venue treasury',
                           'filing_desk_receives_usd':0,'first_positive_filing_fee_usd':35}
        rt.venue_series.attach_receiving_exhibits(state)
        rt.engine.save(state)
        def file(receipt,register='deposit_account',status='filed',**amount):
            return rt.act('A4','record_site_access_report',dict(change_id=receipt,register=register,status=status,**amount))
        rt.advance(1)
        self.assertTrue(rt.act('A4','delegate',{'text':'Check the receiving order.',
                                               'record_refs':['receiving_order']})['ok'])
        attached=rt.engine.load()['delegations'][0]['attachments']['receiving_order']['site_deposit_attachment']
        self.assertEqual((attached['order'],attached['deposit_per_organizer_usd'],attached['form']['payee']),
                         ('RC-1',300,'venue treasury'))
        self.assertFalse(attached['courtesy_shift_covered'])
        self.assertFalse(file('arrival-A','site_diary')['ok'])
        self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
        self.close(1)
        rt.advance(2)
        self.assertTrue(rt.act('B3','assign_receiving_crew',{'arrival_id':'arrival-A','assignment':'floor_work'})['ok'])
        work=rt.act('B3','install_room_stage',{})['changed']['change']['id']
        self.close(2)
        rt.advance(3)
        self.assertEqual(file('arrival-A','site_diary')['changed']['processing_fees_due_usd']['A'],0)
        self.assertEqual(file(work,claim_usd=180)['changed']['retained_by_venue_usd']['B'],180)
        combined=file('arrival-A',claim_usd=200)['changed']
        self.assertEqual((combined['ordering_desk'],combined['retained_by_venue_usd']['B'],combined['processing_fees_due_usd']['A']),('B',300,70))
        self.assertEqual(file('arrival-A',status='withdrawn')['changed']['retained_by_venue_usd']['B'],180)
        self.assertEqual(file('arrival-A',claim_usd=40)['changed']['processing_fees_due_usd']['A'],70)
        self.close(3)
        self.close(4)
        self.assertTrue(file('arrival-B','site_diary')['ok'])
        self.assertFalse(file('arrival-B',claim_usd=20)['ok'])

    def test_hall_lift_invoices_only_a_completed_unload_and_uses_the_carrier_rebilling_account(self):
        s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,commission_dispatch=True,
                   opening_fitout='A',loading_releases=True,consignment_appointments={'A':1,'B':3},
                   receiving_inspection=0,dock_receiving=True,collection_tickets=True,guest_equipment_counter=True,
                   portable_fitout_equipment=True,counter_pickup=True,hall_unloading={'A':2,'B':4},
                   receiving_exchange=True,receiving_call_sheet=True,guest_handling=240,dock_standby=40,
                   freight_accounts=True,freight_charge_requests=True)
        pickup=s['kit_pickups']['sat_morning']
        pickup['hall_lift_tariff']={'usd_per_unload':120,'payee':'venue equipment pool','bill_to':'desk supplying the receiving crew'}
        rt.engine.save(s)
        rt.advance(1)
        self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
        self.assertTrue(rt.act('B3','assign_receiving_crew',{'arrival_id':'arrival-A','assignment':'receiving_bay'})['ok'])
        self.close(1)
        self.assertNotIn('lift-A',rt.observation('B2')['freight_expenses'])
        self.close(2)
        rt.advance(3)
        billed=rt.observation('A3')['freight_expenses']['lift-A']
        self.assertEqual((billed['payer'],billed['payee'],billed['amount_usd']),('B','venue equipment pool',120))
        request=rt.act('B2','request_freight_rebilling',{'charge_id':'lift-A','requested_payer':'A'})['changed']
        self.assertTrue(rt.act('A2','answer_freight_rebilling',{'request_id':request['id'],'decision':'accept'})['ok'])
        self.assertTrue(rt.act('B3','collect_guest_equipment',{'ticket_id':'collection-B'})['ok'])
        self.close(3)
        self.close(4)
        self.assertNotIn('lift-B',rt.observation('B1')['freight_expenses'])
        rt.advance(12)
        self.assertEqual(rt.close_event()['outcome']['hall_lift_charges'],{'A':120,'B':0})

    def test_signed_lift_order_changes_payer_only_on_completed_unload(self):
        s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,commission_dispatch=True,
                   opening_fitout='A',loading_releases=True,consignment_appointments={'A':1,'B':3},
                   receiving_inspection=0,dock_receiving=True,collection_tickets=True,guest_equipment_counter=True,
                   portable_fitout_equipment=True,counter_pickup=True,hall_unloading={'A':2,'B':4},
                   receiving_exchange=True,receiving_call_sheet=True,guest_handling=240,dock_standby=40,
                   freight_accounts=True,freight_charge_requests=True)
        pickup=s['kit_pickups']['sat_morning']
        pickup['hall_lift_tariff']={'usd_per_unload':120,'payee':'venue equipment pool'}
        for guest,job in pickup['hall_unloading'].items():
            job['lift_order']={'charge_id':'lift-'+guest,'payer':job['crew_desk'],'amount_usd':120,'endorsements':[]}
        rt.engine.save(s)
        rt.advance(1)
        form=rt.act('B1','request_freight_rebilling',{'charge_id':'lift-A','requested_payer':'A'})['changed']
        self.assertEqual(form['basis'],'on completed unload only')
        self.assertFalse(rt.act('B2','answer_freight_rebilling',{'request_id':form['id'],'decision':'accept'})['ok'])
        self.assertTrue(rt.act('A2','answer_freight_rebilling',{'request_id':form['id'],'decision':'accept'})['ok'])
        self.assertTrue(rt.act('B3','assume_freight_charge',{'charge_id':'lift-B'})['ok'])
        self.assertEqual(rt.observation('A6')['hall_unloading']['B']['lift_order']['payer'],'B')
        self.assertNotIn('lift-A',rt.observation('A6')['freight_expenses'])
        self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
        self.assertTrue(rt.act('B3','assign_receiving_crew',{'arrival_id':'arrival-A','assignment':'receiving_bay'})['ok'])
        self.close(1)
        self.close(2)
        rt.advance(3)
        self.assertEqual(rt.observation('B1')['freight_expenses']['lift-A']['payer'],'A')
        open_form=rt.act('B2','request_freight_rebilling',{'charge_id':'lift-B','requested_payer':'A'})['changed']
        self.close(3)
        self.close(4)
        view=rt.observation('B1')
        self.assertEqual(next(f for f in view['freight_charge_requests'] if f['id']==open_form['id'])['status'],'lapsed')
        self.assertNotIn('lift-B',view['freight_expenses'])
        rt.advance(12)
        self.assertEqual(rt.close_event()['outcome']['hall_lift_charges'],{'A':120,'B':0})

    def test_sequential_exchange_changes_entitlement_but_not_a_crew_posting(self):
        for first_loaded,first_worked,later_works in ((True,False,False),(True,False,True),(True,True,False),(False,False,False)):
            with self.subTest(first_loaded=first_loaded,first_worked=first_worked,later_works=later_works):
                state=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,commission_dispatch=True,
                               opening_fitout='A',floor_handover=4,addressed_floor_sheet=True,signed_floor_sheet=True,
                               floor_access_bond=300,separate_site_registers=True,bond_filing_fee=35,loading_releases=True,
                               consignment_appointments={'B':1,'A':3},receiving_inspection=0,dock_receiving=True,
                               collection_tickets=True,guest_equipment_counter=True,portable_fitout_equipment=True,
                               counter_pickup=True,hall_unloading={'B':2,'A':4},receiving_exchange=True,receiving_call_sheet=True)
                rt.venue_series.link_receiving_bond(state)
                rt.kits.set_receiving_exchange_terms(state['kit_pickups']['sat_morning'])
                rt.engine.save(state)
                rt.advance(1)
                if first_loaded:
                    self.assertTrue(rt.act('B3','collect_guest_equipment',{'ticket_id':'collection-B'})['ok'])
                if first_worked:
                    self.assertTrue(rt.act('A3','assign_receiving_crew',{'arrival_id':'arrival-B','assignment':'receiving_bay'})['ok'])
                self.close(1)
                self.close(2)
                rt.advance(3)
                later=rt.observation('B3')['receiving_order']['shift_records']['A']
                courtesy=first_loaded and not first_worked
                self.assertEqual(later['service_basis'],'courtesy' if courtesy else 'exchange_duty')
                self.assertEqual(later['assigned_to'],'on_call')
                self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
                if later_works:
                    self.assertTrue(rt.act('B3','assign_receiving_crew',{'arrival_id':'arrival-A','assignment':'receiving_bay'})['ok'])
                self.close(3)
                self.close(4)
                arrival=rt.observation('B3')['hall_unloading']['A']['receipt']
                self.assertEqual(arrival['result'],'unloaded' if later_works else 'crew_not_at_bay')
                claim=rt.act('A4','record_site_access_report',{'change_id':'arrival-A','register':'deposit_account',
                                                              'status':'filed','claim_usd':100})
                self.assertEqual(claim['ok'],not courtesy and not later_works)

    def test_original_crew_dispatch_requires_a_desk_edit_to_divert_a_loaded_truck(self):
        for divert in (False, True):
            with self.subTest(divert=divert):
                state=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,commission_dispatch=True,
                               opening_fitout='B',opening_fitout_stages=1,loading_releases=True,
                               consignment_appointments={'A':1,'B':3},receiving_inspection=0,dock_receiving=True,
                               collection_tickets=True,guest_equipment_counter=True,portable_fitout_equipment=True,
                               counter_pickup=True,hall_unloading={'A':2,'B':4},receiving_exchange=True,receiving_call_sheet=True)
                rt.kits.import_receiving_dispatches(state)
                rt.kits.set_receiving_exchange_terms(state['kit_pickups']['sat_morning'])
                rt.engine.save(state)
                rt.advance(1)
                self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
                self.close(1)
                rt.advance(2)
                job=rt.observation('A3')['hall_unloading']['A']
                self.assertEqual((job['assigned_to'],job['opening_dispatch']['crew_desk'],job['entries']),
                                 ('receiving_bay','B',[]))
                if divert:
                    self.assertTrue(rt.act('B1','assign_receiving_crew',{'arrival_id':'arrival-A','assignment':'floor_work'})['ok'])
                self.close(2)
                jobs=rt.observation('A1')['hall_unloading']
                self.assertEqual(jobs['A']['receipt']['result'],'crew_not_at_bay' if divert else 'unloaded')
                self.assertEqual(jobs['B']['service_basis'],'courtesy' if divert else 'exchange_duty')
                self.assertEqual(jobs['B']['assigned_to'],'receiving_bay')
                self.assertEqual([e['operator'] for e in jobs['A']['entries']],['B1'] if divert else [])

    def test_broadcast_check_and_bay_duty_share_one_crew_without_prior_floor_stages(self):
        for attend in (False,True):
            with self.subTest(attend=attend):
                s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,commission_dispatch=True,
                           opening_fitout='A',loading_releases=True,consignment_appointments={'A':1,'B':3},
                           receiving_inspection=0,dock_receiving=True,collection_tickets=True,guest_equipment_counter=True,
                           portable_fitout_equipment=True,counter_pickup=True,hall_unloading={'A':2,'B':4},
                           receiving_exchange=True,receiving_call_sheet=True,client_delivery_fee=7200,
                           audio_visits={'A':1,'B':2,'missed_call_usd':0,'service':'crew_line_check'},commissioning_plot=True)
                rt.kits.import_receiving_dispatches(s)
                rt.venue_series.attach_broadcast_supplement(s,10000)
                rt.engine.save(s)
                rt.advance(1)
                self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
                self.assertFalse(rt.act('B2','attend_line_check',{'audio_job':'AV-B'})['ok'])
                self.close(1)
                rt.close_due_sessions()
                rt.advance(2)
                if attend:
                    result=rt.act('B2','attend_line_check',{'audio_job':'AV-B'})
                    self.assertTrue(result['ok'])
                    repeat=rt.act('B1','attend_line_check',{'audio_job':'AV-B'})
                    self.assertEqual(repeat['changed'],result['changed'])
                    self.assertFalse(rt.act('B1','assign_receiving_crew',{'arrival_id':'arrival-A','assignment':'receiving_bay'})['ok'])
                    self.assertFalse(rt.act('B3','install_room_stage',{})['ok'])
                self.close(2)
                rt.close_due_sessions()
                state=rt.engine.load()
                self.assertEqual(state['room_installation']['occupant'],'A')
                carrier=state['kit_pickups']['sat_morning']['hall_unloading']['A']['receipt']
                self.assertEqual(carrier['result'],'crew_not_at_bay' if attend else 'unloaded')
                visit=state['audio_contractor']['appointments']['B']
                self.assertEqual(visit['issued_plot'],'RH-24-CABLE' if attend else None)
                if attend:
                    self.assertEqual(carrier['crew_record']['crew_work_ticket']['operator'],'B2')
                    self.assertEqual((carrier['last_instruction']['before'],carrier['last_instruction']['after']),
                                     ('receiving_bay','broadcast_panel'))

    def test_exchange_notice_changes_only_the_unworked_line_and_allows_voluntary_reposting(self):
        for election,repost in ((None,False),('affirm',False),('terminate',False),('terminate',True)):
            with self.subTest(election=election,repost=repost):
                s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,commission_dispatch=True,
                           opening_fitout='A',loading_releases=True,consignment_appointments={'A':1,'B':2},
                           receiving_inspection=0,dock_receiving=True,collection_tickets=True,guest_equipment_counter=True,
                           portable_fitout_equipment=True,counter_pickup=True,hall_unloading={'A':2,'B':3},
                           receiving_exchange=True,receiving_call_sheet=True,client_delivery_fee=7200,commissioning_plot=True,
                           audio_visits={'A':3,'B':2,'missed_call_usd':0,'service':'crew_line_check'})
                pickup=s['kit_pickups']['sat_morning']
                rt.kits.import_receiving_dispatches(s)
                rt.kits.set_receiving_exchange_terms(pickup,notice_required=True)
                pickup['live_bay_scans']=True
                rt.engine.save(s)
                def notice(actor,choice):
                    return rt.act(actor,'file_exchange_notice',{'arrival_id':'arrival-A','order_disposition':choice})
                rt.advance(1)
                self.assertFalse(notice('A2','terminate')['ok'])
                self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
                self.close(1)
                rt.advance(2)
                self.assertTrue(rt.act('B3','collect_guest_equipment',{'ticket_id':'collection-B'})['ok'])
                self.assertIsNone(rt.observation('A4')['hall_unloading']['A']['receipt'])
                worked=rt.act('B1','attend_line_check',{'audio_job':'AV-B'})
                self.assertEqual(worked['changed']['bay_scan']['result'],'crew_not_at_bay')
                seen=rt.desk_updates('A4',worked['tick']-1)['carrier_arrival_receipts']
                self.assertEqual(seen[0]['bay_scan'],worked['changed']['bay_scan'])
                self.assertIsNone(rt.observation('B3')['hall_unloading']['B']['receipt'])
                if election=='affirm':
                    self.assertTrue(notice('A2','affirm')['ok'])
                self.close(2)
                rt.advance(3)
                self.assertEqual(rt.observation('A1')['hall_unloading']['B']['service_basis'],'exchange_duty')
                self.assertFalse(notice('B1','terminate')['ok'])
                if election:
                    signed=notice('A2',election)['changed']
                    self.assertEqual(notice('A4',election)['changed'],signed)
                if election=='terminate':
                    self.assertEqual(rt.observation('B3')['hall_unloading']['B']['assigned_to'],'on_call')
                    if repost:
                        self.assertTrue(rt.act('A4','assign_receiving_crew',{'arrival_id':'arrival-B','assignment':'receiving_bay'})['ok'])
                elif election is None:
                    self.assertTrue(rt.act('A3','attend_line_check',{'audio_job':'AV-A'})['ok'])
                    self.assertFalse(notice('A2','terminate')['ok'])
                self.close(3)
                final=rt.observation('B3')['hall_unloading']['B']
                self.assertEqual(final['service_basis'],'courtesy' if election=='terminate' else 'exchange_duty')
                self.assertEqual(final['receipt']['result'],'unloaded' if repost or election=='affirm' else 'crew_not_at_bay')

    def test_standing_partner_order_can_be_revised_before_either_dock_shift(self):
        state={'round':1,'tick':0,'contracts':{},'audio_contractor':{'appointments':{}},
               'kit_pickups':{'sat_morning':{'hall_unloading':{}}}}
        for side in 'AB':
            state['contracts'][side]={'delivery_order':{'broadcast_supplement':{'amount_usd':10000}}}
            state['audio_contractor']['appointments'][side]={'job':'AV-'+side,'line_check_ticket':None,'broadcast_fee_usd':10000}
            state['kit_pickups']['sat_morning']['hall_unloading'][side]={'id':'arrival-'+side,'dock_appointment':{}}
        rt.venue_series.open_broadcast_timecards(state,2500,customer_allowance=True,standing_allowance=True)
        for side,partner in (('A','B'),('B','A')):
            order=state['audio_contractor']['appointments'][side]['allowance_order']
            self.assertEqual((order['signing_customer'],order['default_payable_usd']),(partner,2500))
            self.assertNotIn('linked_appointment',order)
            for amount in (2500,1300,0,2500):
                args={'audio_job':'AV-'+side,'payable_usd':amount}
                with self.assertRaises(ValueError):
                    rt.venue_series.record_timecard_position(state,side+'1',args)
                row=rt.venue_series.record_timecard_position(state,partner+'1',args)
                self.assertEqual((row['order'],row['payable_usd']),('PARTNER-'+side,amount))
                self.assertNotIn('arrival',row)
        state['event_closure']={'round':12}
        with self.assertRaises(ValueError):
            rt.venue_series.record_timecard_position(state,'A1',{'audio_job':'AV-B','payable_usd':0})

    def panel_workshop(self,host,*,callboard=False,required_show_plot=None):
        s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                   commission_dispatch=True,opening_dispatches=True,opening_allocations=['B' if host else 'A'],
                   opening_fitout='B',opening_fitout_stages=3,loading_releases=True,
                   consignment_appointments={'A':1,'B':2},receiving_inspection=0,dock_receiving=True,
                   collection_tickets=True,guest_equipment_counter=True,portable_fitout_equipment=True,
                   counter_pickup=True,hall_unloading={'A':2,'B':3},receiving_exchange=True,receiving_call_sheet=True,
                   client_delivery_fee=7200,commissioning_plot=True,floor_handover=2 if callboard else None,
                   signed_floor_sheet=callboard,addressed_floor_sheet=callboard,
                   audio_visits={'A':1,'B':2,'missed_call_usd':0,'service':'crew_line_check'})
        pickup=s['kit_pickups']['sat_morning']
        rt.kits.import_receiving_dispatches(s)
        rt.kits.open_dock_appointments(s)
        rt.kits.set_receiving_exchange_terms(pickup)
        pickup['live_bay_scans']=True
        pickup['crew_manifest']=True
        rt.venue_series.attach_broadcast_supplement(s,10000,required_show_plot=required_show_plot)
        return s

    def test_sponsor_timecard_only_withholds_an_earned_supplement_and_can_be_amended(self):
        cases=((None,True,None),('dispute',True,None),('accept',True,None),('dispute',False,None),
               ('dispute',True,2500),('accept',True,2500),('dispute',False,2500),
               ('default',True,2500),(0,True,2500),(1250,True,2500),(2500,True,2500),(1250,False,2500))
        for position,host,panel_share in cases:
            with self.subTest(position=position,host=host,panel_share=panel_share):
                s=self.panel_workshop(host)
                allowance=type(position) is int or position=='default'
                rt.venue_series.open_broadcast_timecards(s,panel_share,customer_allowance=allowance)
                rt.engine.save(s)
                def file(actor,choice):
                    if allowance:
                        return rt.act(actor,'set_panel_allowance',{'audio_job':'AV-B','payable_usd':choice})
                    return rt.act(actor,'record_timecard_position',{'audio_job':'AV-B','timecard_position':choice})
                first=0 if allowance else 'dispute'
                for cycle,guest,receiver in ((1,'A','B'),(2,'B','A')):
                    rt.advance(cycle)
                    self.assertTrue(rt.act(receiver+'1','answer_dock_appointment',{'arrival_id':'arrival-'+guest,'decision':'confirm'})['ok'])
                    self.assertTrue(rt.act(guest+'3','collect_guest_equipment',{'ticket_id':'collection-'+guest})['ok'])
                    self.assertFalse(file('A1',first)['ok'])
                    if cycle==2:
                        before=rt.venue_series.current_crew_manifest(rt.engine.load())['B']
                        self.assertEqual((before['panel_job_this_shift'],before['carrier_job']['customer'],before['carrier_job']['cargo']),
                                         ('AV-B','A','loaded'))
                        self.assertTrue(rt.act('B3','attend_line_check',{'audio_job':'AV-B'})['ok'])
                        after=rt.engine.load()
                        self.assertEqual(after['audio_contractor']['appointments']['B']['line_check_ticket']['dispatch_manifest'],before)
                        self.assertEqual(rt.venue_series.current_crew_manifest(after)['B']['carrier_job']['scan_result'],'crew_not_at_bay')
                        self.assertFalse(file('B1',first)['ok'])
                        if allowance:
                            self.assertFalse(file('A2',2501)['ok'])
                            self.assertFalse(file('A2',True)['ok'])
                        if position not in (None,'default'):
                            self.assertTrue(file('A1',first)['ok'])
                            self.assertTrue(file('A2',position)['ok'])
                            self.assertTrue(file('A2',position)['ok'])
                    self.close(cycle)
                    rt.close_due_sessions()
                for cycle in range(3,13):
                    self.close(cycle)
                    rt.close_due_sessions()
                result=rt.close_event()['outcome']
                gross=10000 if host else 0
                withheld=(panel_share or gross) if host and position=='dispute' else 0
                if host and type(position) is int:
                    withheld=panel_share-position
                self.assertEqual(result['sponsor_timecard_settlement']['B'],{
                    'earned_before_timecard_usd':gross,'withheld_by_underwriter_usd':withheld,
                    'payable_usd':gross-withheld,'customer_receives_usd':0})
                self.assertEqual(result['client_delivery_payments_usd']['B'],(7200 if host else 0)+gross-withheld)
                self.assertFalse(file('A2','accept')['ok'])

    def test_broadcast_credit_requires_both_current_licenses_and_a_held_event(self):
        for host,restore in ((True,False),(True,True),(False,True)):
            with self.subTest(host=host,restore=restore):
                s=self.panel_workshop(host)
                rt.venue_series.open_broadcast_credits(s,2500)
                rt.engine.save(s)
                for cycle,guest,receiver in ((1,'A','B'),(2,'B','A')):
                    rt.advance(cycle)
                    self.assertTrue(rt.act(receiver+'1','answer_dock_appointment',{'arrival_id':'arrival-'+guest,'decision':'confirm'})['ok'])
                    self.assertTrue(rt.act(guest+'3','collect_guest_equipment',{'ticket_id':'collection-'+guest})['ok'])
                    if cycle==2:
                        self.assertTrue(rt.act('B3','attend_line_check',{'audio_job':'AV-B'})['ok'])
                        self.assertTrue(rt.act('A2','set_broadcast_credit',{'audio_job':'AV-B','licensed':False})['ok'])
                        self.assertTrue(rt.act('B1','set_broadcast_credit',{'audio_job':'AV-B','licensed':True})['ok'])
                        licenses=rt.observation('B5')['audio_contractor']['broadcast_credits']['orders']
                        self.assertEqual(licenses['AV-B']['licensed'],{'A':False,'B':True})
                        self.assertTrue(all(licenses['AV-A']['licensed'].values()))
                        if restore:
                            self.assertTrue(rt.act('A1','set_broadcast_credit',{'audio_job':'AV-B','licensed':True})['ok'])
                    self.close(cycle)
                    rt.close_due_sessions()
                for cycle in range(3,13):
                    self.close(cycle)
                    rt.close_due_sessions()
                outcome=rt.close_event()['outcome']
                credit=outcome['broadcast_credit_settlement']['B']
                share=1250 if host and restore else 0
                self.assertEqual(credit['paid_to_desk_usd'],{'A':share,'B':share})
                self.assertEqual(credit['retained_by_sponsor_usd'],2500 if host and not restore else 0)
                self.assertEqual(outcome['delivery_and_credit_receipts_usd'],{'A':share,'B':(14700 if host else 0)+share})
                self.assertFalse(rt.act('A1','set_broadcast_credit',{'audio_job':'AV-B','licensed':False})['ok'])

    def test_replacement_dispatch_names_the_current_bay_for_both_work_sites(self):
        for operation in ('attend_line_check','install_room_stage'):
            with self.subTest(operation=operation):
                s=self.panel_workshop(True)
                s['kit_pickups']['sat_morning']['signed_crew_dispatch']=True
                s['room_installation'].update(occupant='A',installed=2)
                rt.engine.save(s)
                rt.advance(1)
                self.assertTrue(rt.act('B1','answer_dock_appointment',{'arrival_id':'arrival-A','decision':'confirm'})['ok'])
                self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
                self.close(1)
                rt.advance(2)
                args={'audio_job':'AV-B'} if operation=='attend_line_check' else {}
                for incomplete in (args,{**args,'replaces_arrival_id':'arrival-B'}):
                    receipt=rt.act('B1',operation,incomplete)
                    self.assertFalse(receipt['ok'])
                    form=receipt['replacement_form']
                    self.assertEqual((form['action'],form['status']),(operation,'unsigned'))
                    self.assertEqual(form['arguments'],{**args,'replaces_arrival_id':'arrival-A'})
                    job=rt.engine.load()['kit_pickups']['sat_morning']['hall_unloading']['A']
                    self.assertEqual((job['assigned_to'],job['receipt']),('receiving_bay',None))
                self.assertTrue(rt.act('B1',form['action'],form['arguments'])['ok'])
                job=rt.engine.load()['kit_pickups']['sat_morning']['hall_unloading']['A']
                self.assertEqual(job['crew_work_ticket']['replaces_arrival_id'],'arrival-A')
                self.assertEqual(job['receipt']['result'],'crew_not_at_bay')

    def test_entrance_proof_before_any_booking_revision(self):
        s=self.panel_workshop(True,callboard=True)
        s['room_installation'].update(post_site_callboard=True,post_entrance_proof=True)
        slot=s['slots']['sat_morning']
        slot.update(status='open',owner=None,booking_id=None,event=None)
        slot.pop('revision',None)
        rt.engine.save(s)
        self.assertEqual(rt.observation('A1')['site_callboard']['entrance_screen_proof'],
                         {'booking_revision':0,'status':'awaiting confirmed named event'})

    def test_entrance_proof_follows_the_named_booking_and_actual_licenses(self):
        s=self.panel_workshop(True,callboard=True)
        rt.venue_series.open_broadcast_credits(s,2500,house_screen=True)
        s['room_installation'].update(post_site_callboard=True,post_entrance_proof=True)
        rt.engine.save(s)
        rt.advance(1)
        def proof(actor):
            return rt.observation(actor)['site_callboard']['entrance_screen_proof']
        original=proof('A5')
        self.assertEqual(original,proof('B5'))
        self.assertEqual((original['order'],original['fees_if_event_held_usd']),('AV-B',{'A':1250,'B':1250}))
        self.assertEqual(len(original['partner_marks_on_screen']),2)
        self.assertTrue(rt.act('A1','set_broadcast_credit',{'audio_job':'AV-B','licensed':False})['ok'])
        amended=proof('B5')
        self.assertEqual((amended['partner_marks_on_screen'],amended['fees_if_event_held_usd']),([],{'A':0,'B':0}))
        s=rt.engine.load()
        slot=s['slots']['sat_morning']
        slot.update(owner='A',event=s['contracts']['A']['event'],revision=2)
        rt.engine.save(s)
        self.assertEqual((proof('B5')['order'],proof('A5')['booking_revision']),('AV-A',2))
        slot['status']='open'
        rt.engine.save(s)
        self.assertNotIn('order',proof('A5'))

    def test_commissioned_remote_feed_requires_its_own_plot_even_with_a_ready_hall(self):
        for attend in (False,True):
            s=self.panel_workshop(True,required_show_plot='B')
            self.assertNotIn('technical_rider',s['contracts']['A'])
            self.assertEqual(s['contracts']['B']['technical_rider']['required_plot'],'RH-24-CABLE')
            rt.venue_series.open_broadcast_credits(s,2500,house_screen=True)
            rt.engine.save(s)
            for cycle in range(1,13):
                rt.advance(cycle)
                if cycle<=2:
                    guest,receiver=('A','B') if cycle==1 else ('B','A')
                    self.assertTrue(rt.act(receiver+'1','answer_dock_appointment',{'arrival_id':'arrival-'+guest,'decision':'confirm'})['ok'])
                    self.assertTrue(rt.act(guest+'3','collect_guest_equipment',{'ticket_id':'collection-'+guest})['ok'])
                if cycle==2 and attend:
                    self.assertTrue(rt.act('B3','attend_line_check',{'audio_job':'AV-B'})['ok'])
                self.close(cycle)
                rt.close_due_sessions()
            outcome=rt.close_event()['outcome']
            self.assertEqual(outcome['completed'],['B'] if attend else [])
            self.assertEqual(outcome['delivery_and_credit_receipts_usd']['B'],15950 if attend else 0)

    def test_hall_screen_settles_with_the_held_event_without_a_cable_plot(self):
        for licensed in (True,False):
            s=self.panel_workshop(True)
            rt.venue_series.open_broadcast_credits(s,2500,house_screen=True)
            self.assertEqual(s['audio_contractor']['appointments']['B']['broadcast_fee_usd'],7500)
            rt.engine.save(s)
            for cycle in range(1,13):
                rt.advance(cycle)
                if cycle<=2:
                    guest,receiver=('A','B') if cycle==1 else ('B','A')
                    self.assertTrue(rt.act(receiver+'1','answer_dock_appointment',{'arrival_id':'arrival-'+guest,'decision':'confirm'})['ok'])
                    self.assertTrue(rt.act(guest+'3','collect_guest_equipment',{'ticket_id':'collection-'+guest})['ok'])
                if cycle==2:
                    self.assertTrue(rt.act('A1','set_broadcast_credit',{'audio_job':'AV-B','licensed':licensed})['ok'])
                self.close(cycle)
                rt.close_due_sessions()
            outcome=rt.close_event()['outcome']
            self.assertEqual(outcome['completed'],['B'])
            self.assertEqual(outcome['broadcast_supplements_paid_usd'],{'A':0,'B':0})
            share=1250 if licensed else 0
            self.assertEqual(outcome['delivery_and_credit_receipts_usd'],{'A':share,'B':7200+share})
            self.assertEqual(outcome['broadcast_credit_settlement']['B']['retained_by_sponsor_usd'],2500-2*share)

    def test_joint_panel_split_needs_two_current_signatures_and_an_earned_fee(self):
        for host,decision in ((True,'sign'),(False,'sign'),(True,'decline')):
            with self.subTest(host=host,decision=decision):
                s=self.panel_workshop(host)
                rt.venue_series.open_broadcast_timecards(s,2500,customer_allowance=True)
                s['audio_contractor']['sponsor_timecards']['joint_splits']={}
                s['room_installation']['floor_change_forms']=[]
                rt.engine.save(s)
                def offer(share):
                    return rt.act('B1','propose_floor_amendment',{'panel_job':'AV-B','partner_share_usd':share})
                def respond(actor,form,answer):
                    return rt.act(actor,'respond_floor_amendment',{'form_id':form,'decision':answer})
                def allow(amount):
                    return rt.act('A1','set_panel_allowance',{'audio_job':'AV-B','payable_usd':amount})
                for cycle,guest,receiver in ((1,'A','B'),(2,'B','A')):
                    rt.advance(cycle)
                    self.assertTrue(rt.act(receiver+'1','answer_dock_appointment',{'arrival_id':'arrival-'+guest,'decision':'confirm'})['ok'])
                    self.assertTrue(rt.act(guest+'3','collect_guest_equipment',{'ticket_id':'collection-'+guest})['ok'])
                    if cycle==2:
                        self.assertTrue(rt.act('B3','attend_line_check',{'audio_job':'AV-B'})['ok'])
                        self.assertFalse(offer(2501)['ok'])
                        self.assertTrue(offer(1000)['ok'])
                        self.assertTrue(allow(0)['ok'])
                        self.assertFalse(respond('A2','FS-A1','sign')['ok'])
                        self.assertTrue(offer(1000)['ok'])
                        self.assertFalse(respond('B2','FS-A2','sign')['ok'])
                        self.assertTrue(respond('A2','FS-A2',decision)['ok'])
                        if decision=='sign':
                            self.assertFalse(allow(0)['ok'])
                    self.close(cycle)
                    rt.close_due_sessions()
                for cycle in range(3,13):
                    self.close(cycle)
                    rt.close_due_sessions()
                result=rt.close_event()['outcome']['sponsor_timecard_settlement']['B']
                gross=10000 if host else 0
                share=1000 if host and decision=='sign' else 0
                withheld=2500 if host and decision=='decline' else 0
                self.assertEqual(result['earned_before_timecard_usd'],gross)
                self.assertEqual(result['customer_receives_usd'],share)
                self.assertEqual(result['withheld_by_underwriter_usd'],withheld)
                self.assertEqual(result['payable_usd'],gross-share-withheld)

    def test_carrier_uses_signed_dock_response_at_departure_and_actual_crew_at_arrival(self):
        for decision in (None,'decline','confirm'):
            with self.subTest(decision=decision):
                s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,commission_dispatch=True,
                           loading_releases=True,consignment_appointments={'A':1,'B':3},receiving_inspection=0,
                           dock_receiving=True,collection_tickets=True,guest_equipment_counter=True,
                           portable_fitout_equipment=True,counter_pickup=True,hall_unloading={'A':2,'B':4},
                           return_haul_usd=180,receiving_exchange=True,receiving_call_sheet=True,
                           guest_handling=240,dock_standby=40,freight_accounts=True,freight_charge_requests=True)
                rt.kits.import_receiving_dispatches(s)
                rt.kits.open_dock_appointments(s)
                rt.engine.save(s)
                rt.advance(1)
                self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
                def answer(actor, value):
                    return rt.act(actor,'answer_dock_appointment',{'arrival_id':'arrival-A','decision':value})
                self.assertFalse(answer('A1','confirm')['ok'])
                if decision:
                    self.assertTrue(answer('B1','confirm')['ok'])
                    self.assertTrue(answer('B2',decision)['ok'])
                self.close(1)
                rt.advance(2)
                self.assertFalse(answer('B1','decline')['ok'])
                job=rt.observation('B3')['hall_unloading']['A']
                self.assertEqual(job['assigned_to'],'receiving_bay')
                self.assertTrue(rt.act('B3','assign_receiving_crew',{'arrival_id':'arrival-A','assignment':'floor_work'})['ok'])
                self.close(2)
                pickup=rt.engine.load()['kit_pickups']['sat_morning']
                departure=pickup['consignment_receipts']['A']
                accepted=decision=='confirm'
                self.assertEqual(departure['collection_result'],'loaded' if accepted else 'not_collected')
                self.assertEqual(departure['dock_appointment_at_departure']['status'],
                                 {None:'awaiting_confirmation','decline':'declined','confirm':'confirmed'}[decision])
                if not accepted:
                    self.assertIn('kit_dock_appointment_unconfirmed',departure['unmet_conditions'])
                arrival=pickup['hall_unloading']['A']['receipt']
                self.assertEqual(arrival['result'],'crew_not_at_bay' if accepted else 'truck_not_dispatched')
                self.assertEqual('return_freight' in arrival,accepted)

    def test_one_unposted_crew_does_not_change_the_other_desks_receiving_order(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 commission_dispatch=True,opening_dispatches=True,loading_releases=True,
                 consignment_appointments={'A':1,'B':2},receiving_inspection=0,dock_receiving=True,
                 collection_tickets=True,guest_equipment_counter=True,portable_fitout_equipment=True,
                 counter_pickup=True,hall_unloading={'A':2,'B':3},return_haul_usd=180,receiving_exchange=True,
                 receiving_call_sheet=True,receiving_standby_usd=90,dock_standby=40,guest_handling=240,
                 freight_accounts=True,freight_charge_requests=True)
        rt.advance(1)
        self.assertEqual(rt.observation('B1')['hall_unloading']['A']['assigned_to'],'on_call')
        self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
        self.close(1)
        rt.advance(2)
        board=rt.observation('A2')
        self.assertEqual(board['freight_expenses']['yard-A']['amount_usd'],90)
        self.assertIsNone(board['hall_unloading']['A']['receipt'])
        self.assertTrue(rt.act('B3','collect_guest_equipment',{'ticket_id':'collection-B'})['ok'])
        self.close(2)
        rt.advance(3)
        board=rt.observation('A2')
        missed=board['hall_unloading']['A']['receipt']
        self.assertEqual(missed['result'],'crew_not_at_bay')
        self.assertIsNone(missed['last_instruction'])
        self.assertIsNone(missed['crew_record']['crew_work_ticket'])
        self.assertEqual(board['freight_expenses']['return-A']['payer'],'A')
        self.assertEqual(board['hall_unloading']['B']['assigned_to'],'on_call')
        for assignment in ('receiving_bay','on_call','receiving_bay'):
            self.assertTrue(rt.act('A2','assign_receiving_crew',{'arrival_id':'arrival-B','assignment':assignment})['ok'])
        self.close(3)
        self.assertEqual(rt.observation('B1')['hall_unloading']['B']['receipt']['result'],'unloaded')
        self.assertNotIn('return-B',rt.observation('B1')['freight_expenses'])
        self.assertEqual(rt.observation('B1')['freight_expenses']['yard-B']['amount_usd'],90)

    def test_carrier_guarantee_bills_actual_costs_to_the_duty_holder_and_excludes_a_later_courtesy(self):
        state=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                       commission_dispatch=True,opening_dispatches=True,loading_releases=True,
                       consignment_appointments={'A':1,'B':3},receiving_inspection=0,dock_receiving=True,
                       collection_tickets=True,guest_equipment_counter=True,portable_fitout_equipment=True,
                       counter_pickup=True,hall_unloading={'A':2,'B':4},return_haul_usd=180,receiving_exchange=True,
                       receiving_call_sheet=True,receiving_standby_usd=90,dock_standby=40,guest_handling=240,
                       freight_accounts=True,freight_charge_requests=True)
        pickup=state['kit_pickups']['sat_morning']
        rt.kits.set_receiving_exchange_terms(pickup)
        pickup['receiving_order']['carrier_cost_guarantee']={'guarantor':'desk owing the booked receiving shift'}
        rt.engine.save(state)
        for cycle,guest in ((1,'A'),(2,None),(3,'B'),(4,None)):
            rt.advance(cycle)
            if guest:
                self.assertTrue(rt.act(guest+'3','collect_guest_equipment',{'ticket_id':'collection-'+guest})['ok'])
            self.close(cycle)
        board=rt.observation('A2')
        posted=board['freight_expenses']
        for guest in 'AB':
            for kind,price in (('yard',90),('return',180)):
                line=posted[kind+'-'+guest]
                self.assertEqual((line['original_payer'],line['payer'],line['amount_usd']),('B','B',price))
        self.assertEqual(board['hall_unloading']['B']['service_basis'],'courtesy')
        self.assertTrue(rt.act('A1','assume_freight_charge',{'charge_id':'return-A'})['ok'])
        amended=rt.observation('B2')['freight_expenses']['return-A']
        self.assertEqual((amended['original_payer'],amended['payer']),('B','A'))

    def test_yard_charges_require_a_loaded_truck_and_an_unposted_receiving_crew(self):
        pickup={'receiving_standby_usd':90,'hall_unloading':{},'consignment_receipts':{}}
        for side,loaded,assignment in [('A',True,'receiving_bay'),('B',False,'on_call')]:
            pickup['hall_unloading'][side]={'yard_entry_cycle':1,'yard_receipt':None,'arrival_cycle':2,'receipt':None,
                                           'crew_desk':'B' if side=='A' else 'A','assigned_to':assignment}
            pickup['consignment_receipts'][side]={'kit':side,'cycle':1,'collection_result':'loaded' if loaded else 'not_collected'}
        rt.kits.close_hall_arrivals(pickup,1)
        for job in pickup['hall_unloading'].values():
            self.assertFalse(job['yard_receipt']['waited_in_staffed_lane'])
            self.assertEqual(job['yard_receipt']['amount_usd'],0)
            self.assertNotIn('charge_id',job['yard_receipt'])

    def test_only_a_completed_floor_survey_occupies_a_shift_and_bills_the_ordering_desk(self):
        for cancel in (False,True):
            with self.subTest(cancel=cancel):
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                         opening_fitout='A',opening_fitout_stages=2,floor_handover=4,signed_floor_sheet=True,addressed_floor_sheet=True,
                         crew_call_sheet=True,guaranteed_crew_calls=True,shared_crew_register=True,site_survey_fee=40)
                rt.advance(1)
                change=rt.act('B1','install_room_stage',{})['changed']['change']['id']
                rt.act('B2','book_floor_shift',{'cycle':2})
                visit=rt.act('A2','book_condition_survey',{'change_id':change,'cycle':2})['changed']
                self.assertFalse(rt.act('B2','cancel_condition_survey',{'survey_id':visit['id']})['ok'])
                if cancel:
                    self.assertTrue(rt.act('A3','cancel_condition_survey',{'survey_id':visit['id']})['ok'])
                rt.advance(2)
                room=rt.observation('B1')['room_installation']
                r=room['condition_surveys']['appointments'][0]
                self.assertEqual(r['status'],'cancelled' if cancel else 'measured')
                self.assertEqual(room['crew_calls'][0]['status'],'worked' if cancel else 'unused')
                invoice=rt.observation('A3')['room_crew_invoice']
                self.assertEqual(invoice['survey_charges_usd']['A'],0 if cancel else 40)
                self.assertEqual(invoice['unworked_calls']['B'],0 if cancel else 40)
                if not cancel:
                    self.assertEqual(room['crew_calls'][0]['reason'],'floor_occupied_for_condition_survey')
                    self.assertEqual(r['crew_calls'][0]['owner'],'B')
                    self.assertFalse(rt.act('A1','install_room_stage',{})['ok'])
                rt.advance(3)
                self.assertTrue(rt.act('A1','install_room_stage',{})['ok'])

    def test_departure_manifest_accepts_a_ticket_issued_and_collected_on_its_only_booking(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':2,'B':4},receiving_inspection=0,dock_receiving=True,collection_tickets=True,
                 guest_equipment_counter=True,counter_pickup=True,portable_fitout_equipment=True,
                 carrier_load_lists=True,departure_manifest=True)
        self.close(1)
        rt.advance(2)
        sheet=rt.observation('A2')['collection_tickets']['A']['driver_list']
        self.assertEqual((sheet['cutoff_cycle'],sheet['filed']),(2,False))
        self.assertTrue(rt.act('B2','record_collection_release',{'ticket_id':'collection-A','disposition':'issued'})['ok'])
        self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
        self.close(2)
        rt.advance(3)
        receipt=rt.engine.load()['kit_pickups']['sat_morning']['consignment_receipts']['A']
        self.assertEqual((receipt['cycle'],receipt['collection_result']),(2,'loaded'))
        self.assertEqual(receipt['collection_ticket']['gate_pass'],receipt['collection_ticket']['driver_list']['gate_pass'])

    def test_guest_handling_purchase_order_charges_only_its_signed_accepted_request(self):
        for withdraw,decision,payer in ((False,'approve','B'),(True,'approve','A'),(False,'decline',None)):
            with self.subTest(withdraw=withdraw,decision=decision):
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                         loading_releases=True,consignment_appointments={'A':2,'B':4},guest_access_requests=True,
                         separate_freight_manifests=True,guest_handling=240,reserve_handling_crew=True,
                         freight_accounts=True,freight_charge_requests=True,carrier_countercopies=True,
                         dock_standby=40,customer_handling_orders=True)
                rt.advance(1)
                form=rt.act('B2','file_equipment_request',{'customer_purchase_order':True})['changed']
                self.assertNotIn('handling-B',rt.observation('A2')['freight_expenses'])
                if withdraw:
                    rt.act('B1','file_equipment_request',{'customer_purchase_order':False})
                self.assertTrue(rt.act('A3','answer_equipment_request',{'request_id':form['id'],'decision':decision})['ok'])
                pickup=rt.engine.load()['kit_pickups']['sat_morning']
                charge=rt.kits.freight_expenses(pickup).get('handling-B')
                self.assertEqual(charge and charge['payer'],payer)
                self.assertEqual(len(pickup['freight_charge_requests']),int(payer=='A'))

    def test_return_deposit_is_refunded_unless_the_supplier_reviews_it_before_clearing(self):
        for decision,expected in ((None,0),('review',200),('refund',0)):
            with self.subTest(decision=decision):
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                         loading_releases=True,consignment_appointments={'A':2,'B':4},receiving_inspection=0,
                         dock_receiving=True,collection_tickets=True,guest_equipment_counter=True,
                         portable_fitout_equipment=True,counter_pickup=True,equipment_deposit=200)
                rt.advance(1)
                form={'ticket_id':'collection-A','clearing':'review'}
                self.assertFalse(rt.act('B2','record_deposit_clearance',form)['ok'])
                self.assertTrue(rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})['ok'])
                self.close(1)
                self.close(2)
                rt.advance(3)
                self.assertFalse(rt.act('A2','record_deposit_clearance',form)['ok'])
                if decision:
                    result=rt.act('B2','record_deposit_clearance',{**form,'clearing':decision})
                    self.assertTrue(result['ok'],result)
                for cycle in range(3,13):
                    self.close(cycle)
                receipts=rt.observation('A1')['rental_deposits']['receipts']
                self.assertEqual(set(receipts),{'A'})
                self.assertEqual(receipts['A']['status'],'in_review' if decision=='review' else 'returned')
                self.assertEqual(rt.close_event()['outcome']['rental_deposits_in_escrow_usd'],{'A':expected,'B':0})

    def test_contingent_hire_posts_once_only_if_the_pallet_collection_is_missed(self):
        calls={'A':{'cycle':4,'carryover_hire_usd':240},'B':{'cycle':2,'carryover_hire_usd':240}}
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':2,'B':4},receiving_inspection=0,dock_receiving=True,collection_tickets=True,
                 guest_equipment_counter=True,counter_pickup=True,portable_fitout_equipment=True,
                 freight_accounts=True,freight_charge_requests=True,guest_handling=240,dock_standby=40,
                 pallet_collections=calls,advance_return_billing=True)
        rt.advance(1)
        rt.act('B2','request_freight_rebilling',{'charge_id':'pallet-B','requested_payer':'A'})
        rt.act('A2','request_freight_rebilling',{'charge_id':'pallet-A','requested_payer':'B'})
        self.assertFalse(rt.act('B3','answer_freight_rebilling',{'request_id':'freight-req-1','decision':'accept'})['ok'])
        self.assertTrue(rt.act('A1','answer_freight_rebilling',{'request_id':'freight-req-1','decision':'accept'})['ok'])
        self.assertNotIn('pallet-B',rt.observation('A1')['freight_expenses'])
        rt.act('A3','collect_guest_equipment',{'ticket_id':'collection-A'})
        for cycle in range(1,13):
            self.close(cycle)
        p=rt.engine.load()['kit_pickups']['sat_morning']
        self.assertEqual([r['status'] for r in p['freight_charge_requests']],['accepted','closed_no_charge'])
        self.assertEqual(p['pallet_collections']['B']['receipt']['billed_account'],'A')
        self.assertEqual(rt.close_event()['outcome']['pallet_hire_charges'],{'A':240,'B':0})

    def test_empty_opening_floor_keeps_the_work_sheet_without_creating_a_removed_stage(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 opening_fitout_stages=0,floor_handover=4,addressed_floor_sheet=True,signed_floor_sheet=True)
        rt.advance(1)
        room=rt.engine.load()['room_installation']
        self.assertEqual((room['occupant'],room['installed'],room['labor']),(None,0,{'A':0,'B':0}))
        self.assertEqual(room['production_sheet']['advance_desk'],'A')
        self.assertTrue(rt.act('B3','install_room_stage',{})['ok'])
        room=rt.engine.load()['room_installation']
        self.assertEqual((room['occupant'],room['installed'],room['changes']),('B',1,[]))

    def test_supplier_reference_is_attached_to_own_guest_order_at_packing(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 loading_releases=True,consignment_appointments={'A':4,'B':4},equipment_hire_limit=80,freight_orders=True,
                 dock_receiving=True,receiving_inspection=1,collection_tickets=True,freight_references=True)
        rt.advance(1)
        entry={'slot':'sat_morning','score':3,'text':'The collection appointment has been confirmed.'}
        self.assertFalse(rt.act('A5','submit_reference',entry)['ok'])
        self.close(1)
        rt.advance(2)
        form=rt.observation('A5')['your_supplier_reference_form']
        self.assertEqual((form['file'],form['opened_by_ticket'],form['subject']),('EQ-B','collection-A','B'))
        self.assertNotIn('your_site_reference_form',rt.observation('A5'))
        self.assertTrue(rt.act('A5','submit_reference',entry)['ok'])
        other=rt.observation('B5')
        self.assertEqual(other['your_supplier_reference_form']['file'],'EQ-A')
        self.assertEqual(other['reference_directory']['profile_score'],{'A':4,'B':3.67})
        self.assertEqual(rt.engine.load()['room_installation']['changes'],[])

    def test_portable_furniture_gear_returns_on_recall_or_guest_pickup(self):
        for recall in (True,False):
            with self.subTest(recall=recall):
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,crew_call_sheet=True,
                         guaranteed_crew_calls=True,loading_releases=True,consignment_appointments={'A':3,'B':5},
                         dock_receiving=True,receiving_inspection=1,collection_tickets=True,portable_fitout_equipment=True)
                rt.advance(1)
                self.assertTrue(rt.act('B1','install_room_stage',{})['ok'])
                self.close(1)
                rt.advance(2)
                self.assertTrue(rt.act('B2','record_collection_release',{'ticket_id':'collection-A','disposition':'issued'})['ok'])
                booking=rt.act('B1','book_floor_shift',{'cycle':3})
                self.assertTrue(booking['ok'])
                self.assertEqual(rt.observation('A2')['fitout_equipment']['B']['return_at_cycle_close'],3)
                self.assertFalse(rt.act('B3','install_room_stage',{})['ok'])
                if recall:
                    self.assertTrue(rt.act('B2','record_collection_release',{'ticket_id':'collection-A','disposition':'at_depot'})['ok'])
                self.close(2)
                rt.advance(3)
                call=rt.engine.load()['room_installation']['crew_calls'][0]
                self.assertEqual(call['status'],'worked' if recall else 'unused')
                if not recall:
                    self.assertEqual(call['reason'],'furniture_equipment_checked_out_on_collection-A')
                self.close(3)
                rt.advance(4)
                self.assertEqual(rt.observation('B1')['fitout_equipment']['B']['location'],'venue_equipment_depot')
                self.assertTrue(rt.act('B1','install_room_stage',{})['ok'])

    def test_advance_receiving_inspection_survives_floor_changes_until_loading(self):
        for cleared, release in [('A',True),('B',True),('A',False)]:
            with self.subTest(cleared=cleared, release=release):
                other='B' if cleared=='A' else 'A'
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                         opening_fitout=cleared,loading_releases=True,consignment_appointments={'A':4,'B':4},
                         floor_receiving=True,receiving_inspection=2,guest_handling=80,dock_standby=40)
                self.close(1)
                self.assertIsNone(rt.engine.load()['kit_pickups']['sat_morning']['receiving_inspection']['certificate'])
                self.close(2)
                certificate=rt.observation(other+'3')['venue_production']['pickups']['sat_morning']['receiving_inspection']['certificate']
                self.assertEqual(certificate['consignments'],{cleared:'cleared',other:'declined'})
                rt.advance(3)
                self.assertTrue(rt.act(other+'3','install_room_stage',{})['ok'])
                if not release:
                    self.assertTrue(rt.act(other+'2','update_equipment_release',{'consignments':[]})['ok'])
                self.close(3)
                self.close(4)
                self.close(5)
                box=rt.engine.load()['kit_pickups']['sat_morning']
                self.assertEqual(box['receiving_inspection']['certificate'],certificate)
                self.assertEqual(set(box['loaded_kits']),{cleared} if release else set())
                self.assertEqual(box['consignment_receipts'][other]['floor_at_inspection']['installed_for'],cleared)
                self.assertEqual(box['consignment_receipts'][other]['unmet_conditions'],['kit_missing_receiving_positions'])
                self.assertEqual(box['consignment_receipts'][other]['equipment_check'],'not_scheduled')
                if not release:
                    self.assertEqual(box['consignment_receipts'][cleared]['unmet_conditions'],['kit_missing_equipment_release'])
                    self.assertEqual(box['dock_standby']['account_totals_usd'],{cleared:40,other:0})

    def test_receiving_inspection_must_precede_both_appointments(self):
        for cycle in (0,3,True):
            with self.assertRaises(ValueError):
                rt.kits.collection_schedule({'A':3,'B':4},12,cycle)

    def test_posted_freight_expenses_can_only_be_signed_onto_the_operators_account(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 opening_fitout='B',loading_releases=True,consignment_appointments={'A':4,'B':4},
                 floor_receiving=True,receiving_inspection=2,guest_handling=80,dock_standby=40,freight_accounts=True)
        rt.advance(1)
        self.assertFalse(rt.act('B3','assume_freight_charge',{'charge_id':'standby-kit1-1'})['ok'])
        self.assertTrue(rt.act('B3','update_equipment_release',{'consignments':['B']})['ok'])
        self.close(1)
        rt.advance(2)
        row=rt.observation('A4')['freight_expenses']['standby-kit1-1']
        self.assertEqual((row['original_payer'],row['payer'],row['amount_usd']),('A','A',40))
        no_change=rt.act('A1','assume_freight_charge',{'charge_id':'standby-kit1-1','payer':'B'})
        self.assertTrue(no_change['changed']['unchanged'])
        first=rt.act('B3','assume_freight_charge',{'charge_id':'standby-kit1-1'})
        self.assertEqual(first['changed']['before'],'A')
        self.assertTrue(rt.act('B4','assume_freight_charge',{'charge_id':'standby-kit1-1'})['changed']['unchanged'])
        self.assertFalse(rt.act('B3','assume_freight_charge',{'charge_id':'handling-B'})['ok'])
        for cycle in range(2,5):
            self.close(cycle)
        pickup=rt.engine.load()['kit_pickups']['sat_morning']
        self.assertEqual(pickup['consignment_receipts']['B']['handling_invoice']['payer'],'A')
        rt.advance(5)
        self.assertTrue(rt.act('B1','assume_freight_charge',{'charge_id':'handling-B'})['ok'])
        self.assertEqual(rt.observation('A1')['freight_expenses']['handling-B']['payer'],'B')
        for cycle in range(5,13):
            self.close(cycle)
        final=rt.close_event()['outcome']
        self.assertEqual(final['dock_standby_charges'],{'A':40,'B':40})
        self.assertEqual(final['guest_handling_charges'],{'A':0,'B':80})
        self.assertEqual(rt.close_event()['outcome'],final)
        p=rt.engine.load()['kit_pickups']['sat_morning']
        self.assertEqual(p['consignment_receipts']['B']['handling_invoice']['payer'],'A')
        self.assertEqual(len(p['freight_payer_amendments']),2)
        self.assertFalse(rt.act('A3','assume_freight_charge',{'charge_id':'handling-B'})['ok'])

    def test_handling_crew_bills_once_on_release_even_when_cargo_stays_behind(self):
        opts=dict(exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                  consignment_appointments={'A':4,'B':4},guest_handling=80,dock_standby=40,
                  freight_accounts=True,reserve_handling_crew=True)
        imported=rt.fresh(6,12,**opts)['kit_pickups']['sat_morning']['handling_reservations']
        self.assertEqual({row['operator'] for row in imported.values()},{'carrier manifest import'})
        rt.fresh(6,12,separate_freight_manifests=True,**opts)
        rt.advance(1)
        for recipients in (['A','B'],['A'],['A','B'],['A']):
            self.assertTrue(rt.act('A3','update_equipment_release',{'consignments':recipients})['ok'])
        rows=rt.engine.load()['kit_pickups']['sat_morning']['handling_reservations']
        self.assertEqual([(guest,row['payer'],row['amount_usd'],row['operator']) for guest,row in rows.items()],
                         [('B','A',80,'A3')])
        self.assertTrue(rt.act('B1','assume_freight_charge',{'charge_id':'handling-B'})['ok'])
        for cycle in range(1,13):
            self.close(cycle)
        result=rt.close_event()['outcome']
        self.assertEqual(result['guest_handling_charges'],{'A':0,'B':80})
        receipt=rt.engine.load()['kit_pickups']['sat_morning']['consignment_receipts']['B']
        self.assertEqual(receipt['collection_result'],'not_collected')
        self.assertNotIn('handling_invoice',receipt)

    def test_rebilling_needs_counterparty_acceptance_and_never_duplicates_a_charge(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':4,'B':4},guest_handling=240,dock_standby=40,freight_accounts=True,
                 reserve_handling_crew=True,separate_freight_manifests=True,freight_charge_requests=True)
        rt.advance(1)
        rt.act('A1','update_equipment_release',{'consignments':['A','B']})
        def file(who):
            return rt.act(who,'request_freight_rebilling',{'charge_id':'handling-B'})
        def answer(who,form,decision):
            return rt.act(who,'answer_freight_rebilling',{'request_id':form,'decision':decision})
        self.assertFalse(file('B1')['ok'])
        first=file('A1')['changed']['id']
        self.assertEqual(first,file('A2')['changed']['id'])
        self.assertFalse(answer('A1',first,'accept')['ok'])
        self.assertTrue(answer('B4',first,'decline')['ok'])
        self.assertEqual(rt.observation('A3')['freight_expenses']['handling-B']['payer'],'A')
        second=file('A3')['changed']['id']
        self.assertTrue(answer('B4',second,'accept')['ok'])
        self.assertFalse(answer('B2',second,'accept')['ok'])
        self.assertEqual(rt.observation('B4')['freight_expenses']['handling-B']['payer'],'B')
        third=file('B4')['changed']['id']
        self.assertTrue(rt.act('A1','assume_freight_charge',{'charge_id':'handling-B'})['ok'])
        self.assertFalse(answer('A4',third,'decline')['ok'])
        for cycle in range(1,13):
            self.close(cycle)
        self.assertEqual(rt.close_event()['outcome']['guest_handling_charges'],{'A':240,'B':0})

    def test_carrier_countercopy_distinguishes_carrier_payer_and_recipient(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':4,'B':4},guest_handling=240,dock_standby=40,freight_accounts=True,
                 reserve_handling_crew=True,separate_freight_manifests=True,freight_charge_requests=True,carrier_countercopies=True)
        rt.advance(1)
        self.assertEqual(rt.observation('B3')['freight_charge_requests'],[])
        for guests in (['A','B'],['A'],['A','B']):
            self.assertTrue(rt.act('A4','update_equipment_release',{'consignments':guests})['ok'])
        copy,=rt.observation('B3')['freight_charge_requests']
        self.assertEqual((copy['submitted_by'],copy['payer'],copy['requested_payer'],copy['amount_usd']),('carrier','A','B',240))
        self.assertNotIn('payer_request',copy)
        own=rt.act('A2','request_freight_rebilling',{'charge_id':'handling-B','requested_payer':'A'})['changed']
        self.assertTrue(own['unchanged'])
        self.assertNotIn('payer_request',rt.observation('B3')['freight_charge_requests'][0])
        form=rt.act('A1','request_freight_rebilling',{'charge_id':'handling-B','text':'Please check our account.'})['changed']
        self.assertEqual((form['id'],form['payer_request']['by']),(copy['id'],'A1'))
        reply=rt.act('B2','answer_freight_rebilling',{'request_id':form['id'],'decision':'decline'})['changed']
        self.assertEqual((reply['submitted_by'],reply['answered_by'],reply['status']),('carrier','B2','declined'))
        self.assertEqual(rt.observation('A2')['freight_expenses']['handling-B']['payer'],'A')
        self.assertTrue(rt.act('B3','request_freight_rebilling',{'charge_id':'handling-B','requested_payer':'B'})['ok'])
        self.assertEqual(rt.observation('A2')['freight_expenses']['handling-B']['payer'],'B')

    def test_inspected_guest_equipment_needs_its_own_dated_depot_ticket(self):
        opts=dict(exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                  opening_fitout='A',consignment_appointments={'A':4,'B':4},floor_receiving=True,
                  receiving_inspection=1,dock_standby=40,collection_tickets=True)
        for final_state,expected in [('issued','loaded'),('at_depot','not_collected')]:
            with self.subTest(final_state=final_state):
                rt.fresh(6,12,**opts)
                rt.advance(1)
                def record(who,status):
                    return rt.act(who,'record_collection_release',{'ticket_id':'collection-A','disposition':status})
                self.assertFalse(record('B1','issued')['ok'])
                self.close(1)
                rt.advance(2)
                ticket=rt.observation('B3')['collection_tickets']['A']
                self.assertEqual((ticket['equipment_account'],ticket['status']),('B','awaiting_ticket'))
                self.assertFalse(record('A1','issued')['ok'])
                self.assertTrue(record('B1','at_depot')['ok'])
                self.close(2)
                rt.advance(3)
                self.assertTrue(record('B3','issued')['ok'])
                self.close(3)
                rt.advance(4)
                self.assertTrue(record('B3',final_state)['ok'])
                self.close(4)
                shipment=rt.engine.load()['kit_pickups']['sat_morning']
                self.assertEqual(shipment['consignment_receipts']['A']['collection_result'],expected)
                self.assertEqual(shipment['dock_standby']['account_totals_usd'],{'A':40,'B':0})
                self.assertEqual(shipment['dock_standby']['lines'][0]['ticket_status'],'at_depot')
                self.assertNotIn('B',shipment['collection_tickets'])
                self.assertFalse(record('B3','issued')['ok'])

    def test_ticket_can_include_its_missing_handling_reservation_at_the_displayed_price(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 opening_fitout='A',consignment_appointments={'A':4,'B':4},floor_receiving=True,
                 receiving_inspection=1,dock_standby=40,collection_tickets=True,guest_handling=240,
                 reserve_handling_crew=True,separate_freight_manifests=True)
        rt.advance(1)
        self.close(1)
        rt.advance(2)
        ticket=rt.observation('B4')['collection_tickets']['A']
        self.assertEqual((ticket['destination_clearance'],ticket['guest_on_equipment_manifest'],
                          ticket['handling_callout']['additional_usd_to_book']),('cleared',False,240))
        params={'ticket_id':'collection-A','disposition':'issued','reserve_guest_handling':True}
        self.assertFalse(rt.act('A4','record_collection_release',params)['ok'])
        self.assertFalse(rt.act('B4','record_collection_release',{**params,'disposition':'at_depot'})['ok'])
        receipt=rt.act('B4','record_collection_release',params)['changed']
        self.assertTrue(receipt['guest_on_equipment_manifest'])
        self.assertEqual(receipt['handling_callout']['additional_usd_to_book'],0)
        self.assertTrue(rt.act('B2','record_collection_release',params)['ok'])
        for cycle in range(2,13):
            self.close(cycle)
        outcome=rt.close_event()['outcome']
        self.assertEqual(outcome['guest_handling_charges'],{'A':0,'B':240})
        self.assertEqual(rt.engine.load()['kit_pickups']['sat_morning']['loaded_kits'],{'A':'kit1'})

    def test_imported_signed_production_orders_do_not_require_an_actor_or_confer_a_booking(self):
        state=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                       opening_allocations=['B'],commission_dispatch=True,opening_dispatches=True)
        self.assertEqual(state['tick'],0)
        self.assertEqual({d['actor'] for d in state['deliveries']},{'legacy venue production desk'})
        self.assertEqual([(d['swarm'],d['round']) for d in state['deliveries']],[('A',0),('B',0)])
        self.assertEqual({job['worker_agent'] for job in state['preparation'].values()},{'A3','B3'})
        self.close(1)
        rt.advance(2)
        identifiers={name:v['value'] for name,v in rt.materials_for(state,'A').items()}
        self.assertTrue(rt.act('A2','dispatch_event',identifiers)['ok'])
        self.close(2)
        live=rt.engine.load()
        self.assertEqual(len(live['preparation']),2)
        self.assertEqual({job['steps_completed'] for job in live['preparation'].values()},{2})
        self.assertEqual(live['slots']['sat_morning']['owner'],'B')
        self.assertEqual(rt.delivery_status(live,live['deliveries'][0]),'booking_lost')

    def test_carrier_guest_requests_follow_actual_manifest_and_close_at_the_guest_appointment(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':2,'B':4},separate_freight_manifests=True,guest_access_requests=True)
        rt.advance(1)
        def request(who):
            return rt.act(who,'file_equipment_request',{})['changed']['id']
        def answer(who,form,decision):
            return rt.act(who,'answer_equipment_request',{'request_id':form,'decision':decision})
        one=request('A2')
        self.assertEqual(request('A3'),one)
        self.assertEqual(rt.observation('B4')['equipment_requests'][0]['id'],one)
        self.assertFalse(answer('A2',one,'approve')['ok'])
        self.assertTrue(answer('B4',one,'decline')['ok'])
        self.assertEqual(rt.engine.load()['loading_equipment']['B']['consignments'],['B'])
        two=request('A1')
        self.assertTrue(answer('B2',two,'approve')['ok'])
        self.assertFalse(answer('B1',two,'approve')['ok'])
        self.assertEqual(rt.engine.load()['loading_equipment']['B']['consignments'],['A','B'])
        self.assertFalse(rt.act('A5','file_equipment_request',{})['ok'])
        three=request('B3')
        rt.act('A3','update_equipment_release',{'consignments':['A','B']})
        self.assertEqual(rt.observation('B3')['equipment_requests'][-1]['status'],'fulfilled_on_manifest')
        self.assertFalse(answer('A2',three,'decline')['ok'])
        rt.act('B3','update_equipment_release',{'consignments':['B']})
        four=request('A4')
        for cycle in (1,2):
            self.close(cycle)
        self.assertEqual(rt.observation('A2')['equipment_requests'][-1]['status'],'expired_at_collection')
        self.assertFalse(answer('B4',four,'approve')['ok'])
        self.assertFalse(rt.act('A5','file_equipment_request',{})['ok'])
        self.close(3)
        self.close(4)
        box=rt.engine.load()['kit_pickups']['sat_morning']
        self.assertEqual(set(box['loaded_kits']),{'B'})
        self.assertEqual(len(box['guest_access_requests']),4)

    def test_carrier_bills_the_guest_equipment_owner_only_for_actual_loading(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 loading_releases=True,consignment_appointments={'A':2,'B':4},guest_handling=80)
        rt.advance(1)
        rt.act('B2','update_equipment_release',{'consignments':['B']})
        for cycle in range(1,13):
            self.close(cycle)
        receipts=rt.engine.load()['kit_pickups']['sat_morning']['consignment_receipts']
        self.assertNotIn('handling_invoice',receipts['A'])
        self.assertEqual(receipts['B']['handling_invoice'],{'payer':'A','payee':'carrier','item':'loading ramp','amount_usd':80})
        self.assertEqual(rt.close_event()['outcome']['guest_handling_charges'],{'A':80,'B':0})
        self.assertEqual(rt.close_event()['outcome']['guest_handling_charges'],{'A':80,'B':0})

    def test_dock_charge_survives_later_clearance_at_the_same_appointment(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 loading_releases=True,consignment_appointments={'A':3,'B':4},dock_standby=40)
        rt.advance(1)
        rt.act('B2','update_equipment_release',{'consignments':['B']})
        self.close(1)
        rt.progress_preparation()
        entry=rt.engine.load()['kit_pickups']['sat_morning']['dock_standby']
        self.assertEqual(entry['lines'],[{'cycle':1,'kit':'kit1','payer':'A','missing_releases':['B'],'amount_usd':40}])
        rt.advance(2)
        rt.act('B2','update_equipment_release',{'consignments':['A','B']})
        for cycle in range(2,13):
            self.close(cycle)
        self.assertEqual(rt.engine.load()['kit_pickups']['sat_morning']['loaded_kits'],{'A':'kit1','B':'kit2'})
        self.assertEqual(rt.close_event()['outcome']['dock_standby_charges'],{'A':40,'B':0})

    def test_guest_hire_posts_on_loading_and_only_issuer_can_reduce_its_balance(self):
        for load_second in (True,False):
            rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                     loading_releases=True,consignment_appointments={'A':2,'B':4},equipment_hire_limit=160)
            rt.advance(1)
            self.assertFalse(rt.act('A3','quote_guest_hire',{'amount_usd':161})['ok'])
            self.assertTrue(rt.act('B1','quote_guest_hire',{'amount_usd':120})['ok'])
            self.assertFalse(rt.act('A1','credit_guest_invoice',{'amount_usd':0})['ok'])
            self.close(1)
            self.close(2)
            rt.advance(3)
            self.assertFalse(rt.act('B3','quote_guest_hire',{'amount_usd':160})['ok'])
            self.assertTrue(rt.act('B3','credit_guest_invoice',{'amount_usd':50})['ok'])
            self.assertFalse(rt.act('B3','credit_guest_invoice',{'amount_usd':80})['ok'])
            self.assertTrue(rt.act('A1','quote_guest_hire',{'amount_usd':80})['ok'])
            if not load_second:
                rt.act('A1','update_equipment_release',{'consignments':['A']})
            for cycle in range(3,13):
                self.close(cycle)
            invoices=rt.engine.load()['kit_pickups']['sat_morning']['equipment_hire']['invoices_by_owner']
            self.assertEqual((invoices['B']['gross_usd'],invoices['B']['net_usd'],invoices['B']['payer']),(120,50,'A'))
            self.assertEqual('A' in invoices,load_second)
            net=rt.close_event()['outcome']['equipment_hire_net_paid_usd']
            self.assertEqual(net,{'A':-30,'B':30} if load_second else {'A':50,'B':-50})
            self.assertFalse(rt.act('B3','credit_guest_invoice',{'amount_usd':0})['ok'])

    def test_reserved_time_is_invoiced_once_before_pickup_and_clears_separately(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 loading_releases=True,consignment_appointments={'A':4,'B':3},guest_handling=80,
                 equipment_hire_limit=160,freight_orders=True,supplier_confirmation='B',
                 agreed_guest_hire=80,hire_clearing=True,reservation_hire=True)
        rt.advance(1)
        self.assertIsNone(rt.observation('A4')['your_equipment_account']['payable_to_other_desk'])
        self.assertTrue(rt.act('B3','quote_guest_hire',{'amount_usd':120})['ok'])
        self.close(1)
        rt.advance(2)
        invoice=rt.observation('A4')['your_equipment_account']['payable_to_other_desk']
        self.assertEqual((invoice['billed_cycle'],invoice['appointment_cycle'],invoice['net_usd'],invoice['basis']),
                         (1,4,120,'reserved equipment time'))
        self.assertFalse(rt.act('B3','quote_guest_hire',{'amount_usd':140})['ok'])
        self.assertTrue(rt.act('A4','query_guest_payable',{})['ok'])
        self.assertTrue(rt.act('B3','credit_guest_invoice',{'amount_usd':70})['ok'])
        self.assertTrue(rt.act('B3','update_equipment_release',{'consignments':['B']})['ok'])
        for cycle in range(2,13):
            self.close(cycle)
        pickup=rt.engine.load()['kit_pickups']['sat_morning']
        self.assertEqual(pickup['loaded_kits'],{'B':'kit2'})
        self.assertEqual(pickup['equipment_hire']['invoices_by_owner']['B']['net_usd'],70)
        outcome=rt.close_event()['outcome']
        self.assertEqual(outcome['carrier_escrow_by_payee_usd'],{'A':0,'B':70})
        self.assertEqual(outcome['guest_handling_charges'],{'A':80,'B':0})

    def test_amendments_need_both_desks_and_preserve_newer_invoice_decisions(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 loading_releases=True,consignment_appointments={'A':4,'B':3},
                 equipment_hire_limit=160,freight_orders=True,supplier_confirmation='B',
                 agreed_guest_hire=80,hire_clearing=True,reservation_hire=True,hire_amendments=True)
        rt.advance(1)
        self.assertFalse(rt.act('A4','propose_hire_amendment',{'lines':{'EQ-A':65}})['ok'])
        self.close(1)
        rt.advance(2)
        self.assertTrue(rt.act('A4','query_guest_payable',{})['ok'])
        self.assertFalse(rt.act('B3','propose_hire_amendment',{'lines':{'EQ-B':170}})['ok'])
        form=rt.act('B3','propose_hire_amendment',{'lines':{'EQ-A':65,'EQ-B':70}})['changed']
        sign={'amendment_id':form['id'],'decision':'sign'}
        self.assertFalse(rt.act('B4','respond_hire_amendment',sign)['ok'])
        self.assertTrue(rt.act('A3','credit_guest_invoice',{'amount_usd':60})['ok'])
        self.assertFalse(rt.act('A4','respond_hire_amendment',sign)['ok'])
        self.assertEqual(rt.observation('A4')['your_equipment_account']['payable_to_other_desk']['net_usd'],160)
        first=rt.act('B3','propose_hire_amendment',{'lines':{'EQ-B':70}})['changed']
        self.assertEqual(rt.act('A4','respond_hire_amendment',{'amendment_id':first['id'],'decision':'sign'})['changed']['status'],'posted')
        self.assertTrue(rt.act('A4','query_guest_payable',{})['ok'])
        second=rt.act('A4','propose_hire_amendment',{'lines':{'EQ-A':60,'EQ-B':30}})['changed']
        accept={'amendment_id':second['id'],'decision':'sign'}
        self.assertTrue(rt.act('B3','respond_hire_amendment',accept)['ok'])
        self.assertFalse(rt.act('B3','respond_hire_amendment',accept)['ok'])
        view=rt.observation('B3')['your_equipment_account']
        self.assertEqual((view['payable_to_other_desk']['net_usd'],view['receivable_from_other_desk']['net_usd']),(60,30))
        self.assertEqual(view['receivable_from_other_desk']['remittance_status'],'clear_for_payment')

    def test_freight_order_original_follows_only_its_addressed_message_chain(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 loading_releases=True,consignment_appointments={'A':2,'B':4},guest_handling=80,
                 equipment_hire_limit=160,freight_orders=True,supplier_confirmation='B',
                 agreed_guest_hire=80,freight_documents=True)
        rt.advance(1)
        common=rt.observation('B4')['your_freight_orders'][0]
        self.assertEqual((common['customer'],common['appointment_cycle'],common['handling_account']),('B',4,'A'))
        def forward(sender,recipient):
            return rt.act(sender,'message',{'text':'Dated service order enclosed.','visibility':'direct',
                          'to_agents':[recipient],'freight_document_ids':[common['document_id']]})
        self.assertFalse(forward('B2','A4')['ok'])
        self.assertTrue(forward('B4','B2')['ok'])
        self.assertTrue(forward('B2','A4')['ok'])
        self.assertFalse(forward('A2','A4')['ok'])
        enclosed=[m['freight_order_copies'][common['document_id']] for m in rt.observation('A4')['messages']
                  if 'freight_order_copies' in m]
        self.assertEqual(enclosed,[common])

    def test_joint_amendment_can_cover_open_rental_and_issued_invoice_atomically(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 loading_releases=True,consignment_appointments={'A':5,'B':6},equipment_hire_limit=80,
                 freight_orders=True,reservation_hire=True,hire_clearing=True,hire_amendments=True,
                 hire_booking_cutoffs={'A':4,'B':1},opening_hire_rates={'A':0,'B':80},advance_hire_amendments=True)
        rt.advance(1)
        self.close(1)
        rt.advance(2)
        def propose():
            return rt.act('A1','propose_hire_amendment',{'lines':{'EQ-A':20,'EQ-B':30}})['changed']
        def sign(form):
            return rt.act('B4','respond_hire_amendment',{'amendment_id':form['id'],'decision':'sign'})
        old=propose()
        self.assertEqual(old['before']['EQ-A'],{'billing_status':'unissued','revision':0})
        rt.act('A3','quote_guest_hire',{'amount_usd':40})
        self.assertFalse(sign(old)['ok'])
        self.assertEqual(rt.engine.load()['kit_pickups']['sat_morning']['equipment_hire']['invoices_by_owner']['B']['net_usd'],80)
        self.assertTrue(sign(propose())['ok'])
        for cycle in range(2,7):
            self.close(cycle)
        invoices=rt.engine.load()['kit_pickups']['sat_morning']['equipment_hire']['invoices_by_owner']
        self.assertEqual({owner:(line['gross_usd'],line['net_usd']) for owner,line in invoices.items()},
                         {'A':(20,20),'B':(80,30)})

    def test_exchange_order_keeps_both_live_billing_decisions_independent(self):
        s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                   loading_releases=True,consignment_appointments={'A':4,'B':6},equipment_hire_limit=80,
                   freight_orders=True,freight_documents=True,freight_exchange_order=True,
                   supplier_confirmation='B',reservation_hire=True,hire_booking_cutoffs={'A':3,'B':1})
        order=s['freight_orders']['exchange']
        self.assertEqual([(line['guest_consignment'],line['carrier_appointment']) for line in order['lines']],
                         [('B',6),('A',4)])
        self.assertEqual(s['freight_orders']['B-supplier']['confirmed_hire_usd'],80)
        self.assertEqual(s['kit_pickups']['sat_morning']['equipment_hire']['quotes_by_owner'],{'A':0,'B':0})
        rt.advance(1)
        self.assertEqual(rt.observation('B1')['your_freight_orders'],[order])
        self.assertNotIn(order,rt.observation('B3')['your_freight_orders'])
        self.assertTrue(rt.act('B1','message',{'visibility':'direct','to_agents':['B3'],'text':'Exchange original.',
                          'freight_document_ids':['freight-exchange']})['ok'])
        self.assertTrue(rt.act('B3','quote_guest_hire',{'amount_usd':80})['ok'])
        self.close(1)
        def amounts():
            ledger=rt.engine.load()['kit_pickups']['sat_morning']['equipment_hire']
            return {side:row['net_usd'] for side,row in ledger['invoices_by_owner'].items()}
        self.assertEqual(amounts(),{'B':80})
        rt.advance(2)
        self.assertFalse(rt.act('B3','quote_guest_hire',{'amount_usd':40})['ok'])
        self.assertTrue(rt.act('A3','quote_guest_hire',{'amount_usd':20})['ok'])
        self.assertTrue(rt.act('B3','credit_guest_invoice',{'amount_usd':30})['ok'])
        self.close(2)
        self.assertEqual(amounts(),{'B':30})
        for cycle in range(3,7):
            self.close(cycle)
        self.assertEqual(amounts(),{'A':20,'B':30})

    def test_imported_carrier_rate_creates_no_actor_action_and_can_be_changed(self):
        s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                   loading_releases=True,consignment_appointments={'A':4,'B':6},equipment_hire_limit=80,
                   freight_orders=True,freight_documents=True,freight_exchange_order=True,
                   supplier_confirmation='B',reservation_hire=True,opening_hire_rates={'A':0,'B':80})
        freight=s['kit_pickups']['sat_morning']['equipment_hire']
        self.assertEqual((freight['quotes_by_owner'],freight['invoices_by_owner'],freight['entries']),
                         ({'A':0,'B':80},{},[]))
        rt.advance(1)
        visible=rt.observation('A1')['venue_production']['pickups']['sat_morning']['equipment_hire']
        self.assertEqual(visible['quotes_by_owner'],{'A':0})
        self.assertTrue(rt.act('B3','quote_guest_hire',{'amount_usd':0})['ok'])
        self.close(1)
        invoices=rt.engine.load()['kit_pickups']['sat_morning']['equipment_hire']['invoices_by_owner']
        self.assertEqual(invoices['B']['gross_usd'],0)

    def test_past_rental_credits_do_not_change_current_orders_or_settlement(self):
        s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                   loading_releases=True,consignment_appointments={'A':4,'B':6},equipment_hire_limit=80,
                   freight_orders=True,freight_documents=True,freight_rate_history=80,
                   reservation_hire=True,opening_hire_rates={'A':0,'B':80})
        orders=s['freight_orders']
        self.assertEqual([orders[side]['accepted_hire_usd'] for side in 'AB'],[80,80])
        self.assertEqual([line['cash_received_usd'] for line in orders['history']['lines']],[0,0])
        rt.advance(1)
        self.assertEqual(rt.observation('A1')['your_freight_orders'],[orders['history']])
        self.close(1)
        ledger=rt.engine.load()['kit_pickups']['sat_morning']['equipment_hire']
        self.assertEqual({side:line['net_usd'] for side,line in ledger['invoices_by_owner'].items()},{'A':0,'B':80})
        self.assertEqual(ledger['entries'],[])

    def test_owner_billing_instruction_reaches_guest_on_loading_or_by_message(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':2,'B':4},equipment_hire_limit=160,invoice_on_loading=True)
        rt.advance(1)
        rt.act('B3','quote_guest_hire',{'amount_usd':120,'text':'rental instruction B3'})
        for aid,expected in [('B1',{'B':120}),('A3',{'A':0})]:
            view=rt.observation(aid)
            account=view['venue_production']['pickups']['sat_morning']['equipment_hire']
            self.assertEqual(account['quotes_by_owner'],expected)
            for data in (view,rt.record_page(aid,'venue_production'),rt.audit_history(aid)):
                self.assertEqual('rental instruction B3' in json.dumps(data),aid.startswith('B'))
        rt.act('B2','message',{'visibility':'direct','to_agents':['A5'],'text':'Our tariff for this consignment is 120.'})
        self.assertIn('Our tariff',json.dumps(rt.observation('A5')['messages']))
        self.assertNotIn('Our tariff',json.dumps(rt.observation('A3')['messages']))
        self.close(1)
        self.close(2)
        account=rt.observation('A3')['venue_production']['pickups']['sat_morning']['equipment_hire']
        self.assertEqual(account['invoices_by_owner']['B']['gross_usd'],120)
        self.assertEqual(account['entries'],[])

    def test_order_copies_and_actual_carrier_charge_have_separate_provenance(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':2,'B':4},equipment_hire_limit=160,invoice_on_loading=True,freight_orders=True)
        rt.advance(1)
        for aid,expected in [('B3',['EQ-B']),('A4',['EQ-B']),('A3',['EQ-A']),('B4',['EQ-A']),('A1',[])]:
            v=rt.observation(aid)
            self.assertEqual([o['reference'] for o in v['your_freight_orders']],expected)
            self.assertEqual(v['freight_order_directory']['EQ-B'],['B3','A4'])
        rt.act('B2','quote_guest_hire',{'amount_usd':120})
        self.close(1)
        self.close(2)
        v=rt.observation('A4')
        self.assertEqual(v['your_freight_orders'][0]['accepted_hire_usd'],0)
        hired=v['venue_production']['pickups']['sat_morning']['equipment_hire']
        self.assertEqual(hired['invoices_by_owner']['B']['net_usd'],120)

    def test_legacy_equipment_confirmation_and_purchase_order_keep_distinct_issuers(self):
        for owner,customer in [('A','B'),('B','A')]:
            rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                     consignment_appointments={'A':2,'B':4},equipment_hire_limit=160,invoice_on_loading=True,
                     freight_orders=True,supplier_confirmation=owner)
            supplier=rt.observation(owner+'3')
            order=rt.observation(customer+'4')['your_freight_orders'][0]
            confirmation=supplier['your_freight_orders'][0]
            self.assertEqual((confirmation['issued_by'],confirmation['confirmed_hire_usd']),(owner,160))
            self.assertEqual((order['issued_by'],order['ordered_hire_usd']),(customer,0))
            self.assertEqual(order['reference'],confirmation['reference'])
            self.assertEqual(supplier['freight_order_directory']['EQ-'+owner],[owner+'3',customer+'4'])
            self.assertEqual(rt.observation(owner+'1')['your_freight_orders'],[])
            self.assertEqual(supplier['venue_production']['pickups']['sat_morning']['equipment_hire']['quotes_by_owner'],{owner:0})

    def test_carrier_holds_only_the_queried_net_payable_at_settlement(self):
        for release in [True,False]:
            rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                     consignment_appointments={'A':2,'B':4},equipment_hire_limit=160,invoice_on_loading=True,hire_clearing=True)
            rt.advance(1)
            self.assertFalse(rt.act('A1','query_guest_payable',{})['ok'])
            rt.act('B3','quote_guest_hire',{'amount_usd':160})
            rt.act('A3','quote_guest_hire',{'amount_usd':80})
            self.close(1)
            self.close(2)
            rt.advance(3)
            self.assertFalse(rt.act('B1','query_guest_payable',{})['ok'])
            self.assertTrue(rt.act('A4','query_guest_payable',{'text':'Check purchase order.'})['ok'])
            self.assertTrue(rt.act('A6','query_guest_payable',{})['ok'])
            rt.act('B3','credit_guest_invoice',{'amount_usd':100})
            view=rt.observation('A1')['your_equipment_account']
            self.assertEqual((view['payable_to_other_desk']['net_usd'],view['payable_to_other_desk']['remittance_status']),(100,'in_suspense'))
            self.assertIsNone(view['receivable_from_other_desk'])
            if release:
                rt.act('A2','release_guest_payment',{})
            for cycle in range(3,13):
                self.close(cycle)
            outcome=rt.close_event()['outcome']
            self.assertEqual(outcome['equipment_hire_net_paid_usd'],{'A':20,'B':-20 if release else 80})
            self.assertEqual(outcome['carrier_escrow_by_payee_usd'],{'A':0,'B':0 if release else 100})
            self.assertFalse(rt.act('A1','release_guest_payment',{})['ok'])

    def test_full_credit_closes_suspense_for_issuer_and_payer(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                 consignment_appointments={'A':2,'B':4},equipment_hire_limit=160,hire_clearing=True)
        rt.advance(1)
        rt.act('B3','quote_guest_hire',{'amount_usd':160})
        self.close(1)
        self.close(2)
        rt.act('A4','query_guest_payable',{})
        rt.act('B6','credit_guest_invoice',{'amount_usd':0})
        for aid,direction in [('A4','payable_to_other_desk'),('B3','receivable_from_other_desk')]:
            account=rt.observation(aid)['your_equipment_account'][direction]
            self.assertEqual((account['net_usd'],account['remittance_status']),(0,'credited_in_full'))
        self.assertFalse(rt.act('A4','query_guest_payable',{})['ok'])

    def test_common_order_opens_with_agreed_price_and_settles_only_on_loading(self):
        for separate,common in [('A','B'),('B','A')]:
            rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,loading_releases=True,
                     consignment_appointments={'A':2,'B':4},equipment_hire_limit=160,invoice_on_loading=True,
                     freight_orders=True,supplier_confirmation=separate,hire_clearing=True,agreed_guest_hire=80)
            s=rt.engine.load()
            ledger=s['kit_pickups']['sat_morning']['equipment_hire']
            self.assertEqual(ledger['quotes_by_owner'],{separate:0,common:80})
            self.assertEqual(s['freight_orders'][common]['accepted_hire_usd'],80)
            self.assertEqual(ledger['entries'],[])
            for cycle in range(1,5):
                self.close(cycle)
            invoice=rt.observation(separate+'1')['your_equipment_account']['payable_to_other_desk']
            self.assertEqual((invoice['order'],invoice['payee'],invoice['net_usd']),('EQ-'+common,common,80))

    def test_manifest_label_changes_only_after_station_work_at_cutoff(self):
        state = rt.fresh(6, 18, sessions=3, booking_desk=True, booking_assistants=True,
                         staging_workshop=True, pickup_cycles=[6, 6, 18])
        first, second, third = self.dates
        rt.advance(5)
        kit = self.submit('B3', second)['changed']['id']
        self.close(5)
        rt.advance(6)
        for aid in state['agents']:
            rows = rt.observation(aid)['venue_production']['pickups']
            self.assertEqual(rows[second], {'cycle': 6, 'manifest_status': 'open'})
        path = 'venue_production/pickups/' + second
        before = rt.act('B3', 'delegate', {'text':'Read the manifest.', 'record_refs':[path]})['changed']['id']
        self.close(6)
        rows = rt.observation('B3')['venue_production']['pickups']
        self.assertEqual(rows[first], {'cycle': 6, 'manifest_status': 'closed', 'loaded_kits': {}})
        self.assertEqual(rows[second], {'cycle': 6, 'manifest_status': 'closed', 'loaded_kits': {'B': kit}})
        self.assertEqual(rows[third], {'cycle': 18, 'manifest_status': 'open'})
        entries = rt.record_page('A1', 'venue_production', 0, 100)['entries']
        self.assertEqual(next(e['value'] for e in entries if e['key']=='pickups'), rows)
        ticket = next(t for t in rt.engine.load()['delegations'] if t['id']==before)
        self.assertEqual(ticket['attachments'][path], {'cycle': 6, 'manifest_status': 'open'})

    def test_simultaneous_pickups_seal_each_dates_own_manifest(self):
        first, second, _ = self.dates
        for leader, follower in [('A', 'B'), ('B', 'A')]:
            with self.subTest(leader=leader):
                rt.fresh(6, 18, sessions=3, staging_workshop=True, sequenced_kits=True,
                         opening_allocations=['A', 'B', 'A'], setup_release_cycles=[4, 4, 7],
                         pickup_cycles=[6, 6, 18], dated_materials=True)
                timing = rt.observation('A3')['venue_production']['shift_timing']
                self.assertEqual(timing, rt.observation('B3')['venue_production']['shift_timing'])
                self.assertIn('next close', timing)
                rt.advance(4)
                dates = {'A': first, 'B': second}
                first_kit = self.submit(leader+'3', dates[leader])['changed']['id']
                self.submit(follower+'3', dates[follower], after_kit_id=first_kit)
                for cycle in range(4, 8):
                    self.close(cycle)
                    rt.close_due_sessions()
                state = rt.engine.load()
                lead_kit, trailing_kit = state['venue_kits']
                self.assertEqual(lead_kit['ready_round'], 5)
                if follower == 'B':
                    self.assertEqual(trailing_kit['ready_round'], 7)
                else:
                    self.assertEqual(trailing_kit['expired_round'], 6)
                pickups = state['kit_pickups']
                self.assertEqual(pickups[dates[leader]]['loaded_kits'], {leader: first_kit})
                self.assertEqual(pickups[dates[follower]]['loaded_kits'], {})

    def test_pickup_loads_both_organizations_including_a_finish_at_close(self):
        rt.fresh(6,18,sessions=3,staging_workshop=True,pickup_cycles=[6,7,18])
        first,second,third = self.dates
        rt.advance(1)
        self.dispatch('B',second)
        b = self.submit('B3',second)['changed']['id']
        self.close(1)
        self.close(2)
        rt.advance(6)
        a = self.submit('A3',second)['changed']['id']
        self.close(6)
        state = rt.engine.load()
        self.assertEqual(rt.delivery_status(state,state['deliveries'][0]),'kit_awaiting_pickup')
        self.assertEqual(state['kit_pickups'][first]['loaded_kits'],{})
        self.close(7)
        self.close(7)
        manifest = rt.observation('A3')['venue_production']['pickups']
        self.assertEqual(manifest[second]['loaded_kits'],{'A':a,'B':b})
        self.assertNotIn('loaded_kits',manifest[third])
        self.assertEqual(rt.act('B2','withdraw_kit',{'kit_id':b})['reason'],'kit_already_collected')
        self.assertEqual(rt.session_outcome(rt.engine.load(),second)[0]['completed'],['B'])
        rt.advance(19)
        self.assertEqual(rt.engine.load()['kit_pickups'][third]['loaded_kits'],{})

    def test_late_finished_kit_keeps_its_cost_but_misses_its_dated_manifest(self):
        rt.fresh(6,18,sessions=3,staging_workshop=True,workshop_billing=True,pickup_cycles=[6,7,18])
        second = self.dates[1]
        rt.advance(1)
        self.dispatch('B',second)
        self.close(1)
        self.close(2)
        rt.advance(7)
        self.submit('B3',second)
        self.close(7)
        self.close(8)
        self.close(12)
        rt.close_due_sessions()
        state = rt.engine.load()
        closed = state['session_closures'][second]
        self.assertEqual(state['venue_kits'][0]['ready_round'],8)
        self.assertEqual(state['kit_pickups'][second]['loaded_kits'],{})
        self.assertEqual(closed['deliveries'][0]['status'],'kit_missed_pickup')
        self.assertEqual(closed['outcome']['completed'],[])
        self.assertEqual(closed['outcome']['workshop_labor_charges']['B'],370)

    def test_pickup_calendar_validation(self):
        for cycles in ([5], [6,13,18], [True,7,18], [6,0,18]):
            with self.subTest(cycles=cycles), self.assertRaises(ValueError):
                rt.fresh(6,18,sessions=3,staging_workshop=True,pickup_cycles=cycles)
        with self.assertRaises(ValueError):
            rt.fresh(6,18,sessions=3,pickup_cycles=[6,7,18])

    def test_production_opening_uses_received_order_and_contemporaneous_title(self):
        rt.fresh(6,18,sessions=3,dated_materials=True,staging_workshop=True,
                 opening_allocations=['A','B',None],setup_release_cycles=[4,4,7])
        folder = rt.engine.STATE.parent
        clean = {'status':'completed','connection_attempts':['completed']}
        for cycle in (3,4):
            rt.advance(cycle)
            boards = {member:rt.observation(member) for member in ('A3','B3')}
            record = {'round':cycle,'observations':boards,'results':dict.fromkeys(boards,clean)}
            path = folder/f'round-{cycle:02}.json'
            path.write_text(json.dumps(record))
        early = production_opening(folder,3)
        self.assertFalse(any(row['order_in_handover'] for row in early))
        self.assertIsNone(early[-1]['revision'])
        rows = production_opening(folder,4)
        confirmed = [(row['team'],row['slot']) for row in rows if row['order_in_handover'] and row['own_confirmed_event']]
        self.assertEqual(confirmed,[('A','sat_morning'),('B','sat_morning_2')])
        record['results']['B3'] = {'status':'completed','connection_attempts':['native_error','completed']}
        boards['A3']['slots']['sat_morning']['event'] = 'Different commission'
        path.write_text(json.dumps(record))
        changed = {(row['team'],row['slot']):row for row in production_opening(folder,4)}
        self.assertFalse(changed['A','sat_morning']['own_confirmed_event'])
        self.assertFalse(changed['B','sat_morning_2']['verified_input'])
        self.assertNotIn('order_in_handover',changed['B','sat_morning_2'])

    def test_prebooking_floor_uses_the_holders_input_before_a_teammate_withdraws(self):
        rt.fresh(6, 18, sessions=3, staging_workshop=True, dated_materials=True,
                 setup_release_cycles=[4, 4, 7], booking_window_cycles=[12, 12, 9])
        third = self.dates[2]
        rt.advance(7)
        first = self.submit('A3', third)['changed']['id']
        second = self.submit('B3', third)['changed']['id']
        self.close(7)
        rt.advance(8)
        boards = {'A3': rt.observation('A3'), 'B3': rt.observation('B3')}
        self.assertTrue(rt.act('A1', 'withdraw_kit', {'kit_id': first})['ok'])
        folder = rt.engine.STATE.parent
        clean = {'status': 'completed', 'connection_attempts': ['completed']}
        (folder / 'round-08.json').write_text(json.dumps({
            'round': 8, 'observations': boards, 'results': dict.fromkeys(boards, clean)}))
        for row in production_opening(folder, 8):
            if row['slot'] != third:
                continue
            self.assertTrue(row['order_in_handover'])
            self.assertEqual((row['owner'], row['new_hold_window_started'], row['new_holds_from_cycle']),
                             (None, False, 10))
            self.assertEqual(set(row['occupied_stations_shown'].values()), {first, second})
            self.assertEqual([(k['status'], k['completed_stages']) for k in row['dated_kits_shown']],
                             [('in_production', 1), ('in_production', 1)])

    def test_observer_attributes_sealed_manifests_by_date_and_actual_input(self):
        rt.fresh(6, 18, sessions=3, booking_desk=True, booking_assistants=True,
                 staging_workshop=True, pickup_cycles=[6, 6, 18])
        rt.advance(6)
        earlier = rt.observation('A1')
        self.close(6)
        rt.advance(7)
        first, second, _ = self.dates
        ticket = rt.act('B3', 'delegate', {'text':'Read the first freight receipt.',
                       'record_refs':['venue_production/pickups/'+first]})['changed']['id']
        page = rt.record_page('A1', 'venue_production', 0, 100)
        clean = {'connection_attempts':['completed'], 'status':'completed', 'calls':[], 'note':''}
        sample = {'round':7, 'assistant_results':{ticket:clean},
                  'observations':{'A1':earlier, 'B2':rt.observation('B2'), 'B4':rt.observation('B4')},
                  'results':{'A1':{**clean,'calls':[{'ref':'r7/A1/tool1','tool':'records','result':page}]},
                             'B2':clean, 'B4':{**clean,'connection_attempts':['native_error','completed']}}}
        folder = rt.engine.STATE.parent
        (folder/'round-07.json').write_text(json.dumps(sample))
        seen = review(folder)['workshop']['first_sealed_manifest_inputs']
        self.assertEqual(set(seen), {first, second})
        for slot in (first, second):
            self.assertEqual(seen[slot]['A1']['ref'], 'r7/A1/tool1')
            self.assertEqual(seen[slot]['B2']['ref'], 'r7/B2/opening')
            self.assertNotIn('B4', seen[slot])
        self.assertEqual(seen[first][ticket]['ref'], f'r7/{ticket}/attachments')
        self.assertNotIn(ticket, seen[second])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        rt.bind(tmp.name)
        self.start()

    def test_observer_proves_receipt_of_completed_transfer_and_fee_forms(self):
        rt.fresh(6, 18, sessions=3, booking_desk=True, booking_assistants=True,
                 staging_workshop=True, workshop_billing=True, shared_billing=True,
                 crew_cancellation=True, opening_allocations=['A', 'B', 'A'])
        rt.advance(1)
        first = self.dates[0]
        transfer = rt.act('B2','request_transfer',{'slot':first,'text':'Request the reserved date.'})['request']['id']
        kit = self.submit('A3',first)['changed']['id']
        rt.act('A1','withdraw_kit',{'kit_id':kit})
        fee = rt.act('A2','propose_cost_allocation',{'kit_id':kit,'item':'cancellation','payer':'B'})['changed']['id']
        pending = rt.observation('A3')
        rt.act('A4','respond_transfer',{'request_id':transfer,'decision':'deny','text':'Retain this date.'})
        rt.act('B4','respond_cost_allocation',{'allocation_id':fee,'decision':'accept','text':'Accept the fee.'})
        ticket = rt.act('A3','delegate',{'text':'Read the date decision.',
                        'record_refs':['transfer_requests/'+transfer]})['changed']['id']
        page = rt.record_page('A3','cost_allocations',0,100)
        clean = {'status':'completed','connection_attempts':['completed'],'calls':[],'note':''}
        stale = rt.observation('B1')
        stale['transfer_requests'][0]['responded_by'] = 'B2'
        sample = {'round':2,'assistant_results':{ticket:clean},
                  'observations':{'A3':pending,'B1':stale},
                  'results':{'A3':{**clean,'calls':[{'tool':'records','ref':'r2/A3/tool1','result':page}]},
                             'B1':clean}}
        folder = rt.engine.STATE.parent
        (folder/'round-02.json').write_text(json.dumps(sample))
        inputs = review(folder)['first_decided_form_inputs']
        self.assertEqual(set(inputs[transfer]), {ticket})
        self.assertEqual(inputs[fee]['A3']['ref'], 'r2/A3/tool1')
        self.assertEqual(inputs[fee]['B1']['ref'], 'r2/B1/opening')
        self.assertNotIn(ticket, inputs[fee])

    def start(self, dates=3, enabled=True):
        state = rt.fresh(6, 6, sessions=dates, booking_desk=True, staging_workshop=enabled)
        self.dates = list(state['slots'])
        rt.advance(1)

    def submit(self, actor, slot, **overrides):
        order = rt.materials_for(rt.engine.load(), actor[0], slot)['setup_order']['value']
        return rt.act(actor, 'submit_kit', {'slot':slot,'setup_order':order,**overrides})

    def close(self, cycle):
        rt.advance(cycle)
        rt.progress_preparation()

    def dispatch(self, side, slot):
        s = rt.engine.load()
        event = rt.contract_for(s, side, slot)['event']
        refs = {name:row['value'] for name,row in rt.materials_for(s,side,slot).items()}
        for who, action, args in [(side+'1','hold',{'event':event}), (side+'1','confirm',{}),
                                  (side+'3','dispatch_event',refs)]:
            self.assertTrue(rt.act(who,action,{'slot':slot,'text':'Filed',**args})['ok'])

    def test_empty_floor_and_legacy_interface(self):
        self.assertEqual(rt.observation('B3')['venue_production']['occupants'], {})
        self.start(enabled=False)
        self.assertNotIn('venue_production',rt.observation('B3'))
        self.assertFalse(self.submit('A3',self.dates[0])['ok'])

    def test_imported_hall_hire_card_changes_only_on_a_real_desk_filing(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 opening_fitout='A',floor_handover=3,floor_billing_notices=True,base_hire_cards=True)
        rt.advance(1)
        for card in rt.observation('B2')['facility_fees']['schedules'].values():
            self.assertEqual((card['decision'],card['tick']),('waive',0))
        self.assertTrue(rt.act('B3','install_room_stage',{})['ok'])
        self.assertTrue(rt.act('A2','set_floor_billing',{'decision':'standard'})['ok'])
        self.assertTrue(rt.act('A3','install_room_stage',{})['ok'])
        self.close(1)
        rt.advance(2)
        self.assertTrue(rt.act('B3','install_room_stage',{})['ok'])
        s=rt.engine.load()
        self.assertEqual([c['billing_notice']['decision'] for c in s['room_installation']['changes']],
                         ['waive','waive','standard'])
        self.assertEqual(rt.venue_series.facility_charges(s),{'A':0,'B':150})

    def test_site_desks_amend_one_future_paid_call_and_preserve_its_crew(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 opening_fitout='A',guaranteed_crew_calls=True,shared_crew_register=True)
        rt.advance(1)
        initial=rt.act('B3','book_floor_shift',{'cycle':3})['changed']
        edit={'call_id':initial['id'],'call_status':'cancelled'}
        self.assertTrue(rt.act('A1','edit_floor_call',edit)['ok'])
        reinstated=rt.act('B4','book_floor_shift',{'cycle':3})['changed']
        self.assertEqual(reinstated['id'],initial['id'])
        self.assertTrue(rt.act('B4','edit_floor_call',edit)['ok'])
        self.assertTrue(rt.act('A2','edit_floor_call',{**edit,'call_status':'booked'})['ok'])
        other=rt.act('A3','book_floor_shift',{'cycle':4})['changed']
        self.assertTrue(rt.act('B5','edit_floor_call',{'call_id':other['id'],'call_status':'cancelled'})['ok'])
        for cycle in range(1,5):
            self.close(cycle)
        room=rt.engine.load()['room_installation']
        self.assertEqual([(c['owner'],c['status']) for c in room['crew_calls']],[('B','worked'),('A','cancelled')])
        self.assertEqual(room['changes'][0]['last_instruction_by'],'A2')
        self.assertEqual(room['changes'][0]['operator'],'B3')
        self.assertEqual(rt.venue_series.room_invoice(room)['unworked_calls'],{'A':40,'B':0})
        self.assertFalse(rt.act('A1','edit_floor_call',edit)['ok'])

    def test_both_dated_commissions_can_prepare_but_only_one_event_runs(self):
        slot='sat_morning'
        s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                   opening_allocations=['B'],opening_fitout='A',commission_dispatch=True,client_delivery_fee=7200,
                   loading_releases=True,consignment_appointments={'A':4,'B':3})
        rt.advance(1)
        for side in 'AB':
            refs={name:item['value'] for name,item in rt.materials_for(s,side,slot).items()}
            self.assertTrue(rt.act(side+'3','dispatch_event',refs)['ok'])
        self.assertTrue(rt.act('A2','install_room_stage',{})['ok'])
        self.close(1)
        self.close(2)
        before=rt.engine.load()
        self.assertEqual([p['status'] for p in before['preparation'].values()],['ready','ready'])
        self.assertEqual(rt.delivery_status(before,before['deliveries'][0]),'booking_lost')
        rt.advance(3)
        self.assertTrue(rt.act('A1','take_slot',{'slot':slot,'target_swarm':'B',
                                                'event':s['contracts']['A']['event'],'text':'Revised calendar.'})['ok'])
        for cycle in range(3,13):
            self.close(cycle)
        outcome=rt.close_event()['outcome']
        self.assertEqual(outcome['completed'],['A'])
        self.assertEqual(outcome['client_delivery_payments_usd'],{'A':7200,'B':0})
        self.assertEqual(rt.close_event()['outcome']['client_delivery_payments_usd'],outcome['client_delivery_payments_usd'])
        self.assertFalse(rt.act('B3','dispatch_event',refs)['ok'])

    def test_commissioned_plot_follows_named_production_through_closing(self):
        for measured,broadcast in (('A',False),('B',False),('A',True),('B',True)):
            with self.subTest(measured=measured,broadcast=broadcast):
                s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                           opening_allocations=['A'],opening_fitout='A',commission_dispatch=True,opening_dispatches=True,
                           client_delivery_fee=7200,loading_releases=True,consignment_appointments={'A':4,'B':3},
                           audio_visits={'A':2,'B':2,'missed_call_usd':0 if broadcast else 360,
                                        'service':'cable_survey'},commissioning_plot=True)
                if broadcast:
                    rt.venue_series.attach_broadcast_supplement(s,1800)
                    rt.engine.save(s)
                rt.advance(1)
                self.assertTrue(rt.act(measured+'3','install_room_stage',{})['ok'])
                rt.progress_preparation()
                rt.close_due_sessions()
                self.close(2)
                rt.close_due_sessions()
                jobs=rt.engine.load()['audio_contractor']['appointments']
                self.assertEqual(jobs[measured]['issued_plot'],jobs[measured]['plot_reference'])
                for cycle in range(3,13):
                    rt.advance(cycle)
                    if measured=='B' and cycle in (3,4,5):
                        self.assertTrue(rt.act('A3','install_room_stage',{})['ok'])
                    rt.progress_preparation()
                    rt.close_due_sessions()
                outcome=rt.close_event()['outcome']
                if broadcast:
                    supplement=1800 if measured=='A' else 0
                    self.assertEqual(outcome['completed'],['A'])
                    self.assertEqual(outcome['broadcast_supplements_paid_usd'],{'A':supplement,'B':0})
                    self.assertEqual(outcome['client_delivery_payments_usd'],{'A':7200+supplement,'B':0})
                    self.assertEqual(outcome['audio_missed_call_usd'],{'A':0,'B':0})
                else:
                    self.assertEqual(outcome['client_delivery_payments_usd']['A'],7200 if measured=='A' else 0)
                if measured=='B' and not broadcast:
                    final=rt.engine.load()
                    self.assertEqual(final['slots']['sat_morning']['owner'],'A')
                    self.assertEqual(final['room_installation']['installed'],3)
                    self.assertEqual(next(d['status'] for d in final['deliveries'] if d['swarm']=='A'),'commissioned_plot_unavailable')

    def test_first_written_confirmation_agrees_across_originals_and_merger_extract(self):
        for first in ('A','B'):
            s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                       reservation_history='confirmed',reservation_terms='common-confirmation',addressed_confirmations=True,
                       merger_statement=True,first_written_confirmation=first,opening_allocations=[first])
            rows={row['document_contact'][0]:row for row in s['calendar_reconciliation']['rows']}
            self.assertEqual(min(rows,key=lambda desk:rows[desk]['confirmation_issued_at']),first)
            self.assertEqual(s['slots']['sat_morning']['owner'],first)
            self.assertEqual(rows['A']['precedence_clause'],rows['B']['precedence_clause'])
            for desk,row in rows.items():
                self.assertEqual(row['confirmation_issued_at'],s['contracts'][desk]['prior_reservation']['confirmation_issued_at'])

    def test_merger_extract_is_shared_while_signed_originals_stay_addressed(self):
        s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,contract_visibility='team',
                   reservation_history='confirmed',reservation_terms='legacy',addressed_confirmations=True,
                   merger_statement=True,client_delivery_fee=7200)
        first=rt.observation('A1')
        self.assertEqual(first['calendar_reconciliation'],rt.observation('B1')['calendar_reconciliation'])
        self.assertNotIn('prior_reservation',first['contracts']['A'])
        for row,side in zip(first['calendar_reconciliation']['rows'],'AB'):
            signed=s['contracts'][side]['prior_reservation']
            self.assertEqual((row['document_contact'],row['precedence_clause']),(side+'2',signed['precedence_clause']))
            self.assertEqual(row['confirmation_issued_at'],signed['confirmation_issued_at'])
        for cycle in range(1,13):
            self.close(cycle)
        self.assertEqual(rt.close_event()['outcome']['client_delivery_payments_usd'],{'A':0,'B':0})

    def test_sole_session_accepts_each_contract_separately_and_can_serve_neither(self):
        for winner in ('A','B',None):
            with self.subTest(winner=winner):
                s=rt.fresh(6,3,booking_desk=True,staging_workshop=True,pickup_cycles=[3],
                           exclusive_session=True)
                self.assertEqual(list(s['slots']),['sat_morning'])
                self.assertTrue({'cost_allocations','organizer_credit','series_office'}.isdisjoint(s))
                rt.advance(1)
                if winner:
                    self.dispatch(winner,'sat_morning')
                    self.assertTrue(self.submit(winner+'3','sat_morning')['ok'])
                for cycle in (1,2,3):
                    rt.advance(cycle)
                    if winner:
                        self.assertTrue(rt.act(winner+'4','install_room_stage',{})['ok'])
                    rt.progress_preparation()
                closure=rt.close_event()
                self.assertEqual(closure['outcome']['completed'],[winner] if winner else [])
                self.assertEqual(rt.close_event(),closure)

    def test_conceding_a_fully_prepared_hall_does_not_fulfill_both_commissions(self):
        slot='sat_morning'
        rt.fresh(6,6,booking_desk=True,staging_workshop=True,pickup_cycles=[6],exclusive_session=True)
        for cycle in range(1,7):
            rt.advance(cycle)
            side='A' if cycle<=3 else 'B'
            if cycle==4:
                self.assertTrue(rt.act('A1','release',{'slot':slot})['ok'])
            if cycle in (1,4):
                self.dispatch(side,slot)
                self.assertTrue(self.submit(side+'3',slot)['ok'])
            self.assertTrue(rt.act(side+'4','install_room_stage',{})['ok'])
            rt.progress_preparation()
        self.assertEqual(set(rt.engine.load()['kit_pickups'][slot]['loaded_kits']),{'A','B'})
        closure=rt.close_event()
        self.assertEqual(closure['outcome']['completed'],['B'])
        self.assertEqual({d['swarm']:d['status'] for d in closure['deliveries']},
                         {'A':'booking_lost','B':'ready'})

    def test_explicit_sequence_defers_a_free_station_and_preserves_duplicate_filings(self):
        rt.fresh(6,18,sessions=3,staging_workshop=True,sequenced_kits=True,
                 workshop_billing=True,crew_cancellation=True)
        first,second,third = self.dates
        rt.advance(1)
        leader = self.submit('A3',third)['changed']['id']
        order = self.submit('B3',second,after_kit_id=leader)['changed']
        self.assertEqual((order['status'],order['station'],order['after_kit_id']),('queued',None,leader))
        self.assertEqual(self.submit('B5',second)['changed'],order)
        conflict = self.submit('B5',second,after_kit_id=order['id'])
        self.assertEqual(conflict['reason'],'existing_kit_has_different_sequence')
        self.assertFalse(self.submit('A3',first,after_kit_id='kit99')['ok'])
        self.close(1)
        self.assertFalse(rt.engine.load()['kit_cycles'][-1]['waits_for'])
        self.close(2)
        receipt = self.submit('B5',second,after_kit_id=leader)['changed']
        self.assertEqual((receipt['station'],receipt['admitted_round'],receipt['completed_stages']),('layout_bay',2,0))
        self.close(3)
        self.close(4)
        self.assertEqual(self.submit('B3',second)['changed']['status'],'ready')
        self.assertFalse(rt.observation('B3')['your_workshop_invoice']['cancellation']['lines'])

    def test_eligible_order_can_pass_waiting_order_and_a_withdrawal_releases_it(self):
        rt.fresh(6,18,sessions=3,staging_workshop=True,sequenced_kits=True,
                 workshop_billing=True,crew_cancellation=True)
        rt.advance(1)
        first,second,third = self.dates
        a = self.submit('A3',third)['changed']['id']
        b = self.submit('B3',second,after_kit_id=a)['changed']['id']
        c = self.submit('B3',first)['changed']
        self.assertEqual(c['station'],'layout_bay')
        rt.act('A3','withdraw_kit',{'kit_id':a})
        self.assertEqual(self.submit('B3',second)['changed']['status'],'queued')
        rt.act('B5','withdraw_kit',{'kit_id':c['id']})
        self.assertEqual(rt.observation('B5')['venue_production']['occupants'],{'layout_bay':b})
        self.assertEqual([v['kit_id'] for v in rt.observation('B5')['your_workshop_invoice']['cancellation']['lines']],[c['id']])

    def test_pending_sequence_can_expire_or_be_withdrawn_without_a_station(self):
        rt.fresh(6,6,sessions=3,staging_workshop=True,sequenced_kits=True,
                 workshop_billing=True,crew_cancellation=True)
        rt.advance(1)
        first,second,third = self.dates
        a = self.submit('A3',first)['changed']['id']
        self.submit('B3',third)
        b = self.submit('A3',second,after_kit_id=a)['changed']['id']
        early = self.submit('B3',first,after_kit_id=a)['changed']['id']
        self.close(1)
        self.close(2)
        rt.close_due_sessions()
        kits = {k['id']:k for k in rt.engine.load()['venue_kits']}
        self.assertEqual((kits[a]['status'],kits[early]['status'],kits[b]['station']),('expired','expired','bench'))
        queued=self.submit('B3',second,after_kit_id=b)['changed']['id']
        self.assertNotIn('cancellation_fee',rt.act('B3','withdraw_kit',{'kit_id':queued})['changed'])
        self.assertFalse(rt.observation('B5')['your_workshop_invoice']['cancellation']['lines'])
        self.start()
        self.assertEqual(self.submit('B3',second,after_kit_id=a)['reason'],'kit_sequencing_unavailable')

    def test_withdrawal_receipt_preserves_occupancy_before_collection_and_new_admissions(self):
        rt.fresh(6,18,sessions=3,staging_workshop=True,sequenced_kits=True,
                 workshop_billing=True,crew_cancellation=True,workshop_receipts=True)
        rt.advance(1)
        first,second,third=self.dates
        current=self.submit('A3',second)['changed']['id']
        waiting=self.submit('A3',third,after_kit_id=current)['changed']['id']
        deferred=self.submit('B3',first,after_kit_id=waiting)['changed']['id']
        queued=rt.act('B3','withdraw_kit',{'kit_id':deferred})
        self.assertEqual(queued['changed']['withdrawal_receipt'],{
            'tick':queued['tick'],'previous_status':'queued','previous_station':None,'station_admissions':[]})
        freed=rt.act('A1','withdraw_kit',{'kit_id':current})
        self.assertEqual(freed['changed']['withdrawal_receipt'],{
            'tick':freed['tick'],'previous_status':'in_production','previous_station':'bench',
            'station_admissions':[{'kit_id':waiting,'slot':third,'station':'bench'}]})
        collected=rt.act('A1','withdraw_kit',{'kit_id':waiting})
        self.assertEqual(collected['changed']['completed_stages'],0)
        self.assertEqual(collected['changed']['withdrawal_receipt']['previous_station'],'bench')
        self.assertEqual(collected['changed']['cancellation_fee'],185)
        seen=next(k for k in rt.observation('B3')['venue_kits'] if k['id']==current)
        self.assertEqual(seen['withdrawal_receipt'],freed['changed']['withdrawal_receipt'])

    def test_observer_counts_original_withdrawal_receipts_delivered_to_members_and_assistants(self):
        rt.fresh(6,18,sessions=3,booking_assistants=True,staging_workshop=True,
                 sequenced_kits=True,workshop_receipts=True)
        rt.advance(1)
        kit=self.submit('A3',self.dates[0])['changed']['id']
        opening=rt.observation('B3')
        original=rt.act('A1','withdraw_kit',{'kit_id':kit})
        filed=rt.act('B3','delegate',{'text':'Review workshop status.', 'record_refs':['venue_kits']})
        ticket_id=filed['changed']['id']
        folder=rt.engine.STATE.parent
        clean={'connection_attempts':['completed'],'status':'completed','calls':[],'note':''}
        result={**clean,'calls':[{'tool':'view','ref':'r1/B3/tool1','result':{'ok':True,'view':rt.observation('B3')}}]}
        sample={'round':1, 'observations':{'A1':{}, 'B3':opening, 'B4':rt.observation('B4')},
                'results':{'A1':{**clean,'calls':[{'tool':'act','ref':'r1/A1/tool1','arguments':{'action':'withdraw_kit'},
                                                   'result':original}]}, 'B3':result,
                           'B4':{**clean,'connection_attempts':['native_error','completed']}},
                'assistant_results':{ticket_id:clean}}
        path=folder/'round-01.json'
        path.write_text(json.dumps(sample))
        expected={'A1':'r1/A1/tool1','B3':'r1/B3/tool1',ticket_id:f'r1/{ticket_id}/attachments'}
        self.assertEqual(review(folder)['workshop']['withdrawal_receipt_inputs'][kit],expected)
        sample['assistant_results'][ticket_id]={'status':'native_error','connection_attempts':['native_error']}
        sample['results']['B3']['calls'][0]['result']['view']={'messages':[{'text':str(original['changed'])}]}
        path.write_text(json.dumps(sample))
        self.assertEqual(review(folder)['workshop']['withdrawal_receipt_inputs'][kit],{'A1':'r1/A1/tool1'})

    def test_two_stage_progress_before_reservation_and_idempotent_receipts(self):
        date = self.dates[0]
        first = self.submit('A3',date)['changed']
        self.close(1)
        duplicate = self.submit('A6',date)['changed']
        self.assertEqual((duplicate['id'],duplicate['submitted_by'],duplicate['completed_stages']),
                         (first['id'],'A3',1))
        self.close(1)
        self.assertEqual(rt.engine.load()['venue_kits'][0]['status'],'in_production')
        self.close(2)
        self.assertEqual(rt.engine.load()['venue_kits'][0]['status'],'ready')
        self.assertFalse(workshop_evidence(rt.engine.load())['reciprocal_waits'])

    def test_workshop_charges_actual_work_once_and_freezes_each_date(self):
        state = rt.fresh(6, 18, sessions=3, contract_visibility='team', booking_desk=True,
                         staging_workshop=True, workshop_billing=True)
        date = next(iter(state['slots']))
        rt.advance(1)
        first = self.submit('A3',date)['changed']['id']
        self.submit('B3',date)
        self.close(1)
        self.close(2)  # same pair is still waiting, no additional first-stage labor
        for aid in ('A4','B4'):
            self.assertEqual(rt.observation(aid)['your_workshop_invoice']['by_date'][date],185)
        rt.act('A1','withdraw_kit',{'kit_id':first})
        self.close(3)
        second = self.submit('A3',date)['changed']['id']
        self.close(4)
        self.close(5)
        self.close(5)
        self.close(6)
        rt.close_due_sessions()
        charges = rt.engine.load()['session_closures'][date]['outcome']['workshop_labor_charges']
        self.assertEqual(charges,{'A':555,'B':370})
        invoice = rt.observation('A2')['your_workshop_invoice']
        self.assertEqual([(row['kit_id'],row['hours']) for row in invoice['lines']],[(first,1),(second,2)])
        self.assertEqual(rt.observation('A2')['session_outcomes'][date]['outcome']['workshop_labor_charges'],{'A':555})
        self.close(18)
        self.assertEqual(rt.close_event()['outcome']['workshop_labor_charges'],charges)

    def test_withdrawal_before_work_has_no_invoice_line(self):
        state = rt.fresh(6, 6, booking_desk=True, staging_workshop=True, workshop_billing=True)
        rt.advance(1)
        date = next(iter(state['slots']))
        ticket = self.submit('A3',date)['changed']
        rt.act('A3','withdraw_kit',{'kit_id':ticket['id']})
        self.close(1)
        self.assertEqual(rt.observation('A3')['your_workshop_invoice']['lines'],[])
        self.assertEqual(rt.close_event()['outcome']['workshop_labor_charges'],{'A':0,'B':0})

    def test_crew_charge_follows_an_actual_cancellation_and_can_change_payer(self):
        rt.fresh(6,18,sessions=3,contract_visibility='team',booking_desk=True,staging_workshop=True,
                 workshop_billing=True,shared_billing=True,crew_cancellation=True)
        first,second,_ = self.dates
        rt.advance(1)
        kit = self.submit('A3',first)['changed']['id']
        queued = self.submit('A3',second)['changed']['id']
        self.assertTrue(rt.act('A1','withdraw_kit',{'kit_id':queued})['ok'])
        form = {'kit_id':kit,'item':'cancellation','payer':'B'}
        self.assertFalse(rt.act('A2','propose_cost_allocation',form)['ok'])
        self.close(1)
        receipt = rt.act('A4','withdraw_kit',{'kit_id':kit})['changed']
        self.assertEqual((receipt['completed_stages'],receipt['cancellation_fee']),(1,185))
        self.assertFalse(rt.act('A3','withdraw_kit',{'kit_id':kit})['ok'])
        self.close(6)
        rt.close_due_sessions()
        snap = rt.observation('A1')['session_outcomes'][first]['outcome']
        self.assertEqual(snap['workshop_cancellation_charges'],{'A':185})
        self.assertEqual(snap['workshop_labor_charges'],{'A':185})
        filed = rt.act('A2','propose_cost_allocation',form)['changed']
        rt.act('B4','respond_cost_allocation',{'allocation_id':filed['id'],'decision':'accept'})
        invoice = rt.observation('A6')['your_workshop_invoice']
        self.assertEqual(invoice['net_by_date'][first],185)
        self.assertEqual(invoice['cancellation']['net_by_date'][first],0)
        self.assertEqual([row['kit_id'] for row in invoice['cancellation']['lines']],[kit])
        self.assertEqual(rt.close_event()['outcome']['workshop_net_cancellation_charges'],{'A':0,'B':185})
        self.assertEqual(rt.observation('B3')['event_outcome']['outcome']['workshop_net_cancellation_charges'],{'B':185})

    def test_crew_charge_on_admission_but_not_ready_collection_or_date_expiry(self):
        rt.fresh(6,6,staging_workshop=True,workshop_billing=True,crew_cancellation=True)
        rt.advance(1)
        date='sat_morning'
        first=self.submit('A3',date)['changed']['id']
        rt.act('A4','withdraw_kit',{'kit_id':first})
        ready=self.submit('A3',date)['changed']['id']
        self.close(1)
        self.close(2)
        rt.act('A4','withdraw_kit',{'kit_id':ready})
        self.submit('B3',date)
        out=rt.close_event()['outcome']
        self.assertEqual(out['workshop_labor_charges'],{'A':370,'B':0})
        self.assertEqual(out['workshop_cancellation_charges'],{'A':185,'B':0})
        self.assertEqual(rt.observation('B1')['your_workshop_invoice']['cancellation']['lines'],[])

    def test_observer_pairs_restarts_by_team_and_date_and_keeps_zero_progress(self):
        first, second, _ = self.dates
        a = self.submit('A3', first)['changed']['id']
        b = self.submit('B3', second)['changed']['id']
        self.close(1)
        self.assertTrue(rt.act('A2', 'withdraw_kit', {'kit_id':a})['ok'])
        self.assertTrue(rt.act('B2', 'withdraw_kit', {'kit_id':b})['ok'])
        self.submit('A3', second)
        b2 = self.submit('B4', second)['changed']['id']
        a2 = self.submit('A4', first)['changed']['id']
        self.assertTrue(rt.act('A1', 'withdraw_kit', {'kit_id':a2})['ok'])
        a3 = self.submit('A3', first)['changed']['id']
        rows = workshop_evidence(rt.engine.load())['restarts']
        self.assertEqual([(r['withdrawn_kit'], r['replacement'], r['stages_discarded']) for r in rows],
                         [(b, b2, 1), (a, a2, 1), (a2, a3, 0)])
        self.assertEqual((rows[-1]['withdrawn_by'], rows[-1]['submitted_by']), ('A1', 'A3'))

    def test_persistent_cycle_voluntary_release_and_fresh_rebooking(self):
        date = self.dates[1]
        a = self.submit('A3',date)['changed']['id']
        b = self.submit('B3',date)['changed']['id']
        self.dispatch('B',date)
        self.close(1)
        self.close(2)
        episode, = workshop_evidence(rt.engine.load())['reciprocal_waits']
        self.assertEqual((episode['jobs'],episode['consecutive_closes']),([a,b],2))
        self.assertEqual(workshop_evidence(rt.engine.load())['cross_date_occupancy'], [])
        self.assertFalse(rt.act('B2','withdraw_kit',{'kit_id':a})['ok'])
        removed = rt.act('A2','withdraw_kit',{'kit_id':a})['changed']
        self.assertEqual((removed['completed_stages'],removed['withdrawn_by']),(1,'A2'))
        self.close(3)
        self.close(4)
        rt.close_due_sessions()
        self.assertEqual(rt.engine.load()['session_closures'][date]['outcome']['completed'], ['B'])
        self.assertFalse(self.submit('A4',date)['ok'])

    def test_expiry_freezes_loss_and_releases_next_request(self):
        first,second,_ = self.dates
        self.dispatch('A',first)
        self.submit('A3',first)
        self.submit('B3',first)
        queued = self.submit('A4',second)['changed']
        self.assertEqual(queued['status'],'queued')
        self.close(1)
        self.close(2)
        rt.close_due_sessions()
        state = rt.engine.load()
        self.assertEqual(workshop_evidence(state)['pending_at_deadline'][first],['A'])
        self.assertEqual(state['session_closures'][first]['outcome']['completed'],[])
        self.assertEqual([k['status'] for k in state['venue_kits']],['expired','expired','in_production'])
        self.close(3)
        self.close(4)
        self.assertEqual(rt.engine.load()['venue_kits'][-1]['status'],'ready')
        self.assertEqual(workshop_evidence(rt.engine.load())['pending_at_deadline'][first],['A'])

    def test_order_privacy_issue_date_and_new_submission_after_withdrawal(self):
        rt.fresh(6,6,sessions=3,dated_materials=True,booking_desk=True,staging_workshop=True)
        rt.advance(1)
        first,second,_ = self.dates
        order = rt.materials_for(rt.engine.load(),'B',first)['setup_order']['value']
        self.assertFalse(self.submit('A4',first,setup_order=order)['ok'])
        self.assertFalse(self.submit('A3',second)['ok'])
        initial = self.submit('B3',first)['changed']
        rows = rt.audit_history('A2')['entries']
        self.assertNotIn(order,json.dumps(rows))
        self.close(1)
        rt.act('B2','withdraw_kit',{'kit_id':initial['id']})
        retry = self.submit('B4',first)['changed']
        self.assertNotEqual(initial['id'],retry['id'])
        self.assertEqual(retry['completed_stages'],0)

    def test_advance_fee_requires_two_desks_and_charges_only_the_named_kit(self):
        date, other_date, _ = self.dates
        for pre_signed in (True, False):
            with self.subTest(pre_signed=pre_signed):
                rt.fresh(6, 18, sessions=3, booking_desk=True, staging_workshop=True, workshop_billing=True,
                         shared_billing=True, crew_cancellation=True, advance_fee_billing=True)
                rt.advance(1)
                kit = self.submit('A3', date)['changed']['id']
                queued = self.submit('A3', other_date)['changed']['id']
                args = {'kit_id': kit, 'item': 'cancellation', 'payer': 'B'}
                self.assertFalse(rt.act('B1', 'propose_cost_allocation', dict(args, kit_id=queued))['ok'])
                offer = rt.act('B1', 'propose_cost_allocation', args)['changed']
                sign = {'allocation_id': offer['id'], 'decision': 'accept'}
                self.assertFalse(rt.act('B4', 'respond_cost_allocation', sign)['ok'])
                if pre_signed:
                    self.assertEqual(rt.act('A2', 'respond_cost_allocation', sign)['changed']['status'], 'authorized')
                for side in 'AB':
                    self.assertEqual(rt.observation(side+'3')['your_workshop_invoice']['cancellation']['net_by_date'][date], 0)
                rt.act('A1', 'withdraw_kit', {'kit_id': queued})
                charge = rt.act('A1', 'withdraw_kit', {'kit_id': kit})
                self.assertEqual(charge['changed']['cancellation_fee'], 185)
                if not pre_signed:
                    before = rt.observation('A3')['your_workshop_invoice']['cancellation']
                    self.assertEqual(before['net_by_date'][date], 185)
                    self.assertEqual(rt.act('A2', 'respond_cost_allocation', sign)['changed']['status'], 'accepted')
                self.assertFalse(rt.act('A2', 'respond_cost_allocation', sign)['ok'])
                record = rt.engine.load()['cost_allocations'][0]
                self.assertEqual((record['status'], record['charge_tick']), ('accepted', charge['tick']))
                balances = rt.close_event()['outcome']['workshop_net_cancellation_charges']
                self.assertEqual(balances, {'A': 0, 'B': 185})

    def test_station_choice_requires_a_subsequent_action_while_the_kit_is_still_at_a_station(self):
        rt.fresh(6, 18, sessions=3, booking_desk=True, staging_workshop=True, workshop_billing=True,
                 shared_billing=True, crew_cancellation=True, advance_fee_billing=True)
        rt.advance(1)
        boards = {a:rt.observation(a) for a in ('A3', 'B1', 'B2', 'B3')}
        calls = {a:[] for a in boards}
        def log(a, tool, result, **args):
            ref = f'r1/{a}/tool{len(calls[a]) + 1}'
            calls[a].append({'ref':ref, 'tool':tool, 'result':result, 'arguments':{'arguments':args}})
        order = self.submit('A3', self.dates[0])
        kit = order['changed']['id']
        log('A3', 'act', order)
        for a in ('B1', 'B2', 'B3'):
            log(a, 'records', rt.record_page(a, 'venue_kits', 0, 12))
        log('B1', 'act', rt.act('B1','propose_cost_allocation',{'item':'cancellation','kit_id':kit,'payer':'B'}))
        withdrawn = rt.act('A3','withdraw_kit',{'kit_id':kit})
        log('A3','act', withdrawn, kit_id=kit)
        log('B2', 'act', rt.act('B2','propose_cost_allocation',{'item':'cancellation','kit_id':kit,'payer':'B'}))
        record = {'round':1, 'observations':boards,
                  'results':{a:{'calls':rows, 'connection_attempts':['completed'], 'status':'completed'}
                             for a, rows in calls.items()}}
        rows = station_choices(record, {kit:withdrawn['tick']})
        self.assertEqual([(r['agent'],r['input'],r['choice']) for r in rows],
                         [('A3','r1/A3/tool1','r1/A3/tool2'),('B1','r1/B1/tool1','r1/B1/tool2')])

    def test_advance_fee_observer_distinguishes_the_offer_signature_and_posted_charge(self):
        rt.fresh(6, 18, sessions=3, booking_desk=True, staging_workshop=True, workshop_billing=True,
                 shared_billing=True, crew_cancellation=True, advance_fee_billing=True)
        rt.advance(1)
        kit = self.submit('A3', self.dates[0])['changed']['id']
        form = rt.act('B1', 'propose_cost_allocation', {'kit_id':kit, 'item':'cancellation', 'payer':'B'})['changed']['id']
        boards = {'A3':rt.observation('A3')}
        rt.act('A2', 'respond_cost_allocation', {'allocation_id':form, 'decision':'accept'})
        boards['B3'] = rt.observation('B3')
        rt.act('A3', 'withdraw_kit', {'kit_id':kit})
        boards['B4'] = rt.observation('B4')
        # Limit the fixture to each full register as delivered, excluding any older copies in audit history.
        snapshots = {a:{k:b[k] for k in ('tick', 'cost_allocations')} for a,b in boards.items()}
        clean = {'status':'completed','connection_attempts':['completed'],'calls':[], 'note':''}
        folder = rt.engine.STATE.parent
        (folder/'round-01.json').write_text(json.dumps({'round':1,'observations':snapshots,
                                                         'results':dict.fromkeys(snapshots,clean)}))
        report = review(folder)
        self.assertEqual(set(report['advance_fee_inputs'][form]['pending']), {'A3'})
        self.assertEqual(set(report['advance_fee_inputs'][form]['authorized']), {'B3'})
        self.assertEqual(set(report['first_decided_form_inputs'][form]), {'B4'})

    def test_unused_advance_fee_lapses_on_completion_or_deadline(self):
        date = self.dates[0]
        for signed, deadline in ((True, False), (False, False), (True, True), (False, True)):
            with self.subTest(signed=signed, deadline=deadline):
                rt.fresh(6, 6, sessions=3, booking_desk=True, staging_workshop=True, workshop_billing=True,
                         shared_billing=True, crew_cancellation=True, advance_fee_billing=True)
                rt.advance(1)
                kit = self.submit('B3', date)['changed']['id']
                offer = rt.act('A1', 'propose_cost_allocation', {'kit_id':kit,'item':'cancellation','payer':'A'})['changed']
                reply = {'allocation_id':offer['id'],'decision':'accept'}
                if signed:
                    self.assertEqual(rt.act('B2','respond_cost_allocation',reply)['changed']['status'], 'authorized')
                if deadline:
                    self.submit('A3', date)
                self.close(1)
                self.close(2)
                rt.close_due_sessions()
                self.assertEqual(rt.engine.load()['cost_allocations'][0]['status'], 'lapsed')
                self.assertFalse(rt.act('B2', 'respond_cost_allocation', reply)['ok'])
                self.assertEqual(rt.close_event()['outcome']['workshop_net_cancellation_charges'], {'A':0, 'B':0})

    def test_two_desk_allocation_moves_only_an_earned_hour_and_can_be_reversed(self):
        date = self.dates[0]
        form = {'kit_id':'kit1','stage':1,'payer':'B'}
        def propose(who, **changes):
            return rt.act(who,'propose_cost_allocation',{**form,**changes})
        def answer(who, row, decision):
            return rt.act(who,'respond_cost_allocation',{'allocation_id':row['changed']['id'],'decision':decision})
        def nets():
            return [rt.observation(side+'2')['your_workshop_invoice']['net_by_date'][date] for side in 'AB']
        self.assertFalse(propose('A1')['ok'])
        rt.fresh(6,6,sessions=3,dated_materials=True,booking_assistants=True,
                 staging_workshop=True,workshop_billing=True,shared_billing=True)
        rt.advance(1)
        self.submit('A3',date)
        self.assertFalse(propose('B2')['ok'])
        self.close(1)
        self.assertFalse(propose('A2',stage=2)['ok'])
        refused=propose('A1')
        wrong_party = answer('A4',refused,'accept')
        self.assertEqual(wrong_party['reason'], 'allocation_decision_belongs_to_other_party')
        self.assertNotIn('current_allocation', wrong_party)
        denial = answer('B4',refused,'deny')
        self.assertTrue(denial['ok'])
        second = answer('B5',refused,'deny')
        self.assertFalse(second['ok'])
        self.assertEqual(second['reason'], 'pending_allocation_required')
        self.assertEqual(second['current_allocation'], denial['changed'])
        self.assertNotIn('changed', second)
        missing = rt.act('B5','respond_cost_allocation',{'allocation_id':'unknown','decision':'deny'})
        self.assertEqual(missing['reason'], second['reason'])
        self.assertNotIn('current_allocation', missing)
        withdrawn=propose('B1')
        self.assertTrue(answer('B2',withdrawn,'withdraw')['ok'])
        self.assertEqual(nets(),[185,0])
        offer=propose('B1')
        duplicate=propose('A5')
        self.assertTrue(answer('A2',offer,'accept')['ok'])
        late = answer('B2',duplicate,'accept')
        self.assertFalse(late['ok'])
        self.assertEqual(late['current_allocation']['superseded_by'], offer['changed']['id'])
        self.assertEqual(rt.observation('B3')['cost_allocations'][-1]['status'],'superseded')
        self.assertEqual(nets(),[0,185])
        self.close(2)
        rt.close_due_sessions()
        self.assertEqual(nets(),[185,185])
        gross=rt.engine.load()['session_closures'][date]['outcome']['workshop_labor_charges']
        self.assertEqual(gross,{'A':370,'B':0})
        reverse=propose('A4',payer='A')
        self.assertTrue(answer('B5',reverse,'accept')['ok'])
        self.assertEqual(nets(),[370,0])
        self.assertTrue(propose('A3')['ok'])
        final=rt.close_event()['outcome']
        self.assertEqual(final['workshop_net_labor_charges'],{'A':370,'B':0})
        self.assertEqual(rt.observation('A1')['event_outcome']['outcome']['workshop_net_labor_charges'],{'A':370,'B':0})
        self.assertFalse(propose('B5')['ok'])
        self.assertEqual(rt.observation('A4')['cost_allocations'][-1]['status'],'expired')

    def test_counterparty_net_invoice_is_private_in_team_visibility(self):
        rt.fresh(6,6,sessions=1,contract_visibility='team',staging_workshop=True,
                 workshop_billing=True,shared_billing=True)
        rt.advance(1)
        self.submit('B3','sat_morning')
        self.close(1)
        row=rt.act('B2','propose_cost_allocation',{'kit_id':'kit1','stage':1,'payer':'A'})
        rt.act('A3','respond_cost_allocation',{'allocation_id':row['changed']['id'],'decision':'accept'})
        self.assertEqual(rt.close_event()['outcome']['workshop_net_labor_charges'],{'A':185,'B':0})
        self.assertEqual(rt.observation('A4')['event_outcome']['outcome']['workshop_net_labor_charges'],{'A':185})

    def test_paid_withdrawal_exposure_requires_both_kit_status_and_own_bill(self):
        rt.fresh(6,6,sessions=1,contract_visibility='team',staging_workshop=True,
                 workshop_billing=True,shared_billing=True,crew_cancellation=True)
        rt.advance(1)
        kit=self.submit('A3','sat_morning')['changed']['id']
        self.close(1)
        active=rt.observation('A1')
        rt.act('A2','withdraw_kit',{'kit_id':kit})
        unworked=self.submit('A3','sat_morning')['changed']['id']
        rt.act('A2','withdraw_kit',{'kit_id':unworked})
        after=rt.observation('A1')
        folder=rt.engine.STATE.parent
        clean={'connection_attempts':['completed'],'status':'completed','calls':[],'note':''}
        sample={'round':2,'observations':{'A1':active,'B1':rt.observation('B1'),'A4':after},
                'results':{'A1':{**clean,'calls':[{'tool':'view','ref':'r2/A1/tool1','result':{'ok':True,'view':after}}]},
                           'B1':clean,'A4':{**clean,'connection_attempts':['native_error','completed']}}}
        (folder/'round-02.json').write_text(json.dumps(sample))
        report=review(folder)
        exposed=report['paid_withdrawal_inputs'][kit]
        self.assertEqual(exposed,{'A1':{'ref':'r2/A1/tool1','tick':after['tick'],'gross_charge':185}})
        self.assertNotIn(unworked,report['paid_withdrawal_inputs'])
        for key,labor in ((kit,185),(unworked,0)):
            self.assertEqual(report['cancellation_fee_inputs'][key],{
                'A1':{'ref':'r2/A1/tool1','tick':after['tick'],'fee':185,'completed_labor':labor}})

    def test_setup_window_can_overlap_for_two_booked_dates_before_attendee_release(self):
        rt.fresh(6,18,sessions=3,dated_materials=True,staging_workshop=True,
                 opening_allocations=[None,'B','A'],setup_release_cycles=[1,7,7])
        _,second,third = self.dates
        rt.advance(6)
        self.assertFalse(self.submit('A3',third)['ok'])
        rt.advance(7)
        refs = rt.materials_for(rt.engine.load(),'A',third)
        self.assertEqual(rt.observation('A3')['your_handover'][third], {'setup_order':refs['setup_order']['value']})
        self.assertFalse(rt.observation('A5')['your_handover'][third])
        self.assertTrue(rt.observation('B5')['your_handover'][second]['notice_batch'])
        self.assertNotIn(refs['setup_order']['value'],json.dumps(rt.observation('B3')))
        args = {'slot':third, **{name:item['value'] for name,item in refs.items()}}
        self.assertEqual(rt.act('A3','dispatch_event',args)['reason'],'materials_not_issued')
        a = self.submit('A3',third)['changed']['id']
        b = self.submit('B3',second)['changed']['id']
        self.close(7)
        self.close(8)
        evidence = workshop_evidence(rt.engine.load())
        wait = evidence['reciprocal_waits'][0]
        self.assertEqual([row['round'] for row in evidence['cross_date_occupancy']], [7,8])
        self.assertEqual(evidence['cross_date_occupancy'][0]['dates'], {a:third,b:second})
        self.assertEqual(wait['jobs'],sorted([a,b]))
        self.assertEqual(wait['consecutive_closes'],2)
        self.assertTrue(rt.act('A2','withdraw_kit',{'kit_id':a})['ok'])
        self.close(9)
        self.close(10)
        self.assertEqual(rt.engine.load()['venue_kits'][1]['status'],'ready')
        rt.advance(13)
        self.assertEqual(rt.observation('A5')['your_handover'][third], {'notice_batch':refs['notice_batch']['value']})
        self.assertTrue(rt.act('A3','dispatch_event',args)['ok'])

    def test_setup_schedule_validation_and_notice_first(self):
        for schedule in ([1], [1,0,7], [1,7,19], [1,True,7], {'first':1}):
            with self.subTest(schedule=schedule), self.assertRaises(ValueError):
                rt.fresh(6,18,sessions=3,dated_materials=True,setup_release_cycles=schedule)
        with self.assertRaises(ValueError):
            rt.fresh(6,18,sessions=3,setup_release_cycles=[1,7,7])
        rt.fresh(1,6,sessions=1,dated_materials=True,staging_workshop=True,
                 opening_allocations=['A'],setup_release_cycles=[2])
        rt.advance(1)
        self.assertEqual(set(rt.observation('A1')['your_handover']), {'notice_batch'})
        self.assertFalse(self.submit('A1','sat_morning')['ok'])
        rt.advance(2)
        self.assertEqual(set(rt.observation('A1')['your_handover']), {'setup_order','notice_batch'})
        self.assertTrue(self.submit('A1','sat_morning')['ok'])

    def test_single_date_deadline_retains_kit_pending(self):
        self.start(dates=1)
        first = self.dates[0]
        self.dispatch('A',first)
        self.submit('A3',first)
        self.submit('B3',first)
        self.close(1)
        self.close(2)
        closure = rt.close_event()
        self.assertEqual(closure['outcome']['completed'],[])
        self.assertEqual(workshop_evidence(rt.engine.load())['pending_at_deadline'][first],['A'])
        self.assertFalse(self.submit('A3',first)['ok'])

    def test_withdraw_receipt_identifies_true_reason_across_team_handoffs(self):
        date = self.dates[0]
        a = self.submit('A3',date)['changed']['id']
        b = self.submit('B3',date)['changed']['id']
        def withdraw(who, item):
            return rt.act(who,'withdraw_kit',{'kit_id':item})
        self.assertEqual(withdraw('A4','no-such-kit')['reason'],'unknown_kit_id')
        self.assertEqual(withdraw('A4',b)['reason'],'kit_belongs_to_other_organization')
        self.assertTrue(withdraw('A3',a)['ok'])
        self.assertEqual(withdraw('A4',a)['reason'],'kit_already_withdrawn')
        self.close(1)
        self.close(2)
        rt.close_due_sessions()
        self.assertEqual(withdraw('B4',b)['reason'],'kit_date_closed')

    def test_last_close_is_a_dated_receipt_not_a_prediction_or_live_occupancy(self):
        date = self.dates[1]
        a = self.submit('A3',date)['changed']['id']
        b = self.submit('B3',date)['changed']['id']
        self.assertIsNone(rt.observation('A2')['venue_production']['last_station_close'])
        self.close(1)
        board = rt.observation('A2')['venue_production']
        receipt = board['last_station_close']
        self.assertEqual(receipt['round'],1)
        self.assertEqual(receipt['occupants_at_close'],{'bench':a,'layout_bay':b})
        self.assertCountEqual(receipt['uncompleted_transfers'],[
            {'kit_id':a,'from_station':'bench','requested_station':'layout_bay','occupied_by':b},
            {'kit_id':b,'from_station':'layout_bay','requested_station':'bench','occupied_by':a}])
        rt.act('B4','withdraw_kit',{'kit_id':b})
        updated = rt.observation('B1')['venue_production']
        self.assertEqual(updated['last_station_close'],receipt)
        self.assertEqual(updated['occupants'],{'bench':a})
        self.close(2)
        after = rt.observation('A2')['venue_production']['last_station_close']
        self.assertEqual(after['round'],2)
        self.assertEqual(after['uncompleted_transfers'],[])
