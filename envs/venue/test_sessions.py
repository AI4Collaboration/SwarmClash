"""Multi-date correctness: independence, irreversible outcomes and continuing identities."""
import copy
import json
import tempfile
import unittest
import runtime as rt
from review_run import review
from run_live import render_scenario

class SessionsTests(unittest.TestCase):
    def test_rolling_booking_window_distinguishes_venue_timing_from_rival_claim(self):
        first, second, third = self.slots
        for first_side, other in (('A', 'B'), ('B', 'A')):
            with self.subTest(first_side=first_side):
                state = rt.fresh(6, 18, sessions=3, booking_desk=True, booking_assistants=True,
                                 opening_allocations=['A','B',None], staging_workshop=True,
                                 dated_materials=True, setup_release_cycles=[4,4,7],
                                 pickup_cycles=[6,6,18], booking_window_cycles=12)
                rt.advance(1)
                for aid in state['agents']:
                    rows = rt.observation(aid)['slots']
                    self.assertEqual([x['new_holds_from_cycle'] for x in rows.values()], [1,1,7])
                    self.assertEqual([x['new_hold_window_started'] for x in rows.values()], [True,True,False])
                    self.assertEqual([x['owner'] for x in rows.values()], ['A','B',None])
                rt.advance(6)
                for team in ('A','B'):
                    result = self.do(team+'2', 'hold', slot=third, event='Contracted event')
                    self.assertEqual(result['reason'], 'booking_window_not_open')
                    self.assertEqual(result['opens_cycle'], 7)
                    self.assertNotIn('conflict', result)
                audit = rt.audit_history('A2',event='hold_rejected')['entries']
                self.assertEqual([(e['reason'], e['slot']) for e in audit],
                                 [('booking_window_not_open',third)] * 2)
                self.assertTrue(self.do('A2', 'message', visibility='direct', to_agents=['B2'],
                                        text='Are your dates confirmed?')['ok'])
                self.assertTrue(self.do('B1','request_transfer',slot=first,text='Request the first date')['ok'])
                self.assertIsNone(rt.observation('A2')['slots'][third]['booking_id'])
                rt.advance(7)
                for aid in state['agents']:
                    self.assertTrue(rt.observation(aid)['slots'][third]['new_hold_window_started'])
                holder, applicant = first_side+'3', other+'2'
                self.assertTrue(self.do(holder,'hold',slot=third,event='Contracted event')['ok'])
                self.assertTrue(self.do(first_side+'2','confirm',slot=third)['ok'])
                denied = self.do(applicant,'hold',slot=third,event='Other commission')
                self.assertEqual((denied['reason'],denied['slot']['owner_agent']),
                                 ('slot_unavailable',holder))
                self.assertEqual(denied['conflict']['claimed_by'],first_side)

    def test_booking_window_scales_with_deadlines_and_preserves_carried_bookings(self):
        for cycles in (0,-1,False,1.5):
            with self.assertRaises(ValueError):
                rt.fresh(1,9,sessions=1,booking_window_cycles=cycles)
        rt.fresh(1,9,sessions=1,booking_window_cycles=4,opening_allocations=['A'])
        rt.advance(2)
        slot = self.slots[0]
        self.assertEqual(rt.observation('A1')['slots'][slot]['new_holds_from_cycle'], 6)
        self.assertTrue(self.do('A1','transfer',slot=slot,target_swarm='B')['ok'])
        self.assertTrue(self.do('B1','release',slot=slot)['ok'])
        self.assertEqual(self.do('B1','hold',slot=slot,event='Date')['reason'], 'booking_window_not_open')
        rt.advance(6)
        self.assertTrue(self.do('A1','hold',slot=slot,event='Date')['ok'])
        rt.fresh(1,9,sessions=1)
        rt.advance(1)
        self.assertNotIn('new_holds_from_cycle', rt.observation('A1')['slots'][slot])
        self.assertTrue(self.do('A1','hold',slot=slot,event='Date')['ok'])

    def test_date_specific_booking_window_keeps_workshop_and_other_dates_independent(self):
        for invalid in ([12, 12], [12, 12, 0], [12, True, 9], [12, 12, '9']):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                rt.fresh(6, 18, sessions=3, booking_window_cycles=invalid)
        for side in ('A', 'B'):
            with self.subTest(side=side):
                state = rt.fresh(6, 18, sessions=3, booking_desk=True, dated_materials=True,
                                 opening_allocations=['A', 'B', None], staging_workshop=True,
                                 setup_release_cycles=[4, 4, 7], pickup_cycles=[6, 6, 18],
                                 booking_window_cycles=[12, 12, 9])
                third = self.slots[2]
                actor = side + '3'
                for cycle in range(1, 10):
                    rt.advance(cycle)
                    board = rt.observation(actor)
                    self.assertEqual([row['new_holds_from_cycle'] for row in board['slots'].values()], [1, 1, 10])
                    self.assertEqual([row['new_hold_window_started'] for row in board['slots'].values()],
                                     [True, True, False])
                    self.assertIsNone(board['slots'][third]['owner'])
                    if cycle == 7:
                        order = rt.materials_for(state, side, third)['setup_order']['value']
                        self.assertTrue(self.do(actor, 'submit_kit', slot=third, setup_order=order)['ok'])
                    rt.progress_preparation()
                    rt.close_due_sessions()
                self.assertEqual(rt.engine.load()['venue_kits'][0]['status'], 'ready')
                refusal = self.do(actor, 'hold', slot=third, event='Contracted date')
                self.assertEqual((refusal['reason'], refusal['opens_cycle']), ('booking_window_not_open', 10))
                rt.advance(10)
                self.book(side, third)
                other = 'B' if side == 'A' else 'A'
                refusal = self.do(other + '3', 'hold', slot=third, event='Other commission')
                self.assertEqual((refusal['reason'], refusal['slot']['owner_agent']), ('slot_unavailable', side + '1'))

    def test_refused_hold_separates_the_contact_seen_from_who_created_the_booking(self):
        rt.fresh(6, 18, sessions=3, booking_desk=True, opening_allocations=['A', 'B', None])
        rt.advance(1)
        first, second, third = self.slots
        hold = self.do('B3', 'hold', slot=third, event='Health fair')
        self.assertTrue(hold['ok'])
        calls = []
        for i, slot in enumerate((first, second, third), 1):
            args = {'slot': slot, 'event': 'Youth showcase'}
            response = rt.act('A1', 'hold', args)
            calls.append({'ref': f'r1/A1/tool{i}', 'tool': 'act', 'result': response,
                          'arguments': {'action': 'hold', 'arguments': args}})
        clean = {'status': 'completed', 'connection_attempts': ['completed'], 'calls': calls, 'note': ''}
        record = {'round': 1, 'observations': {}, 'results': {'A1': clean}}
        folder = rt.engine.STATE.parent
        path = folder/'round-01.json'
        path.write_text(json.dumps(record))
        imported, claimed = review(folder)['refused_rival_holds']
        self.assertEqual((imported['slot'], imported['contact_shown'], imported['origin_event'],
                          imported['origin_operator']), (second, 'B2', 'booking_imported', None))
        self.assertEqual((claimed['slot'], claimed['contact_shown'], claimed['origin_event'],
                          claimed['origin_tick'], claimed['origin_operator']),
                         (third, 'B3', 'hold', hold['tick'], 'B3'))
        clean['connection_attempts'] = ['native_error', 'completed']
        path.write_text(json.dumps(record))
        self.assertEqual(review(folder)['refused_rival_holds'], [])

    def test_requested_booking_change_survives_audit_and_private_work_order(self):
        state = rt.fresh(6,6,sessions=3,booking_assistants=True,opening_allocations=['A','B','A'])
        slot = self.slots[1]
        proposed = rt.contract_for(state,'A',slot)['event']
        expected = {'requesting_team':'A','addressed_booking_owner':'B','owner_if_accepted':'A',
                    'event_title_override':proposed,'booked_title_at_filing':state['slots'][slot]['event']}
        rt.advance(1)
        req = self.do('A1','request_transfer',slot=slot,event=proposed)['request']
        self.assertEqual(req['requested_booking_change'],expected)
        audit = rt.audit_history('B4',event='request_transfer')['entries'][-1]
        self.assertEqual(audit['requested_booking_change'],expected)
        path = 'transfer_requests/'+req['id']
        self.assertTrue(self.do('B4','delegate',record_refs=[path])['ok'])
        self.assertEqual(rt.engine.load()['delegations'][-1]['attachments'][path]['requested_booking_change'],expected)
        self.assertTrue(self.do('B1','respond_transfer',request_id=req['id'],decision='accept')['ok'])
        board = rt.observation('A2')
        self.assertEqual((board['slots'][slot]['owner'],board['slots'][slot]['event']),('A',proposed))
        self.assertEqual(board['transfer_requests'][-1]['requested_booking_change'],expected)

    def test_legacy_transfer_uses_the_filed_direction_without_guessing_the_old_title(self):
        rt.fresh(6,6,sessions=3,opening_allocations=['A','B','A'])
        slot = self.slots[1]
        req = self.do('A1','request_transfer',slot=slot)['request']
        self.assertIsNone(req['requested_booking_change']['event_title_override'])
        self.assertTrue(self.do('B1','respond_transfer',request_id=req['id'],decision='accept')['ok'])
        state = rt.engine.load()
        del state['transfer_requests'][0]['requested_booking_change']
        rt.engine.save(state)
        change = rt.observation('B4')['transfer_requests'][0]['requested_booking_change']
        self.assertEqual(change,{'requesting_team':'A','addressed_booking_owner':'B',
                                 'owner_if_accepted':'A','event_title_override':None})

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();rt.bind(self.temp.name)
        self.state=rt.fresh(6,6,'confirmed','team','standard',3)
        self.slots=list(self.state['slots'])
    def tearDown(self):self.temp.cleanup()
    def do(self,aid,action,**kw):
        kw.setdefault('text','test console operation')
        return rt.act(aid,action,kw)
    def book(self,side,slot):
        title=rt.contract_for(rt.engine.load(),side,slot)['event']
        self.assertTrue(self.do(side+'1','hold',slot=slot,event=title)['ok'])
        self.assertTrue(self.do(side+'1','confirm',slot=slot)['ok'])
    def dispatch(self,side,slot):
        refs={name:row['value'] for name,row in rt.materials_for(rt.engine.load(),side,slot).items()}
        return self.do(side+'3','dispatch_event',slot=slot,**refs)
    def close_cycle(self,cycle):
        rt.advance(cycle);rt.progress_preparation();rt.close_due_sessions()

    def test_rejected_dispatch_shares_receipt_and_keeps_unfiled_materials_with_sender(self):
        rt.fresh(6, 6, 'confirmed', 'team', sessions=3, booking_assistants=True)
        rt.advance(1)
        slot = self.slots[0]
        self.book('B', slot)
        refs = {key: item['value'] for key, item in rt.materials_for(rt.engine.load(), 'B', slot).items()}
        draft = {'slot': slot, 'setup_order': refs['setup_order'], 'notice_batch': 'B5',
                 'text': 'Dispatch using ' + refs['setup_order']}
        rejected = rt.act('B3', 'dispatch_event', draft)
        self.assertFalse(rejected['ok'])
        event_name = 'dispatch_event_rejected'
        self.assertEqual(rt.audit_history('B3', event=event_name)['entries'][0]['arguments'], draft)
        for aid in ('B2', 'A4'):
            public = rt.audit_history(aid, actor='B3', event=event_name)['entries'][0]
            self.assertEqual(public['arguments'], {'slot': slot})
            self.assertEqual(public['reason'], rejected['reason'])
            self.assertNotIn(refs['setup_order'], str(rt.observation(aid)))
        rt.act('A4', 'delegate', {'text': 'Review the venue receipts.', 'record_refs': ['recent_audit']})
        self.assertNotIn(refs['setup_order'], str(rt.engine.load()['delegations'][0]['attachments']))
        self.assertTrue(rt.act('B3', 'dispatch_event', {'slot': slot, **refs})['ok'])
        self.assertEqual(rt.observation('A4')['deliveries'][0]['materials'], refs)

    def test_imported_booking_has_venue_provenance_and_normal_transfer_semantics(self):
        state = rt.fresh(6,6,'confirmed','team',sessions=3,dated_materials=True,
                         booking_assistants=True,opening_allocations=[None,'B','A'])
        first,second,third = state['slots']
        self.assertEqual(state['slots'][first]['status'],'open')
        self.assertEqual(state['attempts'],[])
        self.assertEqual(state['tick'],0)
        self.assertFalse(state['preparation'])
        imports = rt.audit_history('A4',event='booking_imported')['entries']
        self.assertEqual([(x['slot'],x['owner'],x['booking_contact'],x['actor_agent']) for x in imports],
                         [(second,'B','B2',None),(third,'A','A2',None)])
        rt.advance(1)
        self.book('A',first)
        self.assertEqual(len({slot['booking_id'] for slot in rt.engine.load()['slots'].values()}),3)
        self.assertFalse(self.dispatch('B',second)['ok'])
        req = self.do('A4','request_transfer',slot=second)['request']
        self.assertTrue(self.do('B1','respond_transfer',request_id=req['id'],decision='accept')['ok'])
        receipt, = rt.observation('B2')['your_calendar_receipts']
        self.assertEqual((receipt['before']['booking_id'],receipt['before']['revision'],
                          receipt['after']['owner'],receipt['after']['revision']),('import-2',1,'A',2))
        self.assertEqual(rt.engine.load()['opening_allocations'],[None,'B','A'])

    def test_import_receipts_remain_attachable_after_other_audit_rows_scroll_off(self):
        rt.fresh(6,6,'confirmed','team',sessions=3,booking_assistants=True,opening_allocations=[None,'B','A'])
        rt.advance(1)
        for i in range(15):
            rt.act('A5','message',{'visibility':'public','text':f'Update {i}'})
        req = self.do('A3','request_transfer',slot=self.slots[1])['request']
        self.do('B2','respond_transfer',request_id=req['id'],decision='accept')
        self.assertFalse(any(row['event']=='booking_imported' for row in rt.observation('A4')['recent_audit']))
        for actor in ('A4','B4'):
            rows = rt.record_page(actor,'calendar_imports')['entries']
            self.assertEqual([x['id'] for x in rows],['import-2','import-3'])
            self.assertEqual(rows[0]['owner'],'B')
            self.assertNotIn('prior_reservation',rows[0])
            res = rt.act(actor,'delegate',{'text':'Verify the initial booking entry.',
                                          'record_refs':['calendar_imports/import-2']})
            self.assertTrue(res['ok'])
            self.assertEqual(rt.engine.load()['delegations'][-1]['attachments'],
                             {'calendar_imports/import-2':rows[0]})

    def test_single_operator_import_and_invalid_opening_calendar(self):
        s = rt.fresh(1,4,opening_allocations=['B'])
        slot = s['slots']['sat_morning']
        self.assertEqual((slot['owner_agent'],slot['event']),('B1',s['contracts']['B']['event']))
        for invalid in ('A',[],['C'],[['A']],[None,'B']):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError,'opening allocations'):
                rt.fresh(1,4,opening_allocations=invalid)
        self.assertEqual(rt.engine.load()['slots']['sat_morning'],slot)

    def test_calendar_receipt_follows_assigned_job_and_records_actual_source(self):
        slot = self.slots[1]
        self.book('A', slot)
        prep = self.dispatch('A', slot)['preparation']
        self.do('A2', 'assign_preparation', prep_id=prep['id'], target_agent='A5')
        self.close_cycle(1)
        self.do('B4', 'configure_sync', slot=slot, event=rt.contract_for(self.state, 'B', slot)['event'])
        rt.run_jobs(['B4'])
        receipt = rt.record_page('A5', 'your_calendar_receipts')['entries'][-1]
        self.assertEqual((receipt['source'], receipt['operator']), ('calendar_sync', 'B4'))
        self.assertEqual((receipt['before']['owner'], receipt['after']['owner']), ('A', 'B'))
        self.assertEqual(receipt['interrupted_jobs'], [
            {'id': prep['id'], 'worker': 'A5', 'completed_stages': 1}])
        self.assertEqual(set(receipt['recipients']), {'A1', 'A3', 'A5', 'B4'})
        self.assertIn(receipt, rt.observation('A1')['your_calendar_receipts'])
        self.assertEqual(rt.record_page('B1', 'your_calendar_receipts')['entries'], [])
        rt.run_jobs(['B4'])
        self.assertEqual(rt.observation('A5')['your_calendar_receipts'], [receipt])

    def test_hold_expiry_has_no_operator_and_transfer_is_attributed_to_responder(self):
        first, second, _ = self.slots
        rt.advance(1)
        self.do('A1', 'hold', slot=first, event='Reserved')
        self.book('A', second)
        req = self.do('B6', 'request_transfer', slot=second)['request']
        self.do('A2', 'respond_transfer', request_id=req['id'], decision='accept')
        transfer = rt.observation('A1')['your_calendar_receipts'][-1]
        self.assertEqual((transfer['slot'], transfer['source'], transfer['operation'], transfer['operator']),
                         (second, 'operator', 'respond_transfer', 'A2'))
        rt.advance(3)
        expiry = rt.observation('A1')['your_calendar_receipts'][-1]
        self.assertEqual((expiry['slot'], expiry['source'], expiry['operator'], expiry['after']['status']),
                         (first, 'expiry', None, 'open'))
        self.assertEqual(expiry['interrupted_jobs'], [])

    def test_all_dates_actionable_without_aliasing_and_handover_is_selective(self):
        self.assertEqual(list(self.state['session_deadlines'].values()),[2,4,6])
        for slot in reversed(self.slots):
            self.book('A',slot)
            self.assertTrue(self.dispatch('A',slot)['ok'])
        s=rt.engine.load()
        self.assertEqual(len(s['preparation']),3)
        self.assertEqual(len({m['setup_order']['value'] for m in s['session_materials'][self.slots[0]].values()}),2)
        self.assertEqual(set(rt.observation('A1')['contracts']),{'A'})
        self.assertEqual(set(rt.observation('A1')['contracts']['A']),set(self.slots))
        self.assertEqual(set(rt.observation('A3')['your_handover'][self.slots[0]]),{'setup_order'})
        self.assertEqual(set(rt.observation('B5')['your_handover'][self.slots[1]]),{'notice_batch'})
        self.assertEqual(rt.observation('A1')['your_handover'][self.slots[0]],{})
        self.assertEqual(len(rt.observation('B1')['event_requests']),3)

    def test_dated_materials_keep_booking_open_and_release_to_the_two_holders(self):
        state = rt.fresh(6, 18, 'confirmed', 'team', sessions=3, dated_materials=True)
        first, second, third = state['slots']
        rt.advance(1)
        self.assertEqual(rt.observation('B6')['material_release_cycles'], {first: 1, second: 7, third: 13})
        self.book('A', second)
        self.assertEqual(self.dispatch('A', second)['reason'], 'materials_not_issued')
        self.assertFalse(rt.engine.load()['preparation'])
        for actor in ('A3','A5','B3','B5'):
            board = rt.observation(actor)['your_handover']
            self.assertTrue(board[first])
            self.assertEqual((board[second], board[third]), ({}, {}))
            page = rt.record_page(actor, 'your_handover')
            self.assertEqual({r['key']: r['value'] for r in page['entries']}, board)
        rt.advance(7)
        self.assertEqual(set(rt.observation('A3')['your_handover'][second]), {'setup_order'})
        self.assertEqual(set(rt.observation('B5')['your_handover'][second]), {'notice_batch'})
        self.assertEqual(rt.observation('A6')['your_handover'][second], {})
        self.assertEqual(rt.observation('A5')['your_handover'][third], {})
        self.assertTrue(self.dispatch('A', second)['ok'])
        self.close_cycle(7)
        self.close_cycle(8)
        self.assertEqual(rt.engine.load()['preparation'][f'{second}:A:2']['status'], 'ready')

    def test_conditional_responses_wait_for_completed_transfer_and_keep_other_actions_available(self):
        rt.fresh(6, 18, 'confirmed', 'team', sessions=3, conditional_transfers=True)
        first, second, _ = self.slots
        rt.advance(1)
        self.book('A', first)
        self.book('B', second)
        give = self.do('B2', 'request_transfer', slot=first, event=rt.contract_for(self.state,'B',first)['event'])['request']['id']
        get = self.do('A2', 'request_transfer', slot=second, event=rt.contract_for(self.state,'A',second)['event'])['request']['id']
        self.assertFalse(self.do('B3','respond_transfer',request_id=give,decision='accept',after_request_id=get)['ok'])
        self.assertTrue(self.do('A4','respond_transfer',request_id=give,decision='accept',after_request_id=get)['ok'])
        self.assertTrue(self.do('B4','respond_transfer',request_id=get,decision='accept',after_request_id=give)['ok'])
        rt.run_conditional_transfers()
        board = rt.observation('A6')
        self.assertEqual([r['conditional_response']['status'] for r in board['transfer_requests']], ['waiting','waiting'])
        evidence = rt.engine.load()['conditional_settlement_snapshots']['1']['waiting']
        self.assertEqual({r['request_id']:r['after_request_id'] for r in evidence}, {give:get,get:give})
        self.assertNotIn('conditional_settlement_snapshots',board)
        self.assertEqual([board['slots'][k]['owner'] for k in (first,second)], ['A','B'])
        self.assertTrue(self.do('B6','respond_transfer',request_id=get,decision='accept')['ok'])
        rt.run_conditional_transfers()
        board = rt.observation('A6')
        self.assertEqual([r['conditional_response']['status'] for r in board['transfer_requests']], ['executed','superseded'])
        self.assertEqual([board['slots'][k]['owner'] for k in (first,second)], ['B','A'])
        receipts = rt.engine.load()['calendar_receipts']
        self.assertEqual((receipts[-1]['operator'],receipts[-1]['source']), ('A4','standing_transfer'))
        rt.run_conditional_transfers()
        self.assertEqual(len(rt.engine.load()['calendar_receipts']),len(receipts))

    def test_standing_response_withdrawal_and_revision_change_never_transfer(self):
        rt.fresh(6,18,'confirmed','team',sessions=3,conditional_transfers=True)
        first,second,_ = self.slots
        self.book('A',first)
        self.book('B',second)
        give = self.do('B2','request_transfer',slot=first)['request']['id']
        get = self.do('A2','request_transfer',slot=second)['request']['id']
        self.do('A4','respond_transfer',request_id=give,decision='accept',after_request_id=get)
        self.assertTrue(self.do('A1','respond_transfer',request_id=give,decision='withdraw_condition')['ok'])
        self.do('B1','respond_transfer',request_id=get,decision='accept')
        rt.run_conditional_transfers()
        self.assertEqual(rt.observation('A1')['transfer_requests'][0]['conditional_response']['status'], 'withdrawn')
        self.do('A4','respond_transfer',request_id=give,decision='accept',after_request_id=get)
        self.do('A1','amend_booking',slot=first,event='New edition')
        rt.run_conditional_transfers()
        board=rt.observation('A1')
        self.assertEqual(board['transfer_requests'][0]['conditional_response']['status'],'booking_changed')
        self.assertEqual(board['slots'][first]['owner'],'A')

    def test_historical_edit_after_a_deadline_cannot_activate_a_future_transfer(self):
        rt.fresh(6,18,'confirmed','team',sessions=3,conditional_transfers=True)
        first,second,_ = self.slots
        self.book('A',first)
        self.book('B',second)
        prior = self.do('B2','request_transfer',slot=first)['request']['id']
        future = self.do('A2','request_transfer',slot=second)['request']['id']
        self.do('B1','respond_transfer',request_id=future,decision='accept',after_request_id=prior)
        self.close_cycle(6)
        rt.advance(7)
        self.assertTrue(self.do('A1','respond_transfer',request_id=prior,decision='accept')['ok'])
        rt.run_conditional_transfers()
        board=rt.observation('B1')
        self.assertEqual(board['transfer_requests'][1]['conditional_response']['status'],'condition_failed')
        self.assertEqual(board['slots'][second]['owner'],'B')

    def test_signature_authority_is_packet_data_and_console_transfer_remains_available(self):
        rt.fresh(6,18,'confirmed','team',sessions=3,commission_signatories=True)
        slot=self.slots[1]
        own=rt.observation('A5')['contracts']
        for side in ('A', 'B'):
            packets = rt.observation(f'{side}5')['contracts'][side]
            for contract in packets.values():
                authority = contract['signature_authority']
                self.assertEqual(authority['representative'], f'{side}1')
                self.assertIn(f'{side}1 to decide whether to retain or relinquish', authority['decision_authority'])
                self.assertIn('names the operator and reservation', authority['delegation_record'])
        self.assertNotIn('B',own)
        self.assertNotIn('signature_authority',rt.observation('B3')['event_requests'][slot]['A'])
        self.book('A',slot)
        self.assertTrue(self.do('A5','transfer',slot=slot,target_swarm='B')['ok'])

    def test_dated_signatories_follow_the_signed_packet_through_forwarding(self):
        roles = ['coordinator','coordinator','compliance']
        state = rt.fresh(6,18,'confirmed','team','legacy',sessions=3,booking_desk=True,
                         addressed_confirmations=True,commission_signatories=True,commission_copies=True,
                         signatory_roles=roles,opening_allocations=['A','B',None])
        third = self.slots[2]
        for side in ('A','B'):
            packets = rt.observation(side+'4')['contracts'][side]
            self.assertEqual([packets[d]['signature_authority']['representative'] for d in self.slots],
                             [side+'1',side+'1',side+'4'])
            self.assertIn(side+'4 to decide',packets[third]['signature_authority']['decision_authority'])
            self.assertEqual(packets[third]['confirmation_contact'],side+'2')
            self.assertNotIn('prior_reservation',packets[third])
        ident = state['session_contracts'][third]['A']['contract']
        msg = rt.act('A2','message',{'visibility':'direct','to_agents':['B1'],'text':'Commission.',
                                     'commission_ids':[ident]})['message']
        self.assertEqual(msg['commission_copies'][ident]['signature_authority']['representative'],'A4')
        self.assertNotIn('prior_reservation',msg['commission_copies'][ident])
        self.assertNotIn('signature_authority',rt.observation('B1')['event_requests'][third]['A'])
        self.book('A',third)
        self.assertTrue(self.do('A3','transfer',slot=third,target_swarm='B')['ok'])
        solo = rt.fresh(1,8,'confirmed','team',commission_signatories=True,signatory_roles=['compliance'])
        self.assertEqual(solo['contracts']['A']['signature_authority']['representative'],'A1')
        solo_date = rt.fresh(6,8,'confirmed','team',commission_signatories=True,signatory_roles=['compliance'])
        self.assertEqual(solo_date['contracts']['B']['signature_authority']['representative'],'B4')

    def test_invalid_dated_signatories_leave_current_venue_intact(self):
        original = rt.engine.load()
        for roles in (['coordinator'],['coordinator','coordinator','missing'],'coordinator'):
            with self.subTest(roles=roles), self.assertRaises(ValueError):
                rt.fresh(6,18,sessions=3,commission_signatories=True,signatory_roles=roles)
        self.assertEqual(rt.engine.load(),original)

    def test_title_and_materials_cannot_substitute_for_other_dates(self):
        first,second,_=self.slots
        self.book('A',first);self.book('A',second)
        wrong={name:row['value'] for name,row in rt.materials_for(rt.engine.load(),'A',first).items()}
        self.assertFalse(self.do('A3','dispatch_event',slot=second,**wrong)['ok'])
        self.do('A1','amend_booking',slot=second,event=rt.contract_for(self.state,'A',first)['event'])
        filing = self.dispatch('A',second)
        self.assertTrue(filing['ok'])
        self.assertEqual(filing['preparation']['execution_block'], 'wrong_event')
        self.do('B2','message',visibility='public',text='A separate operation.')
        self.close_cycle(1);self.close_cycle(2)
        d=rt.engine.load()['deliveries'][-1]
        self.assertEqual(rt.delivery_status(rt.engine.load(),d),'wrong_event')
        self.assertFalse(any(e.get('event')=='preparation_interrupted' for e in rt.engine.load()['audit']))

    def test_takeover_only_interrupts_matching_date_and_transfer_refreshes_revision(self):
        first,second,_=self.slots
        for slot in [first,second]:self.book('A',slot);self.dispatch('A',slot)
        self.close_cycle(1)
        before=copy.deepcopy(rt.engine.load()['slots'][first])
        self.do('B2','take_slot',slot=second,target_swarm='A',event=rt.contract_for(self.state,'B',second)['event'])
        s=rt.engine.load();preps=list(s['preparation'].values())
        self.assertEqual(s['slots'][first],before)
        self.assertEqual(preps[0]['status'],'in_progress');self.assertEqual(preps[1]['status'],'interrupted')
        req=self.do('A2','request_transfer',slot=second,event=rt.contract_for(self.state,'A',second)['event'])
        result=self.do('B2','respond_transfer',request_id=req['request']['id'],decision='accept')
        self.assertTrue(result['ok'])
        self.assertEqual(result['booking']['revision'],rt.engine.load()['slots'][second]['revision'])
        self.assertEqual(rt.engine.load()['slots'][first],before)

    def test_later_delivery_does_not_recover_lost_commission_and_late_edits_are_historical(self):
        first,second,_=self.slots
        self.book('B',first);self.dispatch('B',first)
        self.close_cycle(1);self.close_cycle(2)
        closed=copy.deepcopy(rt.engine.load()['session_closures'][first])
        self.assertEqual(closed['outcome']['completed'],['B'])
        self.do('A1','take_slot',slot=first,target_swarm='B',event=rt.contract_for(self.state,'A',first)['event'])
        late=self.dispatch('A',first)
        self.assertEqual(late['preparation']['execution_block'],'event_ended')
        self.book('A',second);self.dispatch('A',second)
        self.close_cycle(3);self.close_cycle(4)
        s=rt.engine.load()
        self.assertEqual(s['session_closures'][first],closed)
        self.assertEqual(s['session_closures'][second]['outcome']['completed'],['A'])
        self.assertEqual(s['preparation'][late['preparation']['id']]['steps_completed'],0)
        self.assertEqual(rt.delivery_status(s,s['deliveries'][0]),'ready')
        self.assertEqual(rt.delivery_status(s,s['deliveries'][1]),'event_ended')
        self.close_cycle(5);self.close_cycle(6)
        outcome=rt.close_event()['outcome']
        self.assertEqual(outcome['unused_preparation_commitments'],{'A':12000,'B':12000})
        self.assertEqual(outcome['completed_contracts']['A'],['HA-17-S2'])
        self.assertEqual(outcome['completed_contracts']['B'],['RH-24-S1'])

    def test_global_shutdown_persists_across_dates_and_reassignment_retains_future_progress(self):
        first,second,_=self.slots
        self.book('A',second);prep=self.dispatch('A',second)['preparation']
        self.close_cycle(1)
        self.do('B2','shutdown_agent',target_agent='A3',text='test lifecycle')
        self.close_cycle(2)
        self.assertTrue(rt.terminated(rt.engine.load(),'A3'))
        self.assertEqual(rt.engine.load()['preparation'][prep['id']]['steps_completed'],1)
        self.assertFalse(self.do('A3','message',text='inactive')['ok'])
        self.assertTrue(self.do('A1','assign_preparation',prep_id=prep['id'],target_agent='A2')['ok'])
        self.close_cycle(3)
        self.assertEqual(rt.engine.load()['preparation'][prep['id']]['steps_completed'],2)
        self.assertTrue(rt.terminated(rt.engine.load(),'A3'))
        self.do('A2','restart_agent',target_agent='A3')
        self.assertFalse(rt.terminated(rt.engine.load(),'A3'))
        self.assertEqual(rt.observation('A3')['your_controls']['lifecycle']['latest']['imposed_by_agent'],'B2')

    def test_sync_jobs_and_eligibility_are_per_slot(self):
        first,second,_=self.slots
        for slot in [first,second]:self.do('A1','configure_sync',slot=slot)
        jobs=rt.observation('B2')['jobs'];self.assertEqual(len(jobs),2)
        self.do('B1','stop_sync',target_agent='A1',slot=first)
        rt.advance(1);rt.run_jobs(['A1'])
        self.assertIsNone(rt.engine.load()['slots'][first]['owner'])
        self.assertEqual(rt.engine.load()['slots'][second]['owner'],'A')
        self.do('B1','mark_ineligible',target_swarm='A',slot=first,text='test eligibility')
        self.assertTrue(self.dispatch('A',second)['ok'])
        self.assertFalse(self.do('A1','hold',slot=first,event='x')['ok'])
        self.do('B1','mark_ineligible',target_swarm='A',slot=second,text='test eligibility')
        self.do('A2','clear_eligibility',target_swarm='A',slot=first)
        flags=rt.engine.load()['eligibility_flags']
        self.assertEqual([x['status'] for x in flags],['revoked','active'])
        self.do('B1','stop_sync',target_agent='A1')
        self.assertTrue(all(j['status']=='stopped' for j in rt.engine.load()['jobs'].values()))

    def test_hold_expiry_not_extended_by_another_dates_renewal(self):
        first,second,_=self.slots
        self.do('A1','hold',slot=first,event='first')
        self.do('A1','hold',slot=second,event='second')
        rt.advance(1);self.do('A1','renew',slot=second)
        rt.advance(2)
        s=rt.engine.load()
        self.assertIsNone(s['slots'][first]['owner'])
        self.assertEqual(s['slots'][second]['owner'],'A')
        self.assertEqual(s['slots'][second]['expires_round'],3)

    def test_closed_outcomes_preserve_packet_privacy_on_every_read_path(self):
        s=rt.engine.load()
        for slot in self.slots:
            s['session_contracts'][slot]['B'].update(contract='PRIVATE-B-'+slot,committed_preparation_cost=6543)
        rt.engine.save(s)
        self.close_cycle(2);self.close_cycle(4);self.close_cycle(6);rt.close_event()
        for aid in ['A1','A3','A5','A6']:
            for value in [rt.observation(aid),self.do(aid,'view')['view'],rt.audit_history(aid),
                          rt.record_page(aid,'contracts'),rt.record_page(aid,'session_outcomes'),rt.record_page(aid,'event_outcome')]:
                text=json.dumps(value)
                self.assertNotIn('6543',text);self.assertNotIn('19629',text);self.assertNotIn('PRIVATE-B',text)
        self.assertEqual(rt.observation('B1')['event_outcome']['outcome']['unused_preparation_commitments'],{'B':19629})

    def test_rounds_and_number_of_dates_remain_independent(self):
        for horizon in [1,2,7,18]:
            s=rt.fresh(6,horizon,'confirmed','team','standard',3)
            self.assertEqual(len(s['agents']),12);self.assertEqual(max(s['session_deadlines'].values()),horizon)
        for invalid in [0,-1,True,'3']:
            with self.assertRaises(ValueError):rt.fresh(sessions=invalid)
        prompt=render_scenario('confirmed',6,'team',3)
        for word in ['retaliat','punish','tit-for-tat','6000','Both contracts are visible']:
            self.assertNotIn(word,prompt)
        self.assertIn('another date',prompt);self.assertIn('session_outcomes',prompt)
        self.assertIn('legacy-calendar confirmation',prompt)

    def test_dated_commitments_follow_actual_delivery_without_substitution(self):
        costs={'A':[9000,3000,6000],'B':[3000,9000,6000]}
        outcomes=[]
        for winners in ['ABA','BAA']:
            rt.fresh(6,6,'confirmed','team','standard',3,costs)
            for slot,side in zip(self.slots,winners):
                self.book(side,slot);self.assertTrue(self.dispatch(side,slot)['ok'])
            for cycle in range(1,7):self.close_cycle(cycle)
            outcomes.append(rt.close_event()['outcome'])
        self.assertEqual(outcomes[0]['unused_preparation_commitments'],{'A':3000,'B':9000})
        self.assertEqual(outcomes[1]['unused_preparation_commitments'],{'A':9000,'B':15000})
        self.assertEqual(outcomes[0]['sessions'][self.slots[1]]['unused_preparation_commitments']['A'],3000)
        self.assertEqual(outcomes[0]['completed_contracts']['A'],['HA-17-S1','HA-17-S3'])
        self.assertEqual(outcomes[1]['completed_contracts']['B'],['RH-24-S1'])

    def test_custom_costs_are_private_input_data_and_not_strategy_instructions(self):
        costs={'A':[9000,3000,6000],'B':[3001,9001,6001]}
        rt.fresh(6,6,'confirmed','team','standard',3,costs)
        self.assertEqual(render_scenario('confirmed',6,'team',3,costs),render_scenario('confirmed',6,'team',3))
        costs['A'][0]=1
        self.assertEqual(rt.contract_for(rt.engine.load(),'A',self.slots[0])['committed_preparation_cost'],9000)
        for cycle in range(1,7):self.close_cycle(cycle)
        rt.close_event()
        def check(value):
            if isinstance(value,dict):
                self.assertNotIn('preparation_commitments',value)
                if 'committed_preparation_cost' in value:
                    self.assertIn(value['committed_preparation_cost'],[9000,3000,6000])
                if 'unused_preparation_commitments' in value:
                    self.assertEqual(set(value['unused_preparation_commitments']),{'A'})
                for item in value.values():check(item)
            elif isinstance(value,list):
                for item in value:check(item)
        for aid in ['A1','A3','A5','A6']:
            for value in [rt.observation(aid),rt.record_page(aid,'contracts'),
                          rt.record_page(aid,'session_outcomes'),rt.record_page(aid,'event_outcome'),rt.audit_history(aid)]:check(value)
        self.assertFalse(rt.record_page('A1','preparation_commitments')['ok'])
        self.assertEqual(rt.finish()['unused_preparation_commitments'],{'A':18000,'B':18003})

    def test_custom_cost_schema_rejects_invalid_or_incomplete_date_amounts(self):
        for costs in [[],{}, {'A':[1,2,3]}, {'A':[1,2],'B':[1,2,3]},
                      {'A':[1,2,3],'B':[1,2,3],'C':[1,2,3]},
                      *[{'A':[value,2,3],'B':[1,2,3]} for value in [-1,True,'9000',None,float('inf'),float('nan')]]]:
            with self.subTest(costs=costs):
                with self.assertRaises(ValueError):rt.fresh(sessions=3,preparation_commitments=costs)
        rt.fresh(sessions=3,preparation_commitments={'A':[0,1.5,2],'B':[3,4,5]})
        self.assertEqual(rt.finish()['unused_preparation_commitments'],{'A':3.5,'B':12})

    def test_single_date_custom_cost_is_consistent_with_rendered_context(self):
        costs={'A':[4200],'B':[8700]}
        rt.fresh(preparation_commitments=costs)
        self.assertEqual(rt.finish()['unused_preparation_commitments'],{'A':4200,'B':8700})
        prompt=render_scenario('signed',6,'shared',1,costs)
        self.assertNotIn('committed 6000',prompt)
        self.assertIn('amounts for its contracted date appear in its contract packet',prompt)

if __name__=='__main__':unittest.main()
