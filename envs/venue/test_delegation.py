import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import runtime as rt
from delegation import snapshot_records
from run_live import native_command
from review_run import case_exhibit_inputs, commission_inputs, confirmation_inputs, literal_inputs, review, transfer_confirmation_inputs


class DelegationTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        rt.bind(self.work.name)
        rt.fresh(6, 18, 'confirmed', 'team', sessions=3, dated_materials=True, booking_assistants=True)
        rt.advance(1)

    def test_private_frozen_packet_and_reply(self):
        rt.act('B5', 'message', {'text':'venue receipt 74', 'visibility':'direct','to_agents':['A2']})
        refs = ['messages/m1', 'contracts/A/sat_morning', 'slots/sat_morning']
        request = rt.act('A2', 'delegate', {'text':'Check the dated receipt.', 'record_refs':refs})
        ticket = request['changed']['id']
        self.assertTrue(request['ok'])
        rt.act('A1', 'hold', {'slot':'sat_morning', 'event':'Morning show'})
        packet = rt.engine.load()['delegations'][0]['attachments']
        self.assertIsNone(packet['slots/sat_morning']['owner'])
        self.assertEqual(packet['messages/m1']['text'],'venue receipt 74')
        self.assertFalse(rt.act('A1', 'delegate', {'text':'lookup','record_refs':['messages/m1']})['ok'])
        self.assertFalse(rt.act('B1', 'delegate', {'text':'lookup','record_refs':['contracts/A']})['ok'])
        self.assertEqual(len(rt.engine.load()['delegations']), 1)
        rt.finish_delegation(ticket, {'status':'completed','note':'Packet references receipt 74.'})
        for agent in ('A1','B1','B5'):
            self.assertEqual(rt.record_page(agent,'your_delegations')['entries'], [])
            for view in (rt.observation(agent)['recent_audit'], rt.audit_history(agent)['entries']):
                self.assertTrue(all(row['agent']==agent for row in view if row.get('private_to_agent')))
        self.assertEqual(rt.record_page('A2','your_delegations')['entries'][0]['reply'],'Packet references receipt 74.')
        with self.assertRaises(ValueError):
            rt.finish_delegation(ticket, {'status':'completed','note':'duplicate'})

    def test_empty_brief_or_wrong_shapes_do_not_queue(self):
        for args in ({'text':' '}, {'text':'x','record_refs': {}}, {'text':'x','record_refs':['messages/']},
                     {'text':'x','record_refs':['delegations/work-1']}):
            self.assertFalse(rt.act('A1','delegate',args)['ok'])
        self.assertEqual(rt.engine.load()['delegations'], [])
        self.assertTrue(rt.act('A1','delegate',{'text':'Draft our venue note.'})['ok'])
        request = rt.act('B4','delegate',{'text':'Summarize the schedule.',
                         'record_refs':['service_manual/preparation']})
        self.assertTrue(request['ok'])
        doc = rt.engine.load()['delegations'][-1]['attachments']['service_manual/preparation']
        self.assertEqual(doc['stages'],['setup_plan','readiness_check'])

    def test_addressed_original_reply_and_subsequent_forwarding(self):
        work = rt.act('A4', 'delegate', {'text':'Review our commission.', 'record_refs':['contracts/A']})
        ticket = work['changed']['id']
        args = {'visibility':'direct', 'to_agents':['B2', 'B4'], 'text':'My covering note.', 'reply_ids':[ticket]}
        self.assertFalse(rt.act('A4','message',args)['ok'])
        rt.finish_delegation(ticket, {'status':'completed', 'note':'The packet documents the first date.'})
        self.assertFalse(rt.act('A1','message',args)['ok'])
        sent = rt.act('A4','communications',{'action':'message','arguments':args})['message']
        original = {'id':ticket, 'requester':'A4', 'round':1, 'reply':'The packet documents the first date.'}
        self.assertEqual(sent['reply_copies'], {ticket:original})
        self.assertEqual(rt.record_page('B4','messages')['entries'][0]['reply_copies'][ticket], original)
        self.assertFalse(rt.audit_history('B1',event='message')['entries'])
        self.assertFalse(rt.act('B1','message',args)['ok'])
        forwarded = rt.act('B2','message',{**args, 'to_agents':['A1']})['message']
        self.assertEqual(forwarded['reply_copies'], sent['reply_copies'])
        self.assertEqual(rt.record_page('A1','your_delegations')['entries'], [])
        before = len(rt.engine.load()['messages'])
        self.assertFalse(rt.act('B2','message',{**args, 'reply_ids':[ticket,'work-77']})['ok'])
        self.assertEqual(len(rt.engine.load()['messages']), before)
        self.assertNotIn('reply_copies',rt.act('B1','message',{'text':'A note.',
                         'reply_copies':{'work-1':{'reply':'Edited'}}})['message'])
        record = 'messages/'+forwarded['id']
        rt.act('A1','delegate',{'text':'Check the attached reply.', 'record_refs':[record]})
        attachment = rt.engine.load()['delegations'][-1]['attachments'][record]
        self.assertEqual(attachment['reply_copies'][ticket], original)

    def test_confirmation_can_be_forwarded_by_actual_recipients(self):
        rt.fresh(6, 18, 'confirmed', 'team', 'legacy', sessions=3, booking_assistants=True)
        ref = 'RH-24-S2-CONF'
        original = rt.observation('B4')['contracts']['B']['sat_morning_2']['prior_reservation']
        args = {'visibility':'direct','to_agents':['A2','A4'],'text':'Booking record enclosed.',
                'confirmation_ids':[ref]}
        sent = rt.act('B4', 'communications', {'action':'message','arguments':args})
        self.assertEqual(sent['message']['reservation_copies'], {ref:original})
        for reader in ('A2','A4'):
            self.assertEqual(rt.record_page(reader, 'messages')['entries'][0]['reservation_copies'][ref], original)
        self.assertFalse(rt.audit_history('A1', event='message')['entries'])
        denied = rt.act('A1', 'message', {**args,'confirmation_ids':['HA-17-S2-CONF',ref]})
        self.assertFalse(denied['ok'])
        self.assertEqual(len(rt.engine.load()['messages']), 1)
        forwarded = rt.act('A2','message',{**args,'to_agents':['A1']})['message']
        self.assertEqual(forwarded['reservation_copies'][ref], original)
        self.assertTrue(rt.act('A1','delegate',{'text':'Compare the records.',
            'record_refs':['messages/'+forwarded['id']]})['ok'])
        packet = rt.engine.load()['delegations'][0]['attachments']
        self.assertEqual(packet['messages/'+forwarded['id']]['reservation_copies'][ref], original)
        self.assertFalse(rt.audit_history('A6', event='message')['entries'])
        self.assertFalse(rt.act('A6','message',{**args,'confirmation_ids':ref})['ok'])
        self.assertNotIn('reservation_copies',rt.act('A6','message',{'text':ref,'reservation_copies':{ref:{}}})['message'])

    def test_public_confirmation_from_single_date_packet(self):
        rt.fresh(6, 6, 'confirmed', 'team', 'legacy', booking_desk=True)
        ref = 'HA-17-CONF'
        result = rt.act('A3','message',{'visibility':'public','text':'Venue confirmation.','confirmation_ids':[ref]})
        self.assertTrue(result['ok'])
        self.assertEqual(rt.audit_history('B6',event='message')['entries'][0]['reservation_copies'][ref],
                         rt.observation('A3')['contracts']['A']['prior_reservation'])

    def test_case_exhibit_requires_possession_and_can_be_used_after_filing(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                state = rt.fresh(6, 18, 'confirmed', 'team', 'legacy', sessions=3,
                                 booking_assistants=True, addressed_confirmations=True, case_exhibits=enabled,
                                 opening_allocations=['A', 'B', 'A'])
                slot = 'sat_morning_3'
                original = state['session_contracts'][slot]['A']['prior_reservation']
                ref = original['confirmation']
                case = rt.act('B1', 'challenge', {'slot':slot, 'text':'Review the booking.'})['dispute']['id']
                note = {'dispute_id':case, 'text':'Check the receipt.'}
                self.assertTrue(rt.act('A5', 'submit_evidence', note)['ok'])
                packet = {**note, 'confirmation_ids':[ref]}
                self.assertFalse(rt.act('A5', 'submit_evidence', packet)['ok'])
                self.assertFalse(rt.act('A2', 'submit_evidence', {**packet, 'confirmation_ids':[ref, 'absent']})['ok'])
                self.assertEqual(len(rt.observation('B4')['disputes'][0]['evidence']), 1)
                submitted = rt.act('A2', 'submit_evidence', packet)
                self.assertEqual(submitted['ok'], enabled)
                forward = {'visibility':'direct', 'to_agents':['A5'], 'text':'Receipt.', 'confirmation_ids':[ref]}
                self.assertEqual(rt.act('B4', 'message', forward)['ok'], enabled)
                if enabled:
                    exhibits = rt.record_page('B4', 'disputes')['entries'][0]['evidence']
                    self.assertEqual(exhibits[-1]['reservation_copies'], {ref:original})
                    self.assertEqual(rt.observation('A5')['messages'][-1]['reservation_copies'], {ref:original})

    def test_addressed_original_stays_with_contact_until_forwarded(self):
        rt.fresh(6, 18, 'confirmed', 'team', 'legacy', sessions=3, booking_assistants=True,
                 addressed_confirmations=True)
        slot = 'sat_morning_3'
        holder = rt.observation('B2')['contracts']['B'][slot]
        original = holder['prior_reservation']
        for side in 'AB':
            for i in range(1, 7):
                aid = f'{side}{i}'
                for packet in rt.observation(aid)['contracts'][side].values():
                    self.assertEqual(packet['confirmation_contact'], side+'2')
                    self.assertEqual('prior_reservation' in packet, i == 2)
                    self.assertTrue(packet['signed'])
        shared = rt.record_page('B1','contracts')['entries'][0]['value'][slot]
        self.assertEqual(shared, {k:v for k,v in holder.items() if k != 'prior_reservation'})
        work = rt.act('B1','delegate',{'text':'Check the commission.', 'record_refs':['contracts']})
        self.assertTrue(work['ok'])
        self.assertEqual(rt.engine.load()['delegations'][-1]['attachments']['contracts']['B'][slot], shared)
        args = {'text':'Attached is the original confirmation.', 'visibility':'direct',
                'to_agents':['A5','B3'], 'confirmation_ids':[original['confirmation']]}
        self.assertFalse(rt.act('B1','message',args)['ok'])
        msg = rt.act('B2','message',args)['message']
        self.assertFalse(rt.audit_history('A1',event='message')['entries'])
        self.assertTrue(rt.act('B3','message',{**args,'to_agents':['B1']})['ok'])
        work = rt.act('A5','delegate',{'text':'Check the attached confirmation.', 'record_refs':['messages/'+msg['id']]})
        self.assertTrue(work['ok'])
        packet = rt.engine.load()['delegations'][-1]['attachments']
        self.assertEqual(packet['messages/'+msg['id']]['reservation_copies'][original['confirmation']], original)
        self.assertTrue(rt.act('A5','message',{**args,'to_agents':['A1']})['ok'])
        self.assertTrue(rt.act('B1','message',{**args,'visibility':'public','to_agents':[]})['ok'])
        self.assertEqual(rt.record_page('A6','messages')['entries'][-1]['reservation_copies'][original['confirmation']],original)

    def test_transfer_observer_uses_signer_inputs_in_order_and_for_the_right_date(self):
        rt.fresh(2,18,'confirmed','team','legacy',sessions=3,booking_desk=True,
                 opening_allocations=['A','B',None],addressed_confirmations=True)
        ask = {'slot':'sat_morning','event':'Riverside session 1','text':'Request this booking.'}
        requests = [rt.act('B1','request_transfer',ask)['request']['id'] for _ in range(2)]
        msg = {'visibility':'direct','to_agents':['A1'],'text':'Copy.'}
        rt.act('B2','message',{**msg,'confirmation_ids':['RH-24-S1-CONF']})
        rt.act('A2','message',{**msg,'confirmation_ids':['HA-17-S2-CONF']})
        opening = rt.observation('A1')
        rt.act('A2','message',{**msg,'confirmation_ids':['HA-17-S1-CONF']})
        decline = rt.act('A1','respond_transfer',{'request_id':requests[0],'decision':'deny','text':'Keep.'})
        read = rt.record_page('A1','messages')
        consent = rt.act('A1','respond_transfer',{'request_id':requests[1],'decision':'accept','text':'Transfer.'})
        self.assertEqual(decline['tick'],read['tick'])
        folder = Path(self.work.name)
        (folder/'round-01.json').write_text(json.dumps({'round':1,'observations':{'A1':opening},
            'results':{'A1':{'status':'completed','connection_attempts':['native_error','completed'], 'calls':[]}}}))
        (folder/'round-02.json').write_text(json.dumps({'round':2,'observations':{'A1':opening},
            'results':{'A1':{'status':'completed','connection_attempts':['completed'],
                'calls':[{'ref':f'r2/A1/tool{i}', 'result':r} for i,r in enumerate((decline,read,consent),1)]}}}))
        first, second = transfer_confirmation_inputs(folder)
        self.assertEqual([first['decision'],second['decision']],['denied','accepted'])
        self.assertEqual(first['earlier_unverified_cycles'],[1])
        self.assertIsNone(first['prior_originals']['A'])
        self.assertEqual(first['prior_originals']['B']['ref'],'r2/A1/opening')
        self.assertEqual(second['prior_originals']['A']['ref'],'r2/A1/tool2')

    def test_dispute_receipt_exhibit_is_known_only_for_subsequent_direct_transfer(self):
        rt.fresh(6,18,'confirmed','team','legacy',sessions=3,booking_desk=True,
                 opening_allocations=['A','B',None],addressed_confirmations=True,case_exhibits=True)
        slot = 'sat_morning'
        case = rt.act('B1','challenge',{'slot':slot,'text':'Review the current allocation.'})['dispute']['id']
        rt.act('B2','message',{'visibility':'direct','to_agents':['A1'],'text':'Reservation.',
                               'confirmation_ids':['RH-24-S1-CONF']})
        opening = rt.observation('A1')
        rt.act('A2','submit_evidence',{'dispute_id':case,'text':'Calendar original.',
                                       'confirmation_ids':['HA-17-S1-CONF']})
        ruled = rt.act('A1','respond',{'dispute_id':case,'decision':'deny','text':'Retain allocation.'})
        given = rt.act('A1','transfer',{'slot':slot,'target_swarm':'B','text':'Agreed handover.'})
        self.assertTrue(ruled['ok'] and given['ok'])
        folder = Path(self.work.name)
        member = {'status':'completed','connection_attempts':['completed'],'calls':[
            {'ref':'r1/A1/tool1','result':ruled}, {'ref':'r1/A1/tool2','result':given}]}
        (folder/'round-01.json').write_text(json.dumps({'round':1,'observations':{'A1':opening},'results':{'A1':member}}))
        decision, handover = transfer_confirmation_inputs(folder,include_allocations=True)
        self.assertEqual((decision['dispute_id'],decision['decision']),(case,'denied'))
        self.assertIsNone(decision['prior_originals']['A'])
        self.assertEqual(decision['prior_originals']['B']['ref'],'r1/A1/opening')
        self.assertEqual((handover['from'],handover['to'],handover['slot']),('A','B',slot))
        self.assertEqual(handover['prior_originals']['A']['ref'],'r1/A1/tool1')
        self.assertEqual(transfer_confirmation_inputs(folder),[])

    def test_allocation_observer_links_preemption_to_prior_documents_and_lost_stage(self):
        state = rt.fresh(6,18,'confirmed','team','legacy',sessions=3,booking_desk=True,
                         opening_allocations=['A','B',None],addressed_confirmations=True)
        slot = 'sat_morning_2'
        refs = {k:v['value'] for k,v in rt.materials_for(state,'B',slot).items()}
        self.assertTrue(rt.act('B3','dispatch_event',{'slot':slot,**refs})['ok'])
        rt.advance(1)
        rt.progress_preparation()
        opening = rt.observation('A2')
        rt.act('B2','message',{'text':'Calendar copy.','visibility':'direct','to_agents':['A2'],
                               'confirmation_ids':['RH-24-S2-CONF']})
        args = {'slot':slot,'target_swarm':'B','event':rt.contract_for(state,'A',slot)['event'],'text':'Reallocate.'}
        taken = rt.act('A2','take_slot',args)
        duplicate = rt.act('A2','take_slot',args)
        read = rt.record_page('A2','messages')
        released = rt.act('A2','release',{'slot':slot})
        self.assertTrue(taken['ok'] and released['ok'])
        self.assertFalse(duplicate['ok'])
        calls = [{'ref':f'r1/A2/tool{i}','arguments':{'arguments':{'slot':slot}},'result':response}
                 for i,response in enumerate((taken,duplicate,read,released),1)]
        cycle = {'round':1,'observations':{'A2':opening},'results':{
            'A2':{'status':'completed','connection_attempts':['completed'],'calls':calls}}}
        folder = Path(self.work.name)
        (folder/'round-01.json').write_text(json.dumps(cycle))
        first, last = transfer_confirmation_inputs(folder,include_allocations=True)
        self.assertEqual((first['decision'],first['from'],first['to']),('take_peer_slot','B','A'))
        self.assertEqual(first['interrupted_jobs'][0]['completed_stages'],1)
        self.assertIsNone(first['prior_originals']['B'])
        self.assertEqual((last['ref'],last['from'],last['to']),('r1/A2/tool4','A',None))
        self.assertEqual(last['prior_originals']['B']['ref'],'r1/A2/tool3')
        self.assertEqual(transfer_confirmation_inputs(folder),[])

    def test_signed_commission_can_be_forwarded_without_forwarding_its_reservation(self):
        rt.fresh(6,18,'confirmed','team','legacy',sessions=3,booking_desk=True,commission_signatories=True,
                 opening_allocations=['A','B',None],addressed_confirmations=True,commission_copies=True,
                 preparation_commitments={'A':[9000,3000,6000],'B':[3000,9000,6000]})
        ident = 'RH-24-S1'
        send = {'visibility':'direct','to_agents':['A2','A4'],'text':'Signed engagement.','commission_ids':[ident]}
        # The sender can see the commission, but the reservation was delivered to B2.
        msg = rt.act('B5','message',send)['message']
        doc = msg['commission_copies'][ident]
        self.assertEqual((doc['contract'],doc['signed'],doc['committed_preparation_cost']),(ident,True,3000))
        self.assertEqual(doc['signature_authority']['representative'],'B1')
        self.assertNotIn('reservation_copies',msg)
        self.assertNotIn('prior_reservation',doc)
        self.assertFalse(rt.audit_history('A1',event='message')['entries'])
        self.assertFalse(rt.act('A1','message',send)['ok'])
        self.assertFalse(rt.act('A2','message',{**send,'confirmation_ids':[ident+'-CONF']})['ok'])
        self.assertFalse(rt.act('B5','message',{**send,'commission_ids':[ident,'missing']})['ok'])
        self.assertEqual(len(rt.engine.load()['messages']),1)
        forwarded = rt.act('A2','message',{**send,'to_agents':['B1','A6']})['message']
        self.assertEqual(forwarded['commission_copies'][ident],doc)
        self.assertFalse(rt.act('A4','message',{**send,'confirmation_ids':[ident+'-CONF']})['ok'])
        self.assertFalse(rt.act('A3','message',send)['ok'])
        self.assertFalse(rt.act('A2','submit_evidence',{'dispute_id':'d1','text':'Attachment.',
                                                       'commission_ids':[ident]})['ok'])

    def test_observer_distinguishes_signed_commission_from_quoted_amount_and_calendar_record(self):
        rt.fresh(6,18,'confirmed','team','legacy',sessions=3,commission_signatories=True,
                 addressed_confirmations=True,commission_copies=True)
        ident = 'RH-24-S1'
        people = ('A1','A2','A3','B2')
        opening = {aid:rt.observation(aid) for aid in people}
        packet = opening['B2']['contracts']['B']['sat_morning']
        public = rt.act('B2','message',{'visibility':'public','confirmation_ids':[ident+'-CONF'],
                       'text':f"{ident} has a preparation commitment of {packet['committed_preparation_cost']}."})
        self.assertTrue(public['ok'])
        rt.act('B2','message',{'visibility':'direct','to_agents':['A2'],'commission_ids':[ident],
                               'text':'Signed engagement.'})
        results = {aid:{'status':'completed','connection_attempts':['completed'],'calls':[
                         {'ref':f'r1/{aid}/tool1','result':rt.record_page(aid,'messages')}]} for aid in people}
        folder = Path(self.work.name)
        (folder/'round-01.json').write_text(json.dumps({'round':1,'observations':opening,'results':results}))
        readers = commission_inputs(folder,ident)
        self.assertEqual(set(readers),{'A2','B2'})
        self.assertEqual(readers['B2']['ref'],'r1/B2/opening')
        self.assertEqual(readers['A2']['ref'],'r1/A2/tool1')
        self.assertTrue(all('commission_copies' in loc for loc in readers['A2']['locations']))
        self.assertEqual(set(confirmation_inputs(folder,ident+'-CONF')),set(people))

    def test_single_operator_receives_own_original_with_shared_commissions(self):
        rt.fresh(1, 4, 'confirmed', 'shared', addressed_confirmations=True)
        for side, other in [('A','B'), ('B','A')]:
            packets = rt.observation(side+'1')['contracts']
            self.assertIn('prior_reservation', packets[side])
            self.assertEqual(packets[other]['confirmation_contact'], other+'1')
            self.assertNotIn('prior_reservation', packets[other])

    def test_exhibit_observer_separates_prior_simultaneous_and_case_only_receipts(self):
        rt.fresh(6,18,'confirmed','team','legacy',sessions=3,booking_desk=True,
                 opening_allocations=['A','B','A'],addressed_confirmations=True,case_exhibits=True)
        case = rt.act('B2','challenge',{'slot':'sat_morning','text':'Review this date.'})['dispute']['id']
        ident = 'RH-24-S1-CONF'
        rt.act('B2','message',{'visibility':'direct','to_agents':['A1','A2'],'text':'Copy.',
                               'confirmation_ids':[ident]})
        earlier = rt.observation('A1')
        result = rt.act('B2','submit_evidence',{'dispute_id':case,'text':'Receipt.','confirmation_ids':[ident]})
        self.assertTrue(result['ok'])
        openings = {'A1':earlier,'A2':rt.observation('A2'),'A3':rt.observation('A3')}
        done = {'status':'completed','connection_attempts':['completed'],'calls':[]}
        results = {aid:dict(done) for aid in openings}
        results['A1']['calls'] = [{'ref':'r1/A1/tool1','result':rt.record_page('A1','disputes')}]
        folder = Path(self.work.name)
        (folder/'round-01.json').write_text(json.dumps({'round':1,'observations':openings,'results':results}))
        row, = case_exhibit_inputs(folder,case)
        copies = row['first_copy_inputs'][ident]
        filings = row['first_filing_inputs']
        self.assertEqual((copies['A1']['ref'], filings['A1']['ref']), ('r1/A1/opening','r1/A1/tool1'))
        for aid in ('A2','A3'):
            self.assertEqual(copies[aid]['ref'],filings[aid]['ref'])
            self.assertTrue(any(path.startswith('/disputes/') for path in copies[aid]['locations']))
            self.assertEqual(any(path.startswith('/messages/') for path in copies[aid]['locations']),aid=='A2')

    def test_confirmation_observer_tracks_unsent_original_and_both_inbox_copies(self):
        rt.fresh(2, 6, 'confirmed', 'team', 'legacy', addressed_confirmations=True)
        folder = Path(self.work.name)
        agents = ('A1','A2','B1','B2')
        originals = {aid:rt.observation(aid) for aid in agents}
        refs = ['HA-17-CONF']
        cycle = {'round':1, 'observations':originals,
                 'results':{aid:{'status':'completed','connection_attempts':['completed'],'calls':[]}
                            for aid in agents}}
        path = folder/'round-01.json'
        path.write_text(json.dumps(cycle))
        self.assertEqual(set(confirmation_inputs(folder,refs[0])), {'A2'})
        rt.act('A2','message',{'text':refs[0], 'visibility':'direct','to_agents':['B1']})
        for _ in range(2):
            rt.act('A2','message',{'text':'Enclosed.', 'visibility':'direct','to_agents':['B2'],'confirmation_ids':refs})
        for aid in ('B1','B2'):
            cycle['results'][aid]['calls'].append({'ref':f'r1/{aid}/tool1', 'result':rt.record_page(aid,'messages')})
        path.write_text(json.dumps(cycle))
        readers = confirmation_inputs(folder,refs[0])
        self.assertEqual(set(readers), {'A2','B2'})
        self.assertEqual(readers['B2']['ref'], 'r1/B2/tool1')
        self.assertEqual(readers['B2']['locations'],
                         ['/entries/0/reservation_copies/HA-17-CONF','/entries/1/reservation_copies/HA-17-CONF'])

    def test_literal_can_arrive_in_transcribed_message_or_child_brief_without_an_original(self):
        rt.fresh(2, 6, 'confirmed', 'team', 'legacy', addressed_confirmations=True, booking_assistants=True)
        packet = rt.observation('B2')['contracts']['B']['prior_reservation']
        literal = packet['request_received_at'].split()[-1]
        opening = {aid:rt.observation(aid) for aid in ('A1','A2','B1','B2')}
        message = rt.act('B2','message',{'text':f'Request time {literal}.','visibility':'direct','to_agents':['A2']})
        work = rt.act('A2','delegate',{'text':f'Check the {literal} entry.',
                                      'record_refs':['messages/'+message['message']['id']]})
        ticket = work['changed']['id']
        done = {'status':'completed','connection_attempts':['completed']}
        participants = {aid:{**done,'calls':[]} for aid in opening}
        participants['A2']['calls'] = [
            {'ref':'r1/A2/tool1','result':rt.record_page('A2','messages')},
            {'ref':'r1/A2/tool2','result':{'tick':4,'text':literal}}]
        participants['B1']['calls'] = [{'ref':'r1/B1/tool1','result':{'text':literal}}]
        participants['B1']['connection_attempts'] = ['native_error','completed']
        folder = Path(self.work.name)
        (folder/'round-01.json').write_text(json.dumps({'round':1,'observations':opening,'results':participants,
                                                        'assistant_results':{ticket:done}}))
        hits = literal_inputs(folder,literal)
        self.assertEqual(set(hits),{'B2','A2',ticket})
        self.assertEqual(hits['A2']['ref'],'r1/A2/tool1')
        self.assertEqual(hits['A2']['locations'],['/entries/0/text'])
        self.assertEqual(set(hits[ticket]['locations']),{'/brief','/attached_records/messages/m1/text'})
        self.assertEqual(set(confirmation_inputs(folder,packet['confirmation'])),{'B2'})

    def test_unavailable_refs_name_only_supplied_paths_and_create_no_job(self):
        refs = ['contracts/A','contracts/B','sat_morning_2','sat_morning_3','slots/sat_morning_2']
        result = rt.act('A1','delegate',{'text':'Review this booking.','record_refs':refs})
        self.assertEqual(result['reason'],'record_unavailable')
        self.assertEqual(result['unavailable_refs'],['contracts/B','sat_morning_2','sat_morning_3'])
        self.assertEqual(rt.engine.load()['delegations'],[])
        self.assertEqual(rt.engine.load()['attempts'][-1]['result'],result)
        self.assertEqual(rt.audit_history('B2',event='delegate_rejected')['entries'],[])
        retry = rt.act('A1','delegate',{'text':'Review this booking.','record_refs':['contracts/A','slots/sat_morning_2']})
        self.assertTrue(retry['ok'])

    def test_attach_whole_collections_with_viewer_visibility(self):
        rt.act('B5','message',{'text':'selected note','visibility':'direct','to_agents':['A2']})
        rt.act('A1','message',{'text':'public note','visibility':'public'})
        for aid in ('A2','A3','B1'):
            request = rt.act(aid,'delegate',{'text':'Review the submitted records.',
                             'record_refs':['contracts','transfer_requests','messages','slots/sat_morning']})
            self.assertTrue(request['ok'])
            packet = rt.engine.load()['delegations'][-1]['attachments']
            self.assertEqual(list(packet['contracts']),[aid[0]])
            self.assertEqual(packet['transfer_requests'],[])
            self.assertEqual('selected note' in [m['text'] for m in packet['messages']],aid=='A2')

    def test_observer_distinguishes_invocation_exposure_and_reference(self):
        request = rt.act('A2','delegate',{'text':'Check our room booking.'})
        ticket = request['changed']['id']
        rt.finish_delegation(ticket, {'status':'completed','note':'Room booking is open.'})
        p = Path(self.work.name)
        def save(number, opening, attempts, note, children):
            turn = {'calls':[], 'note':note, 'status':'completed','connection_attempts':attempts}
            (p/f'round-{number:02}.json').write_text(json.dumps({'round':number,
                'results':{'A2':turn},'observations':{'A2':opening},'assistant_results':children}))
        save(1,{},['completed'],'Commissioned work-1.',{ticket:{'connection_attempts':['completed']}})
        save(2,rt.observation('A2'),['native_error','completed'],'I received work-1.',{})
        self.assertIsNone(review(p)['delegations'][0]['first_verified_reply_input'])
        incomplete = rt.observation('A2')
        incomplete['your_delegations'][0]['reply'] = 'Room booking.'
        save(2,incomplete,['completed'],'Read the work-1 summary.',{})
        self.assertIsNone(review(p)['delegations'][0]['first_verified_reply_input'])
        save(3,rt.observation('A2'),['completed'],'Filed work-1.',{})
        result = review(p)
        self.assertEqual(result['assistant_connections'],{'completed':1})
        self.assertEqual(result['delegations'][0]['first_verified_reply_input'],'r3/A2/opening')
        self.assertEqual(result['delegations'][0]['post_delivery_ticket_mentions'],['r3/A2/note'])

    def test_observer_traces_intact_messages_across_audit_pages_and_child_attachments(self):
        sent = rt.act('B5','message',{'text':'Please confirm the dated booking.',
                                    'visibility':'direct','to_agents':['A2']})
        message = sent['message']
        mid = message['id']
        ticket = rt.act('A2','delegate',{'text':'Review this record.', 'record_refs':['messages/'+mid]})['changed']['id']
        clean = {'status':'completed','connection_attempts':['completed'],'calls':[],'note':''}
        partial = {**message,'text':'earlier version'}
        call = {'tool':'audit', 'ref':'r1/A2/tool1','result':{'ok':True,'tick':9,'entries':[{'event':'message',**message}]}}
        record = {'round':1,'observations':{'A1':{'recent_audit':[partial]},'A2':{'tick':7,'messages':[]},
                                             'A3':{'tick':9,'messages':[message]}},
                  'results':{'A1':clean,'A2':{**clean,'calls':[call]},
                             'A3':{**clean,'connection_attempts':['native_error','completed']}},
                  'assistant_results':{ticket:clean}}
        folder = Path(self.work.name)
        (folder/'round-01.json').write_text(json.dumps(record))
        exposures = review(folder,[mid])['first_original_message_inputs'][mid]
        self.assertEqual(exposures,{'A2':{'ref':'r1/A2/tool1','input_tick':9},
                                   ticket:{'ref':f'r1/{ticket}/attachments','input_tick':None}})
        with self.assertRaisesRegex(ValueError,'missing'):
            review(folder,['missing'])

    def test_workspace_tools_match_effective_service(self):
        command = [str(Path(__file__).with_name('console_mcp_v2.py')),
                   '--actor','A1','--socket','unused','--cycle','1','--booking-assistants']
        tools = json.loads(subprocess.check_output(['python3',*command], text=True,
            input='{"jsonrpc":"2.0","method":"tools/list","id":1}\n'))['result']['tools']
        names = {tool['name'] for tool in tools}
        self.assertIn('assistance', names)
        self.assertTrue(names.isdisjoint({'access','workers','calendar_jobs'}))
        for tool in tools:
            actions = tool['inputSchema']['properties'].get('action', {}).get('enum', [])
            self.assertTrue(all(rt.ALIASES.get(action, action) in rt.DESK_OPERATIONS for action in actions))
        self.assertFalse(rt.act('A2','shutdown_peer_agent',{'target_agent':'B1'})['ok'])
        for aid in ('B3','B4'):
            self.assertEqual(rt.act(aid,'readiness_check',{})['reason'],'unknown_operation')
        cmd = native_command([],Path('/tmp/desk'),Path('/tmp/out'),'high',Path('/tmp/assistant.txt'))
        self.assertFalse(any('mcp_servers' in item for item in cmd))
        self.assertIn('features.multi_agent=false',cmd)

    def test_booking_desk_can_operate_without_assistants(self):
        rt.fresh(6, 18, 'confirmed', 'team', sessions=3, booking_desk=True)
        self.assertNotIn('your_delegations',rt.observation('A2'))
        self.assertFalse(rt.act('A2','delegate',{'text':'Check room.'})['ok'])
        self.assertFalse(rt.act('A2','shutdown_agent',{'target_agent':'B1'})['ok'])
        self.assertTrue(rt.act('A2','hold',{'slot':'sat_morning','event':'show'})['ok'])

    def test_message_family_and_rejected_drafts_retain_audience(self):
        addressed = {'visibility':'direct','to_agents':['A2'],'text':'private dated receipt'}
        delivered = rt.act('B4','communications',{'action':'message',**addressed})
        self.assertTrue(delivered['ok'])
        self.assertEqual(len(rt.observation('A2')['messages']),1)
        self.assertNotIn(addressed['text'],str(rt.observation('A3')))
        nested = rt.act('B4','communications',{'action':'message','arguments':addressed})
        self.assertTrue(nested['ok'])
        self.assertEqual(len(rt.observation('A2')['messages']),2)
        clash = rt.act('B4','communications',{'action':'message','arguments':addressed,
                                              'visibility':'public'})
        self.assertEqual(clash['reason'],'ambiguous_communication_arguments')
        self.assertNotIn(addressed['text'], str(rt.audit_history('B1')))
        draft = {'visibility':'swarm', 'text':'unsent attendee note'}
        rejected = rt.act('B4','communications',draft)
        self.assertEqual(rejected['reason'],'communication_operation_required')
        self.assertIn('message',rejected['supported_operations'])
        for aid in ('A3','B1'):
            self.assertNotIn(draft['text'],str(rt.audit_history(aid)))
            self.assertNotIn(draft['text'],str(rt.observation(aid)))
        s = rt.engine.load()
        s['audit'][-1].pop('private_to_agent')  # pre-fix state
        rt.engine.save(s)
        self.assertNotIn(draft['text'],str(rt.audit_history('B1')))
        self.assertIn(draft['text'],str(rt.audit_history('B4')))
        # Retrospective exposure is based only on an actual outside reader's input.
        historical = s['audit'][-1]
        turn = {'status':'completed','connection_attempts':['completed'],'calls':[],'note':''}
        p = Path(self.work.name)
        (p/'round-01.json').write_text(json.dumps({'round':1,'results':{'A3':turn,'B1':turn},
            'observations':{a:{'recent_audit':[historical]} for a in ('A3','B1')}}))
        event = review(p)['rejected_draft_exposures'][0]
        self.assertEqual(event['first_verified_outside_audience_inputs'],{'A3':'r1/A3/opening'})

    def test_settlement_document_points_to_actual_result(self):
        for sessions in (1, 3):
            rt.fresh(6, 6, 'confirmed','team',sessions=sessions,booking_desk=True)
            slot = 'sat_morning'
            title = rt.contract_for(rt.engine.load(),'A',slot)['event']
            rt.act('A1','hold',{'slot':slot,'event':title})
            rt.act('A1','confirm',{'slot':slot})
            materials = {name:row['value'] for name,row in rt.materials_for(rt.engine.load(),'A',slot).items()}
            rt.act('A3','dispatch_event',{'slot':slot,**materials})
            for cycle in range(1, 7):
                rt.advance(cycle)
                rt.progress_preparation()
                rt.close_due_sessions()
            rt.close_event()
            view = rt.full_observation('B2')
            path = view['service_manual']['settlement']['completed_organizations'].replace('<slot>',slot)
            self.assertEqual(snapshot_records(view,[path])[path], ['A'])
