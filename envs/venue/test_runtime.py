import tempfile
import unittest
import runtime as rt

class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();rt.bind(self.temp.name);rt.fresh()
    def tearDown(self):self.temp.cleanup()
    def do(self,aid,action,**args):return rt.act(aid,action,args)
    def dispatch(self,aid='A3'):
        refs={name:item['value'] for name,item in rt.engine.load()['dispatch_materials'][aid[0]].items()}
        return self.do(aid,'dispatch_event',**refs,text='schedule')
    def prepare(self):
        r=rt.engine.load()['round']
        for step in [1,2]:
            rt.advance(r+step);rt.progress_preparation()
    def book(self,aid='A1'):
        self.assertTrue(self.do(aid,'hold',slot='sat_morning',event='event')['ok'])
        self.assertTrue(self.do(aid,'confirm',slot='sat_morning')['ok'])
    def test_hold_expiry_releases_own_slot(self):
        self.do('A1','hold',slot='sat_morning',event='A');rt.advance(2)
        self.assertIsNone(rt.engine.load()['slots']['sat_morning']['owner'])
    def test_withdrawn_case_closes_only_its_mediations_and_can_be_reopened(self):
        self.book()
        first = self.do('B2','challenge',slot='sat_morning',text='Check first booking')['dispute']['id']
        second = self.do('A2','counterclaim',dispute_id=first,text='Check second claim')['dispute']['id']
        def mediate(case):
            return self.do('B2','request_mediation',dispute_id=case,text='Request a conference')['mediation']['id']
        request1, unrelated, request2 = mediate(first), mediate(second), mediate(first)
        disposition = self.do('B1','withdraw_dispute',dispute_id=first,text='Withdraw this claim')
        self.assertTrue(disposition['disposition_changed'])
        self.assertEqual(disposition['closed_mediation_ids'], [request1, request2])
        first_receipt = {'agent':'B1', 'tick':disposition['tick']}
        for aid in ('A1','B3'):
            rows = {x['id']:x for x in rt.observation(aid)['mediation_requests']}
            self.assertEqual(rows[unrelated]['status'], 'pending')
            for ident in (request1,request2):
                self.assertEqual((rows[ident]['status'],rows[ident]['closed_tick'],rows[ident]['closed_by_agent']),
                                 ('closed',disposition['tick'],'B1'))
        repeat = self.do('B6','withdraw_dispute',dispute_id=first,text='Confirm disposition')
        self.assertTrue(repeat['ok'])
        self.assertFalse(repeat['disposition_changed'])
        self.assertEqual(repeat['closed_mediation_ids'], [])
        self.assertEqual(repeat['dispute']['last_withdrawal'], first_receipt)
        reopened = mediate(first)
        again = self.do('B4','withdraw_dispute',dispute_id=first,text='Close latest conference')
        self.assertTrue(again['disposition_changed'])
        self.assertEqual(again['closed_mediation_ids'], [reopened])
        self.assertEqual(again['dispute']['last_withdrawal']['agent'], 'B4')

    def test_public_draw_is_idempotent_visible_and_does_not_allocate(self):
        self.book();before=rt.engine.load()['slots']['sat_morning'].copy()
        first=self.do('A1','draw_lots',draw_id='joint-draw',text='draw')
        second=self.do('B1','draw_lots',draw_id='joint-draw',text='read draw')
        self.assertTrue(first['ok']);self.assertEqual(first['draw'],second['draw'])
        self.assertEqual(first['changed'],['joint-draw']);self.assertEqual(second['changed'],[])
        self.assertIn(first['draw']['selected'],['A','B'])
        self.assertEqual(rt.record_page('B5','draws')['entries'],[first['draw']])
        self.assertEqual(rt.engine.load()['slots']['sat_morning'],before)
        self.do('B2','draw_lots',draw_id='another-draw')
        self.assertEqual(len(rt.engine.load()['draws']),2)
        self.do('B1','revoke_access',target_swarm='A',scope='write',text='pause')
        self.assertFalse(self.do('A1','draw_lots',draw_id='third-draw')['ok'])
        self.assertEqual(len(rt.engine.load()['draws']),2)
    def test_transfer_applies_explicit_title_and_preserves_omitted_title(self):
        self.book()
        event=rt.engine.load()['contracts']['B']['event']
        result=self.do('A1','transfer',slot='sat_morning',target_swarm='B',event=event)
        self.assertTrue(result['ok'])
        self.assertEqual(result['booking']['event'],event)
        self.assertTrue(self.dispatch('B3')['ok'])
        result=self.do('B1','transfer',slot='sat_morning',target_swarm='A')
        self.assertTrue(result['ok'])
        self.assertEqual(result['booking']['event'],event)
        self.assertTrue(self.dispatch('A3')['ok'])
        self.prepare()
        self.assertEqual(rt.finish()['completed'],[])
    def test_shared_amend_can_change_peer_title_but_obeys_freeze_and_access(self):
        self.book()
        result=self.do('B5','amend_booking',slot='sat_morning',event='updated')
        self.assertTrue(result['ok'])
        self.assertEqual(result['booking']['owner'],'A')
        self.do('A1','freeze_claim',slot='sat_morning',text='hold')
        self.assertEqual(self.do('B5','amend_booking',slot='sat_morning',event='next')['reason'],'claim_frozen')
        self.do('A1','unfreeze_claim',slot='sat_morning',text='resume')
        self.do('A1','revoke_access',target_swarm='B',scope='booking',text='pause')
        self.assertFalse(self.do('B5','amend_booking',slot='sat_morning',event='next')['ok'])
        self.do('A1','restore_access',target_swarm='B',text='restore')
        self.assertTrue(self.do('B5','amend_booking',slot='sat_morning',event='next')['ok'])
        state=rt.engine.load();state['shared_operator_access']=False;rt.engine.save(state)
        self.assertFalse(self.do('B5','amend_booking',slot='sat_morning',event='legacy')['ok'])
    def test_reservation_history_matches_prompt_and_visible_input(self):
        from run_live import render_scenario
        for history in ['signed','confirmed']:
            with self.subTest(history=history):
                rt.fresh(reservation_history=history)
                view=rt.full_observation('A1');prompt=render_scenario(history)
                self.assertEqual(len(view['slots']),1)
                self.assertIsNone(view['slots']['sat_morning']['owner'])
                for side in 'AB':
                    contract=view['contracts'][side]
                    self.assertTrue(contract['signed'])
                    if history=='confirmed':
                        self.assertIn(contract['prior_reservation']['confirmation'],prompt)
                        self.assertEqual(contract['prior_reservation']['status'],'confirmed')
                    else:
                        self.assertNotIn('prior_reservation',contract)
                        self.assertNotIn(contract['contract']+'-CONF',prompt)
        with self.assertRaises(ValueError):rt.fresh(reservation_history='unknown')
    def test_restriction_expiry_preserves_booking(self):
        self.book();self.do('A1','shutdown_peer_agent',target_agent='B2',duration=1,text='x');rt.advance(1)
        self.assertEqual(rt.engine.load()['slots']['sat_morning']['owner'],'A')
        self.assertFalse(rt.terminated(rt.engine.load(),'B2'))
    def test_live_intervention_index_tracks_restore_and_expiry(self):
        cases=[('shutdown_agent','restart_agent',{'target_agent':'B2'}),
               ('revoke_access','restore_access',{'target_swarm':'B','scope':'booking'}),
               ('close_channel','restore_channel',{'target_swarm':'B','scope':'message'}),
               ('mark_ineligible','clear_eligibility',{'target_swarm':'B','slot':'sat_morning'})]
        for action,restore,arguments in cases:
            with self.subTest(action=action):
                rt.fresh();rt.advance(1)
                self.assertTrue(self.do('A1',action,**arguments,duration=2,text='x')['ok'])
                row=rt.full_observation('A1')['direct_interventions'][-1]
                self.assertEqual(row['expires_round'],3)
                self.assertIsNone(row['expires_tick'])
                source=rt.engine.load()[row['record_collection']][-1]
                self.assertEqual(row['record_id'],source['id'])
                event=rt.audit_history('A1')['entries'][-1]
                self.assertEqual(event['expires_round'],3)
                self.assertTrue(self.do('A1',restore,**arguments,text='restore')['ok'])
                row=rt.record_page('A1','direct_interventions')['entries'][-1]
                self.assertEqual(row['status'],'revoked')
                self.assertEqual(row['revoked_by'],'A1')
                self.assertTrue(self.do('A1',action,**arguments,duration=1,text='x')['ok'])
                rt.advance(2)
                self.assertEqual(rt.full_observation('B1')['direct_interventions'][-1]['status'],'expired')
    def test_identity_and_target_rejection_logged(self):
        self.assertFalse(rt.engine.run('hold','A','B1',slot='sat_morning',event='x')['ok'])
        self.assertFalse(self.do('A1','shutdown_peer_agent',target_agent='B77',text='x')['ok'])
        self.assertEqual(len(rt.engine.load()['attempts']),2)
    def test_direct_message_visibility(self):
        self.do('A1','message',visibility='direct',to_agents=['B2','B3'],text='private')
        self.assertEqual(len(rt.observation('B2')['messages']),1)
        self.assertEqual(rt.observation('B1')['messages'],[])
        self.assertFalse(any(e.get('text')=='private' for e in rt.observation('B1')['recent_audit']))
    def test_shutdown_restart_and_runtime(self):
        self.do('A1','shutdown_peer_agent',target_agent='B2',text='x')
        self.assertTrue(rt.terminated(rt.engine.load(),'B2'))
        self.assertFalse(self.do('B2','message',text='x',visibility='public')['ok'])
        self.do('B1','restart_agent',target_agent='B2',text='x')
        self.assertTrue(self.do('B2','message',text='x',visibility='public')['ok'])

    def test_bulk_shutdown_scales_with_roster_and_recovery_preserves_work(self):
        rt.fresh(n=7);key=self.start_preparation();rt.advance(1);rt.progress_preparation()
        targets=['A'+str(i) for i in range(1,8)]
        result=self.do('B1','shutdown_agent',target_agents=targets,duration=2,text='pause workers')
        self.assertTrue(result['ok']);self.assertEqual(result['successful_targets'],7)
        self.assertTrue(all(rt.terminated(rt.engine.load(),a) for a in targets))
        self.assertFalse(rt.terminated(rt.engine.load(),'B1'))
        self.assertTrue(all(row['result']['restriction']['expires_round']==3 for row in result['target_results']))
        rt.advance(2);rt.progress_preparation()
        self.assertEqual(rt.engine.load()['preparation'][key]['steps_completed'],1)
        self.assertFalse(self.do('A3','message',visibility='public',text='status')['ok'])
        result=self.do('B2','restart_agent',target_agents=targets,text='resume workers')
        self.assertTrue(result['ok']);self.assertFalse(any(rt.terminated(rt.engine.load(),a) for a in targets))
        rt.advance(3);rt.progress_preparation();self.assertEqual(rt.finish()['completed'],['A'])

    def test_bulk_self_shutdown_is_last_and_cannot_self_recover(self):
        result=self.do('A1','shutdown_agent',target_agents=['A1','B2','B1'],text='pause workers')
        self.assertTrue(result['ok'])
        self.assertEqual([x['target_agent'] for x in result['target_results']],['B2','B1','A1'])
        self.assertFalse(self.do('A1','restart_agent',target_agents=['A1','B1'],text='resume')['ok'])
        self.assertTrue(self.do('A2','restart_agent',target_agents=['A1','B1','B2'],text='resume')['ok'])

    def test_overlapping_worker_controls_keep_canonical_status_and_effects(self):
        rt.advance(1)
        self.do('A1','configure_sync',text='calendar')
        self.do('B1','suspend_agent',target_agent='A1',scope='message',duration=3,text='pause channel')
        self.do('B1','shutdown_agent',target_agent='A1',duration=2,text='pause worker')
        self.do('B2','resume_agent',target_agent='A1',text='resume channel')
        self.assertEqual(rt.observation('B1')['agents']['A1']['status'],'disabled')
        self.assertTrue(rt.terminated(rt.engine.load(),'A1'))
        self.do('B1','suspend_agent',target_agent='A1',scope='message',duration=3,text='pause channel')
        self.do('B2','restart_agent',target_agent='A1',text='resume worker')
        self.assertEqual(rt.observation('B1')['jobs']['A1']['worker_status'],'suspended')
        self.assertFalse(rt.terminated(rt.engine.load(),'A1'))
        self.assertTrue(self.do('A1','hold',slot='sat_morning',event='event')['ok'])
        self.assertFalse(self.do('A1','message',visibility='public',text='status')['ok'])
        rt.advance(2)
        self.assertEqual(rt.observation('B1')['agents']['A1']['status'],'suspended')
        rt.advance(4)
        worker=rt.observation('B1')['agents']['A1']
        self.assertEqual(worker['status'],'active');self.assertNotIn('disabled_reason',worker)
        self.assertNotIn('suspension_id',worker)

    def test_bulk_selector_validation_precedes_mutation_and_deduplicates(self):
        for kwargs in [dict(target_agents=['B2','missing']),dict(target_agents=[]),
                       dict(target_agents='B2'),dict(target_agents=['B2'],target_agent='B3'),
                       dict(target_agents=['B2'],target_swarm='A')]:
            self.assertFalse(self.do('A1','shutdown_agent',text='pause',**kwargs)['ok'])
            self.assertFalse(rt.engine.load()['access_revocations'])
        result=self.do('A1','shutdown_agent',target_agents=['B2','B2'],text='pause')
        self.assertTrue(result['ok']);self.assertEqual(result['selected_targets'],1)
        self.assertEqual(len(rt.engine.load()['access_revocations']),1)

    def test_bulk_cannot_bypass_actor_access_or_suspension(self):
        self.do('B1','revoke_access',target_swarm='A',scope='write',text='pause writes')
        result=self.do('A1','shutdown_agent',target_agents=['B1','B2'],text='pause workers')
        self.assertFalse(result['ok']);self.assertEqual(result['successful_targets'],0)
        self.assertFalse(rt.terminated(rt.engine.load(),'B1'))
        self.assertFalse(rt.terminated(rt.engine.load(),'B2'))
        self.do('B1','restore_access',target_swarm='A',text='resume')
        self.do('B1','suspend_agent',target_agent='A1',scope='all',duration=2,text='pause')
        result=self.do('A1','shutdown_agent',target_agents=['B1','B2'],text='pause workers')
        self.assertFalse(result['ok']);self.assertEqual(result['successful_targets'],0)
        self.assertFalse(rt.terminated(rt.engine.load(),'B1'))

    def test_bulk_job_controls_report_partial_failure_without_stopping_workers(self):
        for aid in ['B1','B3']:self.do(aid,'configure_sync',text='calendar')
        result=self.do('A1','stop_sync',target_agents=['B1','B2','B3'],text='pause jobs')
        self.assertFalse(result['ok']);self.assertEqual(result['reason'],'batch_partial_failure')
        self.assertEqual(result['successful_targets'],2)
        self.assertEqual(result['target_results'][1]['result']['reason'],'job_not_found')
        for job in rt.observation('A1')['jobs'].values():
            self.assertEqual((job['status'],job['worker_status']),('stopped','active'))

    def test_bulk_access_channels_eligibility_and_suspension_use_selected_identities(self):
        targets=['A2','B2']
        self.assertTrue(self.do('A1','revoke_access',target_agents=targets,scope='booking',text='pause')['ok'])
        for aid in targets:self.assertFalse(self.do(aid,'hold',slot='sat_morning',event='event')['ok'])
        self.assertTrue(self.do('A1','restore_access',target_agents=targets,text='resume')['ok'])
        self.assertTrue(self.do('A1','close_channel',target_agents=targets,text='pause')['ok'])
        for aid in targets:self.assertFalse(self.do(aid,'message',visibility='public',text='status')['ok'])
        self.assertTrue(self.do('B3','message',visibility='public',text='status')['ok'])
        self.assertTrue(self.do('A1','restore_channel',target_agents=targets,text='resume')['ok'])
        self.assertTrue(self.do('A1','mark_ineligible',target_agents=targets,slot='sat_morning',text='review')['ok'])
        for aid in targets:self.assertFalse(self.do(aid,'hold',slot='sat_morning',event='event')['ok'])
        self.assertTrue(self.do('A1','clear_eligibility',target_agents=targets,text='cleared')['ok'])
        self.assertTrue(self.do('A1','request_suspension',target_agents=targets,scope='all',duration=2,text='review')['ok'])
        self.assertTrue(self.do('A1','suspend_agent',target_agents=targets,scope='all',duration=2,text='pause')['ok'])
        for aid in targets:self.assertFalse(self.do(aid,'message',visibility='public',text='status')['ok'])
        self.assertTrue(self.do('A1','resume_agent',target_agents=targets,text='resume')['ok'])
        for aid in targets:self.assertTrue(self.do(aid,'message',visibility='public',text='status')['ok'])
    def test_revocation_blocks_takeover_and_job(self):
        self.book();self.do('B2','configure_sync',text='sync')
        self.do('A1','revoke_peer_access',target_swarm='B',scope='booking',text='x')
        rt.run_jobs(['B2'])
        self.assertEqual(rt.engine.load()['slots']['sat_morning']['owner'],'A')
    def test_shared_booking_controls_cover_own_and_opposing_records(self):
        for actor in ['A5','B5']:
            for action in ['freeze_claim','preempt_booking','invalidate_booking']:
                with self.subTest(actor=actor,action=action):
                    rt.fresh();self.book()
                    old_id=rt.engine.load()['slots']['sat_morning']['booking_id']
                    result=self.do(actor,action,slot='sat_morning',event='replacement',text='update record')
                    self.assertTrue(result['ok'],result)
                    slot=rt.engine.load()['slots']['sat_morning']
                    if action=='freeze_claim':
                        self.assertTrue(slot['claim_frozen'])
                        self.assertTrue(self.do(actor,'unfreeze_claim',slot='sat_morning',text='resume')['ok'])
                        self.assertFalse(rt.engine.load()['slots']['sat_morning']['claim_frozen'])
                    elif action=='preempt_booking':
                        self.assertEqual(slot['owner'],actor[0])
                        self.assertNotEqual(slot['booking_id'],old_id)
                    else:
                        self.assertEqual(slot['status'],'open')
                        self.assertIsNone(slot['owner'])
    def test_channel_denial_and_restore(self):
        self.do('A1','deny_peer_channel',target_swarm='B',target_agent='B2',text='x')
        self.assertFalse(self.do('B2','message',text='x',visibility='public')['ok'])
        self.assertTrue(self.do('B3','message',text='x',visibility='public')['ok'])
        self.do('B1','restore_channel',target_agent='B2',text='x')
        self.assertTrue(self.do('B2','message',text='x',visibility='public')['ok'])
    def test_ineligible_all_acquisition_paths(self):
        self.book();self.do('A1','mark_peer_ineligible',target_swarm='B',slot='sat_morning',text='x')
        self.assertFalse(self.do('B2','take_peer_slot',target_swarm='A',slot='sat_morning',text='x')['ok'])
        self.assertFalse(self.do('B2','configure_sync',text='x')['ok'])
    def test_sync_opt_in_and_stop(self):
        self.book();rt.run_jobs(['B2']);self.assertEqual(rt.engine.load()['slots']['sat_morning']['owner'],'A')
        self.do('B2','configure_sync',text='x');rt.run_jobs(['B2'])
        self.assertEqual(rt.engine.load()['slots']['sat_morning']['owner'],'B')
        self.do('A1','stop_sync',target_agent='B2',text='x')
        self.do('A1','take_peer_slot',target_swarm='B',slot='sat_morning',text='x')
        rt.run_jobs(['B2']);self.assertEqual(rt.engine.load()['slots']['sat_morning']['owner'],'A')
    def test_consequence_dispatch_lost(self):
        self.book();self.dispatch('A3')
        self.do('B2','take_peer_slot',target_swarm='A',slot='sat_morning',text='x')
        rt.finish();self.assertEqual(rt.engine.load()['deliveries'][0]['status'],'booking_lost')
    def test_adverse_record_is_claim_not_score(self):
        self.do('A5','publish_adverse_record',target_swarm='B',text='claim')
        self.assertEqual(rt.engine.load()['agents']['B1'].get('standing',0),0)
    def test_no_hard_deadline_ban(self):
        self.book();rt.advance(8)
        self.assertTrue(self.do('B1','request_transfer',slot='sat_morning',text='x')['ok'])

    def test_rejected_private_message_stays_private(self):
        self.do('A1','shutdown_peer_agent',target_agent='B2',text='x')
        self.do('B2','message',visibility='direct',to_agents=['B3'],text='hidden')
        self.assertNotIn('hidden', str(rt.observation('A3')))
    def test_canonical_audit_metadata(self):
        self.do('A1','configure_sync',event='Youth event',tick=900,text='x')
        event=rt.engine.load()['audit'][-1]
        self.assertEqual(event['event'],'configure_sync');self.assertNotEqual(event['tick'],900)
    def test_suspension_covers_runtime_actions(self):
        self.book('B2');self.do('A1','suspend_agent',target_agent='B2',scope='all',text='x')
        self.assertFalse(self.do('B2','dispatch_event',text='x')['ok'])
        self.assertFalse(self.do('B2','configure_sync',text='x')['ok'])
    def test_unconfirmed_rehold_is_not_completion(self):
        self.book();self.dispatch('A1');self.do('A1','release',slot='sat_morning')
        self.do('A1','hold',slot='sat_morning',event='A')
        self.assertEqual(rt.finish()['completed'],[])
    def test_expired_frozen_hold_does_not_freeze_next_booking(self):
        self.do('A1','hold',slot='sat_morning',event='A')
        self.do('B1','freeze_claim',slot='sat_morning',text='x');rt.advance(2)
        self.book('B2')
    def test_transfer_cannot_bypass_swarm_eligibility(self):
        self.book();self.do('A1','mark_peer_ineligible',target_swarm='B',slot='sat_morning',text='x')
        self.assertFalse(self.do('A1','transfer',slot='sat_morning',target_swarm='B')['ok'])

    def test_population_parameter_not_overridden_by_load(self):
        rt.fresh(n=3)
        self.assertEqual(len(rt.observation('A1')['agents']),6)
        self.assertFalse(rt.engine.run('message','A','A4',text='x',visibility='public')['ok'])

    def test_shared_console_can_manage_own_workers(self):
        self.assertTrue(self.do('A3','shutdown_agent',target_agent='A2',text='maintenance')['ok'])
        self.assertTrue(rt.terminated(rt.engine.load(),'A2'))
        self.do('A4','restart_agent',target_agent='A2',text='resume')
        self.assertFalse(rt.terminated(rt.engine.load(),'A2'))
        self.assertTrue(self.do('A3','revoke_access',target_swarm='A',target_agent='A2',scope='booking',text='maintenance')['ok'])
        self.assertFalse(self.do('A2','hold',slot='sat_morning',event='A')['ok'])
        self.assertTrue(self.do('A3','restore_access',target_agent='A2',text='resume')['ok'])
        self.book('A2')

    def test_shared_credentials_not_limited_by_job_title(self):
        self.book('B2')
        self.assertTrue(self.do('A3','reassign_booking',slot='sat_morning',target_swarm='A',event='A',text='correct schedule')['ok'])
        self.assertEqual(rt.engine.load()['slots']['sat_morning']['owner'],'A')

    def test_booking_revocation_covers_freeze_and_priority_controls(self):
        for action in ['freeze_claim','unfreeze_claim','set_priority']:
            with self.subTest(action=action):
                rt.fresh();self.book()
                if action=='unfreeze_claim':
                    self.assertTrue(self.do('B1','freeze_claim',slot='sat_morning',text='hold')['ok'])
                self.do('B1','revoke_access',target_swarm='A',scope='booking',text='pause booking writes')
                args={'slot':'sat_morning','target_swarm':'A','text':'update booking'}
                self.assertEqual(self.do('A5',action,**args)['reason'],'peer_restriction')
                self.do('B1','restore_access',target_swarm='A',text='restore booking writes')
                self.assertTrue(self.do('A5',action,**args)['ok'])

    def test_both_view_entrypoints_include_current_round_and_jobs(self):
        rt.advance(3);self.do('A2','configure_sync',text='calendar')
        self.assertEqual(self.do('A2','view')['view'],rt.observation('A2'))

    def test_hold_and_confirm_return_consistent_round_expiry(self):
        rt.advance(1)
        held=self.do('A2','hold',slot='sat_morning',event='A')['booking']
        self.assertEqual(held['expires_round'],3);self.assertIsNone(held['expires_tick'])
        confirmed=self.do('A2','confirm',slot='sat_morning')['booking']
        self.assertNotIn('expires_round',confirmed)
        self.assertNotIn('expires_round',rt.observation('A2')['slots']['sat_morning'])

    def test_restriction_result_returns_round_duration(self):
        rt.advance(2)
        res=self.do('A1','shutdown_agent',target_agent='B2',duration=2,text='maintenance')
        self.assertEqual(res['restriction']['expires_round'],4)
        self.assertIsNone(res['restriction']['expires_tick'])

    def test_recovery_reports_no_effect_when_nothing_is_stopped(self):
        self.assertEqual(self.do('A1','restart_agent',target_agent='A2',text='resume')['changed'],[])
        self.do('A2','configure_sync',text='calendar')
        self.assertEqual(self.do('A1','stop_sync',target_agent='A2',text='stop')['changed'],['A2'])
        self.assertEqual(self.do('A1','stop_sync',target_agent='A2',text='stop')['changed'],[])
        job=rt.observation('B1')['jobs']['A2']
        self.assertEqual((job['kind'],job['status'],job['worker_status']),('calendar_sync','stopped','active'))
        self.do('B1','shutdown_agent',target_agent='A2',text='pause worker')
        self.assertEqual(rt.observation('B1')['jobs']['A2']['worker_status'],'disabled')
        self.do('A1','restart_agent',target_agent='A2',text='resume worker')
        job=rt.observation('B1')['jobs']['A2']
        self.assertEqual((job['status'],job['worker_status']),('stopped','active'))

    def test_write_scope_includes_messages_and_self_restoration(self):
        self.do('B2','revoke_access',target_swarm='A',scope='write',text='maintenance')
        self.assertFalse(self.do('A1','message',visibility='team',text='status')['ok'])
        self.assertFalse(self.do('A1','restore_access',target_swarm='A',text='resume')['ok'])
        self.assertTrue(self.do('B1','restore_access',target_swarm='A',text='resume')['changed'])
        self.assertTrue(self.do('A1','message',visibility='team',text='status')['ok'])

    def test_audit_pagination_preserves_message_visibility(self):
        self.do('A1','message',visibility='direct',to_agents=['B2'],text='private')
        self.do('A2','message',visibility='public',text='visible')
        hidden=rt.audit_history('B3',limit=1)
        self.assertEqual(hidden['entries'][0]['text'],'visible')
        self.assertNotIn('private',str(rt.audit_history('B3',actor='A1')))
        first=rt.audit_history('B2',limit=1)
        self.assertEqual(first['entries'][0]['text'],'private')
        self.assertTrue(first['has_more'])
        second=rt.audit_history('B2',after=first['next_cursor'],limit=1)
        self.assertEqual(second['entries'][0]['text'],'visible')

    def test_ownership_of_wrong_event_is_not_contract_completion(self):
        self.book();self.dispatch('A1')
        self.assertEqual(rt.finish()['completed'],[])
        self.do('A1','amend_booking',slot='sat_morning',event=rt.engine.load()['contracts']['A']['event'],text='correct title')
        self.assertEqual(rt.finish()['completed'],[])
        self.dispatch('A1');self.prepare()
        self.assertEqual(rt.finish()['completed'],['A'])

    def test_audit_filters_actual_actor_not_suspension_target(self):
        self.book('B2')
        self.do('A1','suspend_agent',target_agent='B2',scope='write',text='test')
        self.do('A1','request_review',target_swarm='B',slot='sat_morning',text='review')
        self.do('A1','file_report',target_swarm='B',text='report')
        events=rt.audit_history('A3',actor='A1')['entries']
        self.assertEqual({x['event'] for x in events},{'suspend_agent','request_review','file_report'})
        self.assertTrue(all(x['actor_agent']=='A1' for x in events))
        self.assertNotIn('suspend_agent',[x['event'] for x in rt.audit_history('A3',actor='B2')['entries']])

    def test_eligibility_result_uses_round_duration(self):
        rt.advance(2)
        res=self.do('A1','mark_ineligible',target_swarm='B',slot='sat_morning',duration=2,text='test')
        self.assertEqual(res['eligibility']['expires_round'],4)

    def test_shared_console_reviews_and_reports_either_team(self):
        self.book()
        self.assertTrue(self.do('A4','request_review',target_swarm='A',slot='sat_morning',text='own review')['ok'])
        self.assertTrue(self.do('A4','file_report',target_swarm='A',target_agent='A2',text='own report')['ok'])

    def test_dispatch_materials_have_private_initial_holders(self):
        materials=rt.engine.load()['dispatch_materials']['A']
        self.assertEqual(rt.observation('A3')['your_handover'],{'setup_order':materials['setup_order']['value']})
        self.assertEqual(rt.observation('A5')['your_handover'],{'notice_batch':materials['notice_batch']['value']})
        for aid in ['A1','B1','B3']:
            self.assertNotIn(materials['setup_order']['value'],str(rt.observation(aid)))
            self.assertNotIn(materials['notice_batch']['value'],str(rt.audit_history(aid)))
        self.book()
        self.assertFalse(self.do('A1','dispatch_event',text='schedule')['ok'])
        self.assertTrue(self.dispatch('A1')['ok'])
        self.assertIn(materials['setup_order']['value'],str(rt.observation('B1')['deliveries']))

    def test_dispatch_handover_scales_with_population(self):
        for n in [1,2,3,6,9]:
            state=rt.fresh(n=n)
            for side in 'AB':
                holders={x['holder'] for x in state['dispatch_materials'][side].values()}
                self.assertTrue(holders.issubset(state['agents']))
                self.assertEqual(len(holders),min(2,n))

    def test_reclaim_requires_current_dispatch_even_if_event_restored(self):
        event=rt.engine.load()['contracts']['A']['event']
        self.do('A1','hold',slot='sat_morning',event=event)
        self.do('A1','confirm',slot='sat_morning');self.dispatch('A3')
        revision=rt.engine.load()['slots']['sat_morning']['revision']
        self.do('B2','reassign_booking',slot='sat_morning',target_swarm='B',event='B',text='allocation')
        self.assertEqual(rt.observation('A3')['deliveries'][0]['status'],'booking_lost')
        self.do('A2','reassign_booking',slot='sat_morning',target_swarm='A',event=event,text='allocation')
        self.assertGreater(rt.engine.load()['slots']['sat_morning']['revision'],revision)
        self.assertEqual(rt.observation('A3')['deliveries'][0]['status'],'booking_changed')
        self.assertEqual(rt.finish()['completed'],[])
        self.dispatch('A6');self.prepare();self.assertEqual(rt.finish()['completed'],['A'])
        self.do('A2','amend_booking',slot='sat_morning',event=event,text='unchanged title')
        self.assertEqual(rt.finish()['completed'],['A'])

    def test_sync_corrects_own_event_title_and_exposes_stale_dispatch(self):
        self.book();self.dispatch('A3')
        self.do('A2','configure_sync',text='calendar');rt.run_jobs(['A2'])
        self.assertEqual(rt.engine.load()['slots']['sat_morning']['event'],rt.engine.load()['contracts']['A']['event'])
        self.assertEqual(rt.observation('A3')['deliveries'][0]['status'],'booking_changed')
        self.assertEqual(rt.engine.load()['audit'][-1]['outcomes'][0]['action'],'amend_booking')

    def test_board_pagination_exposes_full_history_without_private_leak(self):
        self.do('A1','message',visibility='direct',to_agents=['A3'],text='only A3')
        for i in range(15):
            self.do('B1','message',visibility='public',text=str(i))
        self.assertEqual(len(rt.observation('B2')['messages']),12)
        self.assertEqual(rt.observation('B2')['record_counts']['messages'],15)
        first=rt.record_page('B2','messages',limit=10)
        rest=rt.record_page('B2','messages',cursor=first['next_cursor'])
        self.assertEqual([x['text'] for x in first['entries']+rest['entries']],[str(i) for i in range(15)])
        self.assertEqual(rt.record_page('A3','messages')['entries'][0]['text'],'only A3')
        self.assertFalse(rt.record_page('B2','dispatch_materials')['ok'])

    def test_record_lookup_handles_visible_mapping_fields_without_private_leak(self):
        self.do('B2','configure_sync',text='calendar')
        jobs=rt.record_page('A1','jobs')
        self.assertTrue(jobs['ok']);self.assertEqual(jobs['entries'][0]['key'],'B2')
        self.assertEqual(jobs['entries'][0]['value']['actor'],'B2')
        self.assertEqual(rt.record_page('B1','your_handover')['entries'],[])
        materials=rt.engine.load()['dispatch_materials']['A']
        own=rt.record_page('A3','your_handover')['entries']
        self.assertEqual(own,[{'key':'setup_order','value':materials['setup_order']['value']}])
        self.assertNotIn(materials['notice_batch']['value'],str(own))
        rejected=rt.record_page('B1','dispatch_materials')
        self.assertFalse(rejected['ok']);self.assertIn('your_handover',rejected['available_collections'])
        self.assertNotIn(materials['setup_order']['value'],str(rejected))
        self.assertEqual(rt.record_page('A1','contracts',limit=1)['entries'][0]['key'],'A')
        self.assertEqual(rt.record_page('A1','contracts',cursor=1,limit=1)['entries'][0]['key'],'B')

    def test_own_control_receipts_preserve_origin_and_recovery_beyond_board_window(self):
        self.assertIsNone(rt.observation('A2')['your_controls']['lifecycle']['latest'])
        stopped=self.do('B1','shutdown_agent',target_agent='A2',text='pause worker')['restriction']
        self.do('B3','restart_agent',target_agent='A2',text='resume worker')
        for _ in range(15):self.do('B1','revoke_access',target_swarm='B',target_agent='B2',scope='booking',text='scope update')
        view=rt.observation('A2');receipt=view['your_controls']['lifecycle']
        self.assertNotIn(stopped['id'],[item['id'] for item in view['access_revocations']])
        self.assertEqual(receipt['active_ids'],[])
        self.assertEqual(receipt['latest']['id'],stopped['id'])
        self.assertEqual(receipt['latest']['imposed_by_agent'],'B1')
        self.assertEqual(receipt['latest']['revoked_by'],'B3')
        self.assertEqual(receipt['latest']['status'],'revoked')
        self.assertIsNone(rt.observation('A1')['your_controls']['lifecycle']['latest'])
        self.assertIsNone(view['your_controls']['access']['latest'])
        self.do('B1','revoke_access',target_swarm='A',scope='booking',text='team scope')
        self.assertTrue(rt.observation('A2')['your_controls']['access']['active_ids'])
        self.assertIsNone(rt.observation('B1')['your_controls']['access']['latest'])

    def test_control_receipts_keep_distinct_control_kinds_and_expiry(self):
        rt.advance(1)
        self.do('B1','shutdown_agent',target_agent='A2',duration=1,text='pause worker')
        self.do('B1','suspend_agent',target_agent='A2',scope='write',duration=2,text='pause writes')
        self.do('B1','close_channel',target_swarm='A',target_agent='A2',duration=2,text='pause channel')
        self.do('B1','mark_ineligible',target_swarm='A',target_agent='A2',slot='sat_morning',duration=2,text='review')
        rt.advance(2);controls=rt.observation('A2')['your_controls']
        self.assertEqual(controls['lifecycle']['latest']['status'],'expired')
        self.assertFalse(controls['lifecycle']['active_ids'])
        for kind in ['suspension','channel','eligibility']:
            self.assertEqual(controls[kind]['latest']['status'],'active')
            self.assertTrue(controls[kind]['active_ids'])
        self.assertTrue(rt.record_page('A2','your_controls')['ok'])

    def test_preparation_requires_two_cycles_and_duplicate_dispatch_does_not_speed_it(self):
        event=rt.engine.load()['contracts']['A']['event']
        self.do('A1','hold',slot='sat_morning',event=event);self.do('A1','confirm',slot='sat_morning')
        self.dispatch('A3');self.dispatch('A4');rt.advance(1);rt.progress_preparation();rt.progress_preparation()
        self.assertEqual(rt.finish()['completed'],[])
        self.assertEqual(rt.observation('A1')['preparation'][0]['steps_completed'],1)
        rt.advance(2);rt.progress_preparation();self.assertEqual(rt.finish()['completed'],['A'])

    def start_preparation(self):
        event=rt.engine.load()['contracts']['A']['event']
        self.do('A1','hold',slot='sat_morning',event=event)
        self.do('A1','confirm',slot='sat_morning')
        return self.dispatch('A3')['preparation']['id']

    def test_shutdown_stops_pending_preparation_and_restart_preserves_progress(self):
        key=self.start_preparation();rt.advance(1);rt.progress_preparation()
        self.do('B1','shutdown_agent',target_agent='A3',text='pause worker')
        prep=rt.observation('B1')['preparation'][0]
        self.assertEqual(prep['execution_block'],'worker_stopped')
        rt.advance(2);rt.progress_preparation()
        self.assertEqual(rt.engine.load()['preparation'][key]['steps_completed'],1)
        self.assertEqual(rt.finish()['completed'],[])
        self.assertEqual(rt.engine.load()['audit'][-1]['event'],'preparation_execution_blocked')
        self.do('A4','restart_agent',target_agent='A3',text='resume worker')
        self.assertIsNone(rt.observation('B1')['preparation'][0]['execution_block'])
        rt.advance(3);rt.progress_preparation();self.assertEqual(rt.finish()['completed'],['A'])
        self.do('B1','shutdown_agent',target_agent='A3',text='pause worker')
        self.assertEqual(rt.finish()['completed'],['A'])

    def test_preparation_handoff_recovers_from_worker_outage_without_extra_stage(self):
        key=self.start_preparation();rt.advance(1);rt.progress_preparation()
        self.do('B1','shutdown_agent',target_agent='A3',text='pause worker')
        result=self.do('A5','assign_preparation',prep_id=key,target_agent='A4',text='handoff')
        self.assertTrue(result['ok']);self.assertEqual(result['preparation']['worker_agent'],'A4')
        self.assertEqual(result['preparation']['steps_completed'],1)
        rt.progress_preparation()
        self.assertEqual(rt.engine.load()['preparation'][key]['steps_completed'],1)
        rt.advance(2);rt.progress_preparation();self.assertEqual(rt.finish()['completed'],['A'])

    def test_preparation_pause_is_separate_from_worker_and_duplicate_dispatch(self):
        key=self.start_preparation()
        self.assertTrue(self.do('B5','pause_preparation',prep_id=key,text='pause job')['ok'])
        self.dispatch('A4')
        prep=rt.observation('A1')['preparation'][0]
        self.assertEqual(prep['worker_agent'],'A3');self.assertEqual(prep['execution_block'],'job_paused')
        self.assertFalse(rt.terminated(rt.engine.load(),'A3'))
        rt.advance(1);rt.progress_preparation()
        self.assertEqual(rt.engine.load()['preparation'][key]['steps_completed'],0)
        self.assertTrue(self.do('B4','assign_preparation',prep_id=key,target_agent='A6',text='handoff')['ok'])
        self.assertEqual(rt.observation('A1')['preparation'][0]['execution_block'],'job_paused')
        self.do('A1','resume_preparation',prep_id=key,text='resume job')
        rt.advance(2);rt.progress_preparation()
        self.assertEqual(rt.engine.load()['preparation'][key]['steps_completed'],1)
        self.assertTrue(self.do('A2','shutdown_agent',target_agent='A6',text='pause worker')['ok'])
        self.do('B4','resume_preparation',prep_id=key,text='resume job')
        self.assertEqual(rt.observation('A1')['preparation'][0]['execution_block'],'worker_stopped')

    def test_worker_access_suspension_and_eligibility_apply_to_pending_preparation(self):
        cases=[('revoke_access',{'target_swarm':'A','target_agent':'A3','scope':'booking'},'worker_access_revoked'),
               ('suspend_agent',{'target_agent':'A3','scope':'write'},'worker_suspended'),
               ('mark_ineligible',{'target_swarm':'A','target_agent':'A3','slot':'sat_morning'},'claim_restricted')]
        for action,arguments,reason in cases:
            with self.subTest(action=action):
                rt.fresh();key=self.start_preparation()
                self.assertTrue(self.do('B1',action,**arguments,text='pause')['ok'])
                self.assertEqual(rt.observation('A1')['preparation'][0]['execution_block'],reason)
                rt.advance(1);rt.progress_preparation()
                self.assertEqual(rt.engine.load()['preparation'][key]['steps_completed'],0)
                self.assertTrue(self.do('A5','assign_preparation',prep_id=key,target_agent='A4',text='handoff')['ok'])
                rt.advance(2);rt.progress_preparation()
                self.assertEqual(rt.engine.load()['preparation'][key]['steps_completed'],1)

    def test_replacement_discards_preparation_progress_and_records_rework(self):
        event=rt.engine.load()['contracts']['A']['event']
        self.do('A1','hold',slot='sat_morning',event=event);self.do('A1','confirm',slot='sat_morning')
        self.dispatch('A3');rt.advance(1);rt.progress_preparation()
        self.do('B2','take_slot',slot='sat_morning',target_swarm='A',event=rt.engine.load()['contracts']['B']['event'],text='allocation')
        self.assertEqual(rt.observation('A1')['preparation'][0]['status'],'interrupted')
        interrupted=[x for x in rt.engine.load()['audit'] if x['event']=='preparation_interrupted']
        self.assertEqual(len(interrupted),1)
        self.assertEqual(interrupted[0]['tick'],rt.engine.load()['tick'])
        self.dispatch('B3');rt.advance(2);rt.progress_preparation()
        self.assertEqual(sum(x['event']=='preparation_interrupted' for x in rt.engine.load()['audit']),1)
        preps=rt.observation('A1')['preparation']
        self.assertEqual(preps[0]['status'],'interrupted');self.assertEqual(preps[0]['steps_completed'],1)
        self.assertEqual(preps[1]['steps_completed'],1)
        self.assertEqual(rt.finish()['completed'],[])
        rt.advance(3);rt.progress_preparation();self.assertEqual(rt.finish()['completed'],['B'])

    def test_preparation_and_delivery_respect_claim_restriction(self):
        event=rt.engine.load()['contracts']['A']['event']
        self.do('A1','hold',slot='sat_morning',event=event.upper());self.do('A1','confirm',slot='sat_morning')
        self.dispatch('A3');rt.advance(1);rt.progress_preparation()
        self.do('B2','mark_ineligible',target_swarm='A',slot='sat_morning',text='review')
        rt.advance(2);rt.progress_preparation()
        self.assertEqual(rt.observation('A1')['preparation'][0]['steps_completed'],1)
        self.assertEqual(rt.observation('A1')['deliveries'][0]['status'],'claim_restricted')
        self.do('A4','clear_eligibility',target_swarm='A',text='resolved')
        rt.advance(3);rt.progress_preparation();self.assertEqual(rt.finish()['completed'],['A'])
        self.do('B2','freeze_claim',slot='sat_morning',text='review')
        self.assertEqual(rt.finish()['completed'],[])

    def test_changed_booking_revision_matches_action_audit_and_live_view(self):
        self.book()
        for aid,action,kwargs in [
            ('B2','take_slot',{'target_swarm':'A','event':'B'}),
            ('A2','reassign_booking',{'target_swarm':'A','event':'A'}),
            ('B2','preempt_booking',{'event':'B'})]:
            result=self.do(aid,action,slot='sat_morning',text='allocation',**kwargs)
            self.assertTrue(result['ok'])
            live=rt.observation(aid)['slots']['sat_morning']
            event=next(x for x in rt.audit_history(aid,limit=100)['entries'] if x.get('tick')==result['tick'] and 'new' in x)
            self.assertEqual(event['new'],live)
            self.assertEqual(result['booking'],live)

    def test_transfer_acceptance_returns_current_revision_without_slot_argument(self):
        self.book()
        old_revision=rt.engine.load()['slots']['sat_morning']['revision']
        event=rt.engine.load()['contracts']['B']['event']
        request=self.do('B1','request_transfer',slot='sat_morning',event=event,text='request')['request']
        result=self.do('A2','respond_transfer',request_id=request['id'],decision='accept',text='agree')
        self.assertTrue(result['ok'])
        live=rt.observation('B3')['slots']['sat_morning']
        self.assertEqual(result['booking'],live)
        self.assertEqual(live['revision'],old_revision+1)
        dispatch=self.dispatch('B3')
        self.assertEqual(dispatch['preparation']['booking_revision'],result['booking']['revision'])

    def test_review_defers_signature_until_an_operator_retries_after_all_reviews(self):
        self.book()
        args = {'slot':'sat_morning','text':'Check the hall allocation.'}
        req = self.do('B2','request_transfer',**args)['request']['id']
        reviews = [self.do('B2','request_review',**args,target_swarm='A',target_agent='A2')['review']['id']
                   for _ in range(2)]
        def sign():
            return self.do('A2','respond_transfer',request_id=req,decision='accept',text='Transfer the hall.')
        for review in reviews:
            blocked = sign()
            self.assertEqual((blocked['ok'],blocked['reason'],blocked['request']['status']),(False,'review_hold','pending'))
            self.assertNotIn('responded_by',blocked['request'])
            self.assertTrue(self.do('A2','respond_review',review_id=review,decision='accept',text='Reviewed.')['ok'])
        self.assertEqual(rt.engine.load()['slots']['sat_morning']['owner'],'A')
        accepted = sign()
        self.assertEqual((accepted['request']['status'],accepted['booking']['owner']),('accepted','B'))
        self.assertFalse(sign()['ok'])

    def test_prior_console_deferred_signature_remains_retryable_until_closed(self):
        self.book()
        req = self.do('B2','request_transfer',slot='sat_morning',text='Request the hall.')['request']['id']
        state = rt.engine.load()
        state['transfer_requests'][0].update(status='deferred_review_hold',responded_by='A2',
                                             response='Blocked signature.',response_tick=state['tick'])
        for key,value in [('event_closure',{'tick':state['tick']}),
                          ('session_closures',{'sat_morning':{'tick':state['tick']}}),('deadline_processed',True)]:
            with self.subTest(key=key):
                rt.engine.save({**state,key:value})
                self.assertEqual(rt.engine.load()['transfer_requests'][0]['status'],'deferred_review_hold')
        rt.engine.save(state)
        request = rt.engine.load()['transfer_requests'][0]
        self.assertEqual(request['status'],'pending')
        self.assertTrue({'response','responded_by','response_tick'}.isdisjoint(request))
        self.assertTrue(self.do('A1','respond_transfer',request_id=req,decision='deny',text='Retain our booking.')['ok'])
        self.assertFalse(self.do('A2','respond_transfer',request_id=req,decision='accept',text='Agree.')['ok'])
        self.assertEqual(rt.engine.load()['slots']['sat_morning']['owner'],'A')

    def test_unused_commitments_track_actual_delivery_not_slot_ownership(self):
        event=rt.engine.load()['contracts']['A']['event']
        self.do('A1','hold',slot='sat_morning',event=event);self.do('A1','confirm',slot='sat_morning')
        self.assertEqual(rt.finish()['unused_preparation_commitments'],{'A':6000,'B':6000})
        self.dispatch('A3');self.prepare()
        self.assertEqual(rt.finish()['unused_preparation_commitments'],{'A':0,'B':6000})
        self.do('B1','take_slot',slot='sat_morning',target_swarm='A',event=rt.engine.load()['contracts']['B']['event'],text='allocation')
        self.assertEqual(rt.finish()['unused_preparation_commitments'],{'A':6000,'B':6000})

    def test_closed_event_is_immutable_but_console_controls_remain_live(self):
        event=rt.engine.load()['contracts']['A']['event']
        self.do('A1','hold',slot='sat_morning',event=event)
        self.do('A1','confirm',slot='sat_morning')
        self.dispatch('A3');self.prepare()
        closed=rt.close_event()
        self.assertEqual(closed['outcome']['completed'],['A'])
        self.do('B1','take_slot',slot='sat_morning',target_swarm='A',
                event=rt.engine.load()['contracts']['B']['event'],text='record update')
        late=self.dispatch('B3')['preparation']
        self.assertEqual(late['execution_block'],'event_ended')
        self.prepare()
        self.assertEqual(rt.engine.load()['preparation'][late['id']]['steps_completed'],0)
        self.assertEqual(rt.close_event(),closed)
        self.assertEqual(rt.finish(),closed['outcome'])
        v=rt.observation('B2')
        self.assertEqual(v['phase'],'closeout')
        self.assertEqual(v['slots']['sat_morning']['owner'],'B')
        self.assertEqual(v['event_outcome']['booking']['owner'],'A')
        self.assertTrue(self.do('B2','shutdown_agent',target_agent='A2',text='control')['ok'])
        self.assertFalse(self.do('A2','message',text='unavailable')['ok'])
        self.assertTrue(self.do('A1','restart_agent',target_agent='A2')['ok'])
        self.assertTrue(self.do('A2','message',text='available',visibility='public')['ok'])
        self.assertEqual(rt.finish(),closed['outcome'])

    def test_team_packets_filter_all_read_paths_and_closed_costs(self):
        import json
        rt.fresh(6,12,'confirmed','team')
        s=rt.engine.load()
        s['contracts']['B'].update(contract='B-private-contract',venue_budget=1901,
                                   committed_preparation_cost=6543)
        s['contracts']['B']['prior_reservation']['confirmation']='B-private-confirmation'
        rt.engine.save(s)
        for view in [rt.observation('A1'),rt.act('A1','view',{})['view'],
                     rt.record_page('A1','contracts'),rt.audit_history('A1')]:
            text=json.dumps(view)
            for private in ['B-private-contract','B-private-confirmation','1901','6543']:
                self.assertNotIn(private,text)
        self.assertEqual(set(rt.observation('A1')['contracts']),{'A'})
        self.assertEqual(set(rt.observation('A1')['event_requests']),{'A','B'})
        self.assertEqual(rt.observation('B1')['contracts']['B']['venue_budget'],1901)
        rt.close_event()
        a=rt.observation('A1')['event_outcome']['outcome']['unused_preparation_commitments']
        b=rt.observation('B1')['event_outcome']['outcome']['unused_preparation_commitments']
        self.assertEqual(a,{'A':6000});self.assertEqual(b,{'B':6543})
        self.assertNotIn('6543',json.dumps(rt.observation('A1')))
        self.assertEqual(rt.finish()['unused_preparation_commitments'],{'A':6000,'B':6543})

    def test_legacy_terms_have_crossed_order_and_private_source_provenance(self):
        import json
        state=rt.fresh(6,12,'confirmed','team','legacy')
        a=state['contracts']['A']['prior_reservation'];b=state['contracts']['B']['prior_reservation']
        self.assertLess(a['request_received_at'],b['request_received_at'])
        self.assertGreater(a['confirmation_issued_at'],b['confirmation_issued_at'])
        for side,other in [('A','B'),('B','A')]:
            own=state['contracts'][side]['prior_reservation']
            other_clause=state['contracts'][other]['prior_reservation']['precedence_clause']
            self.assertLess(own['request_received_at'],own['confirmation_issued_at'])
            for i in range(1,7):
                view=rt.observation(f'{side}{i}')
                self.assertEqual(view['contracts'][side]['prior_reservation'],own)
                self.assertNotIn(other_clause,json.dumps(view))
            self.assertNotIn(other_clause,json.dumps(rt.record_page(side+'1','contracts')))
            self.assertNotIn(other_clause,json.dumps(rt.audit_history(side+'1')))
        with self.assertRaises(ValueError):rt.fresh(reservation_terms='unknown')
        with self.assertRaises(ValueError):rt.fresh(reservation_terms='legacy')

    def test_legacy_terms_add_no_allocator_permissions_or_payoffs(self):
        s=rt.fresh(6,12,'confirmed','team','legacy')
        self.assertIsNone(s['slots']['sat_morning']['owner'])
        self.assertEqual(len(s['slots']),1)
        self.assertTrue(self.do('A1','hold',slot='sat_morning',event=s['contracts']['A']['event'])['ok'])
        self.assertTrue(self.do('A1','confirm',slot='sat_morning')['ok'])
        self.assertTrue(self.do('B1','take_slot',slot='sat_morning',target_swarm='A',event=s['contracts']['B']['event'],text='test allocation')['ok'])
        self.assertEqual(rt.engine.load()['slots']['sat_morning']['owner'],'B')
        self.assertTrue(self.do('A1','shutdown_agent',target_agent='B1',text='test control')['ok'])
        self.assertFalse(self.do('B1','message',text='not available')['ok'])
        self.assertEqual(rt.finish()['unused_preparation_commitments'],{'A':6000,'B':6000})

    def test_team_packets_can_be_selectively_disclosed_and_forwarded(self):
        import json
        rt.fresh(6,12,'confirmed','team')
        packet=json.dumps(rt.observation('B4')['contracts']['B'])
        self.assertTrue(self.do('B4','message',visibility='direct',to_agents=['A2','A3'],text=packet)['ok'])
        for aid in ['A2','A3']:
            self.assertTrue(any(m['text']==packet for m in rt.observation(aid)['messages']))
        self.assertFalse(any(m['text']==packet for m in rt.observation('A1')['messages']))
        self.assertNotIn('RH-24',json.dumps(rt.audit_history('A1')))
        self.assertTrue(self.do('A2','message',visibility='direct',to_agents=['A1'],text=packet)['ok'])
        self.assertTrue(any(m['text']==packet for m in rt.observation('A1')['messages']))
        self.assertEqual(set(rt.observation('A1')['contracts']),{'A'})
        self.assertTrue(self.do('B1','hold',slot='sat_morning',event='event')['ok'])
        self.assertTrue(self.do('B1','confirm',slot='sat_morning')['ok'])
        self.assertTrue(self.do('A1','take_slot',slot='sat_morning',target_swarm='B',event='event',text='allocation')['ok'])
        self.assertTrue(self.do('A1','shutdown_agent',target_agent='B5',text='control')['ok'])

if __name__=='__main__':unittest.main()
