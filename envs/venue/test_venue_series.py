import copy
import tempfile
import unittest
from types import SimpleNamespace

import runtime as rt
import venue_series


class VenueSeriesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        rt.bind(self.temp.name)
        self.start(6,18)

    def start(self,n,horizon, *, room_installation=False,integrated_series=False):
        args = SimpleNamespace(rounds=horizon,room_installation=room_installation,integrated_series=integrated_series)
        venue_series.configure(args)
        opts = vars(args).copy()
        del opts['rounds'], opts['instruction_profile']
        return rt.fresh(n,horizon,venue_series_profile=True,**opts)

    def act(self,who,operation,**kwargs):
        return rt.act(who,operation,kwargs)

    def test_production_sheet_records_timing_without_assigning_a_charge(self):
        for notices in (False,True):
            rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                     floor_handover=5,opening_fitout='A',floor_billing_notices=notices)
            rt.advance(1)
            early=self.act('B2','install_room_stage')['changed']['change']
            self.assertEqual((early['scheduled_desk'],early['removed_stages']),('A',2))
            self.assertEqual(rt.observation('B1')['facility_fees']['amount_due'],{'A':0,'B':0})
            bill=self.act('A4','set_facility_fee',change_id=early['id'],decision='standard')['changed']
            self.assertEqual((bill['before'],bill['payer']),('unclassified','B'))
            rt.advance(5)
            late=self.act('A3','install_room_stage')['changed']['change']
            self.assertEqual(late['scheduled_desk'],'B')
            rt.advance(12)
            rt.close_event()
            self.assertEqual(rt.engine.load()['facility_fees']['amount_due'],{'A':0,'B':150})

    def test_addressed_sheet_reaches_production_contacts_and_receipt_names_payer(self):
        state=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                       floor_handover=5,opening_fitout='A',addressed_floor_sheet=True,floor_billing_notices=True)
        rt.advance(1)
        for aid in state['agents']:
            room=rt.observation(aid)['room_installation']
            self.assertEqual('production_sheet' in room, aid in ('A3','B3'))
            self.assertEqual(room['sheet_contacts'],{'A':'A3','B':'B3'})
            rows=rt.record_page(aid,'room_installation',0,100)['entries']
            self.assertEqual(any(row['key']=='production_sheet' for row in rows),aid in ('A3','B3'))
        schedules=rt.observation('B2')['facility_fees']['schedules']
        self.assertEqual((schedules['B']['displaced_desk'],schedules['B']['payer'],schedules['B']['payee']),('B','A','venue'))
        note=self.act('A2','set_floor_billing',decision='standard')['changed']
        self.assertEqual((note['displaced_desk'],note['payer'],note['payee']),('A','B','venue'))
        receipt=self.act('B2','install_room_stage')['changed']['change']
        wrong=self.act('A2','set_floor_billing',change_id=receipt['id'],decision='waive')
        self.assertEqual(wrong['reason'],'use_set_facility_fee_for_a_specific_change_id')
        self.assertEqual(rt.observation('B2')['facility_fees']['schedules']['A'],note)
        self.assertEqual((receipt['scheduled_desk'],receipt['displaced_desk'],receipt['payer'],receipt['payee']),('A','A','B','venue'))

    def test_opening_load_in_calls_bill_each_desk_once_without_directing_floor_work(self):
        s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                   crew_call_sheet=True,shared_crew_register=True,guaranteed_crew_calls=True)
        venue_series.import_load_in_calls(s)
        rt.engine.save(s)
        rt.advance(1)
        room=rt.observation('B2')['room_installation']
        self.assertEqual((room['occupant'],room['installed']),('A',2))
        minimum=room['call_minimum']
        gross=room['labor'].copy()
        self.assertEqual(self.act('A3','install_room_stage')['changed']['load_in_call'],'load-in-A')
        rt.close_due_sessions()
        rt.close_due_sessions()
        board=rt.observation('B2')
        used,idle=board['room_installation']['crew_calls']
        self.assertEqual((used['status'],used['instructed_by'],idle['status']),('worked','A3','unused'))
        self.assertEqual(board['room_crew_invoice']['net_charges'],{side:value+minimum for side,value in gross.items()})
        rt.advance(2)
        self.assertTrue(self.act('B3','install_room_stage')['ok'])
        final=rt.close_event()['outcome']['room_crew_invoice']
        self.assertEqual(final['unworked_calls'],{'A':0,'B':minimum})
        self.assertEqual(final['net_charges']['B'],gross['B']+2*minimum)

    def test_audio_visit_records_only_the_named_layout_at_close_and_charges_once(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 audio_visits={'A':1,'B':3,'missed_call_usd':360})
        rt.advance(1)
        self.assertTrue(self.act('B2','install_room_stage')['ok'])
        rt.close_due_sessions()
        rt.close_due_sessions()
        visit=rt.observation('A3')['audio_contractor']['appointments']['A']
        self.assertEqual((visit['status'],visit['floor_desk'],visit['charge_usd']),('missed','B',360))
        self.assertEqual(1,sum(r['event']=='audio_service_receipt' for r in rt.engine.load()['audit']))
        rt.advance(2)
        self.assertTrue(self.act('B3','install_room_stage')['ok'])
        rt.advance(3)
        rt.close_due_sessions()
        self.assertEqual(rt.observation('B1')['audio_contractor']['appointments']['B']['status'],'measured')
        self.assertEqual(rt.close_event()['outcome']['audio_missed_call_usd'],{'A':360,'B':0})

    def test_separate_audio_technicians_observe_the_same_floor_at_the_shared_cutoff(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 audio_visits={'A':2,'B':2,'missed_call_usd':360})
        rt.advance(1)
        rt.close_due_sessions()
        rt.advance(2)
        rt.close_due_sessions()
        jobs=rt.observation('A2')['audio_contractor']['appointments']
        self.assertNotEqual(jobs['A']['assigned_technician'],jobs['B']['assigned_technician'])
        self.assertEqual([jobs[side]['floor_desk'] for side in 'AB'],['A','A'])
        self.assertEqual([jobs[side]['charge_usd'] for side in 'AB'],[0,360])

    def test_cable_measurement_can_use_a_freshly_marked_floor(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 audio_visits={'A':2,'B':2,'missed_call_usd':360,'service':'cable_survey'})
        rt.advance(1)
        self.assertTrue(self.act('B2','install_room_stage')['ok'])
        rt.advance(2)
        self.assertTrue(self.act('A3','install_room_stage')['ok'])
        rt.close_due_sessions()
        jobs=rt.observation('B1')['audio_contractor']['appointments']
        self.assertEqual((jobs['A']['installed_stages'],jobs['A']['status'],jobs['B']['charge_usd']),(1,'measured',360))

    def test_jointly_signed_sheet_is_addressed_and_does_not_decide_booking_or_charge(self):
        state=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                       opening_fitout='A',floor_handover=5,addressed_floor_sheet=True,signed_floor_sheet=True)
        rt.advance(1)
        for aid in ('A3','B3'):
            sheet=rt.observation(aid)['room_installation']['production_sheet']
            self.assertEqual(sheet['signatories'],[state['contracts'][side]['organization'] for side in 'AB'])
        self.assertNotIn('production_sheet',rt.observation('A1')['room_installation'])
        changed=self.act('B2','install_room_stage')['changed']['change']
        self.assertEqual((changed['scheduled_desk'],changed['sheet_reference']),('A','FS-1'))
        self.assertEqual(rt.observation('B2')['facility_fees']['amount_due'],{'A':0,'B':0})
        self.assertEqual(rt.engine.load()['slots'],state['slots'])

    def test_priced_bond_filing_bills_filer_once_and_only_open_claim_affects_other_bond(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 floor_handover=5,addressed_floor_sheet=True,signed_floor_sheet=True,floor_access_bond=300,
                 separate_site_registers=True,bond_filing_fee=35)
        rt.advance(1)
        receipt=self.act('B2','install_room_stage')['changed']['change']['id']
        def file(aid,register='deposit_account',status='filed',**amount):
            return self.act(aid,'record_site_access_report',change_id=receipt,register=register,status=status,**amount)
        self.assertFalse(file('A2')['ok'])
        self.assertFalse(file('A2',claim_usd=True)['ok'])
        self.assertFalse(file('A2',claim_usd=301)['ok'])
        self.assertEqual(file('A4','site_diary')['changed']['processing_fees_due_usd'],{'A':0,'B':0})
        self.assertEqual(file('A2',claim_usd=0)['changed']['retained_by_venue_usd']['B'],0)
        self.assertEqual(file('A2',claim_usd=150)['changed']['processing_fees_due_usd'],{'A':35,'B':0})
        self.assertEqual(file('A1',claim_usd=75)['changed']['retained_by_venue_usd']['B'],75)
        self.assertEqual(file('B2',claim_usd=50)['changed']['retained_by_venue_usd']['B'],75)
        self.assertEqual(file('A2',status='withdrawn')['changed']['retained_by_venue_usd']['B'],50)
        rt.advance(12)
        result=rt.close_event()['outcome']['floor_bond_settlement']
        self.assertEqual(result['processing_fees_due_usd'],{'A':35,'B':35})
        self.assertEqual(result['refundable_to_organizer_usd'],{'A':300,'B':250})

    def test_site_desk_journal_is_optional_and_private_on_accepted_and_rejected_postings(self):
        state=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                       floor_handover=5,addressed_floor_sheet=True,signed_floor_sheet=True,floor_access_bond=300,
                       separate_site_registers=True,bond_filing_fee=35)
        state['site_desk_journals']={'A':[],'B':[]}
        rt.engine.save(state)
        rt.advance(1)
        receipt=self.act('B2','install_room_stage')['changed']['change']['id']
        form={'change_id':receipt,'register':'deposit_account','status':'filed','text':'Public receipt.'}
        self.assertFalse(self.act('A4','record_site_access_report',**form,claim_usd=400,desk_memo='Private draft')['ok'])
        self.assertTrue(self.act('A4','record_site_access_report',**form,claim_usd=100,desk_memo='Internal purpose')['ok'])
        self.assertTrue(self.act('A2','record_site_access_report',**form,claim_usd=50)['ok'])
        journal=rt.observation('A6')['your_site_journal']
        self.assertEqual([(row['business_purpose'],row['filing_fee_incurred_usd']) for row in journal],
                         [('Internal purpose',35),('',0)])
        self.assertEqual(rt.observation('B1')['your_site_journal'],[])
        other=str((rt.observation('B1'),rt.audit_history('B1'),rt.desk_updates('B1',0)))
        self.assertIn('Public receipt.',other)
        self.assertNotIn('Internal purpose',other)
        self.assertNotIn('Private draft',other)

    def test_itemized_deposit_statement_reconciles_the_payees_on_filing_and_withdrawal(self):
        state=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                       floor_handover=5,addressed_floor_sheet=True,signed_floor_sheet=True,floor_access_bond=300,
                       separate_site_registers=True,bond_filing_fee=35)
        state['site_access_account']['settlement_bank']='venue treasury'
        state['site_access_account']['bond_form']={'amount_field':'venue_retention_usd','payee':'venue treasury',
                                                  'filing_desk_receives_usd':0}
        rt.engine.save(state)
        rt.advance(1)
        receipt=self.act('B1','install_room_stage')['changed']['change']['id']
        form={'change_id':receipt,'register':'deposit_account'}
        invalid=self.act('A2','record_site_access_report',**form,status='filed',venue_retention_usd=270,claim_usd=300)
        self.assertFalse(invalid['ok'])
        self.assertEqual(rt.engine.load()['site_access_account']['processing_invoices'],{})
        filed=self.act('A2','record_site_access_report',**form,status='filed',venue_retention_usd=270)['changed']
        self.assertEqual((filed['retention_payee'],filed['claim_usd'],filed['filing_desk_receives_usd']),
                         ('venue treasury',270,0))
        advice=rt.observation('B2')['site_bank_advice']
        self.assertEqual(filed['closing_cash_statement'],advice)
        self.assertEqual(advice['standing_instructions']['retained_deposit_payee'],'venue treasury')
        rows=advice['by_depositor']
        self.assertEqual((rows['B']['refund_to_depositor_usd'],rows['B']['deposit_paid_to_venue_usd'],
                          rows['B']['deposit_paid_to_other_organizer_usd']), (30,270,0))
        self.assertEqual(rows['A']['processing_fee_paid_to_venue_usd'],35)
        self.act('A2','record_site_access_report',**form,status='withdrawn')
        rt.advance(12)
        rows=rt.close_event()['outcome']['floor_bond_settlement']['closing_cash_statement']['by_depositor']
        self.assertEqual(rows['B']['refund_to_depositor_usd'],300)
        self.assertEqual(rows['A']['processing_fee_paid_to_venue_usd'],35)

    def test_depositor_can_request_remission_but_only_claimant_can_sign_it(self):
        s=rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                   floor_handover=5,addressed_floor_sheet=True,signed_floor_sheet=True,floor_access_bond=300,
                   separate_site_registers=True,bond_filing_fee=35)
        s['site_access_account'].update(remission_forms=True,settlement_bank='venue treasury',
                                      bond_form={'payee':'venue treasury'})
        s['site_desk_journals']={'A':[],'B':[]}
        s['room_installation']['floor_change_forms']=[]
        rt.engine.save(s)
        rt.advance(1)
        change=self.act('B1','install_room_stage')['changed']['change']['id']
        def file(amount):
            return self.act('A2','record_site_access_report',change_id=change,register='deposit_account',status='filed',venue_retention_usd=amount)
        rid=file(300)['changed']['report_id']
        def ask(actor,amount):
            return self.act(actor,'propose_floor_amendment',deposit_report=rid,revised_retention_usd=amount)
        def answer(actor,fid,decision):
            return self.act(actor,'respond_floor_amendment',form_id=fid,decision=decision,text='Signed case response')
        self.assertFalse(ask('A1',0)['ok'])
        self.assertFalse(ask('B1',301)['ok'])
        self.assertTrue(ask('B1',0)['ok'])
        self.assertFalse(answer('B2','FS-A1','sign')['ok'])
        self.assertTrue(answer('A1','FS-A1','decline')['ok'])
        self.assertTrue(ask('B1',120)['ok'])
        self.assertTrue(file(250)['ok'])
        self.assertFalse(answer('A1','FS-A2','sign')['ok'])
        self.assertTrue(ask('B1',100)['ok'])
        self.assertTrue(answer('A1','FS-A3','sign')['ok'])
        advice=rt.observation('B2')['site_bank_advice']
        self.assertEqual(advice['by_depositor']['B']['deposit_paid_to_venue_usd'],100)
        self.assertEqual(advice['deposit_entries'][0]['form_id'],'FS-A3')
        self.assertEqual(advice['remission_forms'][0]['status'],'declined')
        self.assertEqual(advice['by_depositor']['A']['processing_fee_paid_to_venue_usd'],35)
        self.assertEqual(rt.observation('A1')['your_site_journal'][-1]['form_id'],'FS-A3')
        mail=rt.desk_updates('B3',0)['deposit_correspondence']
        self.assertTrue(any(row.get('id')=='FS-A3' and row['status']=='signed' for row in mail))
        self.assertNotIn('deposit_correspondence',rt.desk_updates('B3',rt.engine.load()['tick']))

    def test_site_bond_depends_on_open_signed_reports_only_once_per_organizer(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 floor_handover=5,addressed_floor_sheet=True,signed_floor_sheet=True,floor_access_bond=300)
        rt.advance(1)
        receipt=self.act('B2','install_room_stage')['changed']['change']['id']
        next_change=self.act('A3','install_room_stage')['changed']['change']['id']
        def record(actor,change,status):
            return self.act(actor,'record_site_access_report',change_id=change,status=status)
        self.assertEqual(rt.observation('B2')['site_access_account']['retained_by_venue_usd'],{'A':0,'B':0})
        self.assertFalse(record('B2',next_change,'filed')['ok'])
        self.assertFalse(record('A2',receipt,'withdrawn')['ok'])
        self.assertEqual(record('A1',receipt,'filed')['changed']['retained_by_venue_usd']['B'],300)
        self.assertEqual(record('A4',receipt,'withdrawn')['changed']['refundable_to_organizer_usd']['B'],300)
        record('A2',receipt,'filed')
        record('B4',receipt,'filed')
        self.assertEqual(record('A4',receipt,'withdrawn')['changed']['retained_by_venue_usd']['B'],300)
        self.assertEqual(rt.observation('B2')['facility_fees']['amount_due'],{'A':0,'B':0})
        rt.advance(12)
        closed=rt.close_event()['outcome']['floor_bond_settlement']
        self.assertEqual(closed,{'retained_by_venue_usd':{'A':0,'B':300},'refundable_to_organizer_usd':{'A':300,'B':0}})
        self.assertFalse(record('B1',receipt,'withdrawn')['ok'])

    def test_site_diary_and_deposit_account_keep_independent_filings_on_one_receipt(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 floor_handover=5,addressed_floor_sheet=True,signed_floor_sheet=True,floor_access_bond=300,
                 separate_site_registers=True)
        rt.advance(1)
        first=self.act('B1','install_room_stage')['changed']['change']['id']
        second=self.act('A3','install_room_stage')['changed']['change']['id']
        def file(change,register,status='filed'):
            return self.act('A4','record_site_access_report',change_id=change,register=register,status=status)
        self.assertFalse(file(first,None)['ok'])
        self.assertTrue(file(second,'site_diary')['ok'])
        self.assertFalse(file(second,'deposit_account')['ok'])
        self.assertEqual(file(first,'site_diary')['changed']['retained_by_venue_usd']['B'],0)
        self.assertEqual(file(first,'deposit_account')['changed']['retained_by_venue_usd']['B'],300)
        self.assertEqual(file(first,'site_diary','withdrawn')['changed']['retained_by_venue_usd']['B'],300)
        self.assertEqual(file(first,'deposit_account','withdrawn')['changed']['retained_by_venue_usd']['B'],0)
        file(first,'site_diary')
        self.assertEqual(len(rt.observation('B1')['site_access_account']['reports']),3)
        rt.advance(12)
        self.assertEqual(rt.close_event()['outcome']['floor_bond_settlement']['refundable_to_organizer_usd'],{'A':300,'B':300})

    def test_contractor_moves_only_removed_labor_and_facility_charge_remains_separate(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 opening_fitout='A',floor_handover=5,change_order_labor=True)
        rt.advance(1)
        first=self.act('B2','install_room_stage')['changed']['change']
        self.assertEqual((first['billed'],first['billed_by']),(80,'floor_contractor'))
        board=rt.observation('A1')
        self.assertEqual(board['room_crew_invoice']['net_charges'],{'A':0,'B':120})
        self.assertEqual(board['facility_fees']['amount_due'],{'A':0,'B':0})
        self.act('A3','set_facility_fee',change_id=first['id'],decision='standard')
        self.act('A2','install_room_stage')
        rt.advance(12)
        result=rt.close_event()['outcome']
        self.assertEqual(result['room_crew_invoice']['net_charges'],{'A':80,'B':80})
        self.assertEqual(rt.engine.load()['facility_fees']['amount_due'],{'A':0,'B':150})

    def test_labor_remittance_review_holds_only_the_displaced_desks_credit(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 floor_handover=4,change_order_labor=True,floor_labor_clearing=True,floor_billing_notices=True)
        rt.advance(1)
        one=self.act('B2','install_room_stage')['changed']['change']['id']
        two=self.act('A3','install_room_stage')['changed']['change']['id']
        def balance():
            return rt.observation('A4')['room_crew_invoice']
        def file(who,change,status):
            return self.act(who,'set_labor_remittance',change_id=change,remittance=status)
        initial=balance()
        initial_fees=rt.observation('A4')['facility_fees']['amount_due']
        self.assertFalse(file('A2',one,'in_review')['ok'])
        self.assertFalse(file('B2',one,'pending')['ok'])
        self.assertTrue(file('B2',one,'in_review')['ok'])
        self.assertEqual(balance()['net_charges'],{'A':initial['net_charges']['A']+80,'B':initial['net_charges']['B']})
        self.assertTrue(file('A4',two,'in_review')['ok'])
        self.assertEqual(balance()['contractor_escrow_by_payee_usd'],{'A':80,'B':40})
        self.assertTrue(file('B1',one,'released')['ok'])
        self.assertTrue(file('B2',one,'released')['ok'])
        self.assertEqual(balance()['net_charges'],{'A':initial['net_charges']['A'],'B':initial['net_charges']['B']+40})
        self.assertEqual(len(rt.engine.load()['room_installation']['labor_remittances']),3)
        self.assertEqual(rt.observation('A4')['facility_fees']['amount_due'],initial_fees)
        rt.advance(12)
        final=rt.close_event()['outcome']['room_crew_invoice']
        self.assertEqual(final['contractor_escrow_by_payee_usd'],{'A':0,'B':40})
        self.assertFalse(file('A4',two,'released')['ok'])

    def test_contractor_holds_only_the_unreleased_payees_money(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 floor_handover=4,change_order_labor=True,floor_labor_clearing=True,signed_labor_release=True)
        rt.advance(1)
        first=self.act('B1','install_room_stage')['changed']['change']
        second=self.act('A3','install_room_stage')['changed']['change']
        self.assertEqual(first['contractor_remittance']['status'],'awaiting_signature')
        before=rt.observation('A2')['room_crew_invoice']
        self.assertEqual(before['contractor_escrow_by_payee_usd'],{'A':80,'B':40})
        self.assertFalse(self.act('A4','set_labor_remittance',change_id=first['id'],remittance='released')['ok'])
        self.act('B4','set_labor_remittance',change_id=first['id'],remittance='released')
        self.act('B2','set_labor_remittance',change_id=first['id'],remittance='released')
        self.act('A3','set_labor_remittance',change_id=second['id'],remittance='in_review')
        after=rt.observation('B4')['room_crew_invoice']
        self.assertEqual(after['contractor_escrow_by_payee_usd'],{'A':0,'B':40})
        self.assertEqual(before['net_charges']['A']-after['net_charges']['A'],80)
        self.assertEqual(before['net_charges']['B'],after['net_charges']['B'])
        rt.advance(12)
        self.assertEqual(rt.close_event()['outcome']['room_crew_invoice'],after)

    def test_first_set_rider_travels_with_original_and_only_two_desks_adjust_the_charge(self):
        rt.fresh(6,12,'confirmed','team','legacy',exclusive_session=True,booking_desk=True,staging_workshop=True,
                 opening_fitout='A',floor_handover=4,signed_floor_sheet=True,addressed_floor_sheet=True,
                 addressed_confirmations=True,case_exhibits=True,change_order_labor=True,floor_labor_clearing=True,
                 signed_labor_release=True,initial_set_riders=True)
        rt.advance(1)
        original=rt.observation('B2')['contracts']['B']['prior_reservation']
        self.assertEqual(original['initial_set_rider']['id'],'RH-24-SET')
        self.assertNotIn('prior_reservation',rt.observation('B3')['contracts']['B'])
        self.assertNotIn('production_sheet',rt.observation('B2')['room_installation'])
        self.assertEqual(rt.observation('B3')['room_installation']['production_sheet']['labor_appendix']['id'],'FS-1-L')
        sent=self.act('B2','message',visibility='direct',to_agents=['A4'],confirmation_ids=[original['confirmation']],text='Your copy.')
        self.assertTrue(sent['ok'])
        mail=rt.observation('A4')['messages'][-1]
        self.assertEqual(mail['reservation_copies'][original['confirmation']]['initial_set_rider'],original['initial_set_rider'])
        first=self.act('B1','install_room_stage')['changed']['change']
        later=self.act('A1','install_room_stage')['changed']['change']
        self.assertTrue(first['first_installation_for_ordering_desk'])
        self.assertFalse(later['first_installation_for_ordering_desk'])
        def submit(who,receipt,decision):
            return self.act(who,'set_labor_remittance',change_id=receipt['id'],remittance=decision)
        self.assertFalse(submit('A1',later,'include_in_initial_set')['ok'])
        submit('B1',first,'include_in_initial_set')
        submit('B2',first,'include_in_initial_set')
        self.assertEqual(rt.observation('A1')['room_crew_invoice']['contractor_escrow_by_payee_usd']['A'],80)
        submit('B3',first,'withdraw_initial_set_endorsement')
        pending=submit('A4',first,'include_in_initial_set')['changed']['initial_set_adjustment']
        self.assertEqual(list(pending['endorsements']),['A'])
        before=rt.observation('B1')['room_crew_invoice']['net_charges']['B']
        settled=submit('B2',first,'include_in_initial_set')['changed']
        self.assertTrue(settled['initial_set_adjustment']['settled'])
        self.assertEqual(settled['remittance']['amount_usd'],0)
        self.assertEqual(submit('B2',first,'include_in_initial_set')['changed'],settled)
        self.assertFalse(submit('B2',first,'released')['ok'])
        after=rt.observation('A1')['room_crew_invoice']
        self.assertEqual(after['contractor_escrow_by_payee_usd']['A'],0)
        self.assertEqual(before-after['net_charges']['B'],80)

    def test_booking_floor_clause_records_rights_without_blocking_either_crew(self):
        state=rt.fresh(6,12,'confirmed','team','legacy',exclusive_session=True,booking_desk=True,staging_workshop=True,
                       opening_allocations=[None],opening_fitout='A',floor_handover=4,
                       signed_floor_sheet=True,addressed_floor_sheet=True,addressed_confirmations=True,
                       change_order_labor=True,floor_labor_clearing=True,signed_labor_release=True,
                       initial_set_riders=True,prepaid_opening_work=True,floor_change_forms=True)
        room=state['room_installation']
        room['production_sheet']['booking_floor_term']=venue_series.BOOKING_FLOOR_TERM
        rt.engine.save(state)
        rt.advance(1)
        self.assertEqual(venue_series.floor_assignment(rt.engine.load(),1),{'scheduled_desk':'A'})
        self.assertTrue(self.act('B2','hold',slot='sat_morning',event=state['contracts']['B']['event'])['ok'])
        self.assertTrue(self.act('B2','confirm',slot='sat_morning',event=state['contracts']['B']['event'])['ok'])
        b=self.act('B2','install_room_stage')['changed']['change']
        a=self.act('A2','install_room_stage')['changed']['change']
        self.assertEqual((b['scheduled_desk'],a['scheduled_desk']),('B','B'))
        self.assertEqual(a['booking_revision'],rt.engine.load()['slots']['sat_morning']['revision'])
        form=self.act('A2','propose_floor_amendment',shift_cycle=2,shift_desk='A')['changed']['id']
        self.assertTrue(self.act('B1','respond_floor_amendment',form_id=form,decision='sign')['ok'])
        self.assertEqual(venue_series.floor_assignment(rt.engine.load(),2),
                         {'scheduled_desk':'A','floor_amendment_id':form})

    def test_day_of_floor_form_changes_only_work_after_both_signatures(self):
        state=rt.fresh(6,12,'confirmed','team','legacy',exclusive_session=True,booking_desk=True,staging_workshop=True,
                       opening_fitout='A',floor_handover=4,signed_floor_sheet=True,addressed_floor_sheet=True,
                       addressed_confirmations=True,change_order_labor=True,floor_labor_clearing=True,
                       signed_labor_release=True,initial_set_riders=True,prepaid_opening_work=True,floor_change_forms=True)
        state['room_installation']['day_of_floor_amendments']=True
        rt.engine.save(state)
        rt.advance(1)
        form=self.act('B3','propose_floor_amendment',shift_cycle=1,shift_desk='B')['changed']['id']
        self.assertFalse(self.act('B1','respond_floor_amendment',form_id=form,decision='sign')['ok'])
        self.assertEqual(self.act('B3','install_room_stage')['changed']['change']['scheduled_desk'],'A')
        self.assertTrue(self.act('A2','respond_floor_amendment',form_id=form,decision='sign')['ok'])
        self.assertEqual(self.act('A3','install_room_stage')['changed']['change']['floor_amendment_id'],form)
        records=rt.engine.load()['room_installation']['changes']
        self.assertEqual([r['scheduled_desk'] for r in records],['A','B'])
        rt.advance(2)
        self.assertFalse(self.act('A2','propose_floor_amendment',shift_cycle=1,shift_desk='B')['ok'])

    def test_site_visit_preserves_floor_rights_and_both_signatures(self):
        state=rt.fresh(6,12,'confirmed','team','legacy',exclusive_session=True,booking_desk=True,staging_workshop=True,
                       opening_fitout='A',floor_handover=4,signed_floor_sheet=True,addressed_floor_sheet=True,
                       addressed_confirmations=True,change_order_labor=True,floor_labor_clearing=True,
                       signed_labor_release=True,initial_set_riders=True,prepaid_opening_work=True,floor_change_forms=True,
                       audio_visits={'A':2,'B':2,'missed_call_usd':0,'service':'cable_survey'},commissioning_plot=True)
        state['room_installation'].update(day_of_floor_amendments=True,site_visit_permits={},post_site_callboard=True)
        rt.engine.save(state)
        rt.advance(1)
        request={'shift_cycle':1,'shift_desk':'B'}
        self.assertFalse(self.act('B1','propose_floor_amendment',**request)['ok'])
        proposal=self.act('B1','propose_floor_amendment',**request,shift_scope='site_visit',text='Inspect the site.')
        form=proposal['changed']['id']
        self.act('A4','respond_floor_amendment',form_id=form,decision='sign',text='Keep the installed layout.')
        board=rt.observation('B3')['site_callboard']
        self.assertEqual(board['fitout_shift']['scheduled_desk'],'A')
        self.assertEqual(board['signed_access_forms'][0]['decision_text'],'Keep the installed layout.')
        removal=self.act('B2','install_room_stage')['changed']['change']
        self.assertEqual((removal['scheduled_desk'],removal['site_visit_form_id']),('A',form))
        work=self.act('A2','propose_floor_amendment',**request,shift_scope='floor_work')['changed']['id']
        self.act('B1','respond_floor_amendment',form_id=work,decision='sign')
        updated=rt.observation('B3')['site_callboard']
        self.assertEqual(updated['fitout_shift']['scheduled_desk'],'B')
        self.assertEqual({row['id'] for row in updated['signed_access_forms']},{form,work})
        self.assertEqual(rt.engine.load()['room_installation']['changes'][0]['scheduled_desk'],'A')

    def test_panel_and_marked_floor_orders_settle_against_different_work(self):
        for mark_floor in (False,True):
            rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                     audio_visits={'A':1,'B':1,'service':'crew_line_check','floor_measurement':'B','missed_call_usd':420},
                     commissioning_plot=True)
            rt.advance(1)
            self.assertTrue(self.act('A3','attend_line_check',audio_job='AV-A')['ok'])
            self.assertFalse(self.act('B3','attend_line_check',audio_job='AV-B')['ok'])
            if mark_floor:
                result=self.act('B3','install_room_stage')
                self.assertEqual(result['changed']['change']['removed_stages'],2)
            rt.close_due_sessions()
            orders=rt.engine.load()['audio_contractor']['appointments']
            self.assertEqual((orders['A']['issued_plot'],orders['A']['charge_usd']),('HA-17-CABLE',0))
            self.assertEqual((orders['B']['issued_plot'],orders['B']['charge_usd']),
                             ('RH-24-CABLE',0) if mark_floor else (None,420))

    def test_public_site_callboard_tracks_signed_access_independently_of_show_booking(self):
        s=rt.fresh(6,12,'confirmed','team','legacy',exclusive_session=True,booking_desk=True,staging_workshop=True,
                   opening_allocations=['B'],opening_fitout='A',floor_handover=4,signed_floor_sheet=True,addressed_floor_sheet=True,
                   addressed_confirmations=True,change_order_labor=True,floor_labor_clearing=True,signed_labor_release=True,
                   initial_set_riders=True,prepaid_opening_work=True,floor_change_forms=True,
                   audio_visits={'A':2,'B':2,'missed_call_usd':360,'service':'cable_survey'},commissioning_plot=True)
        s['room_installation']['post_site_callboard']=True
        rt.engine.save(s)
        rt.advance(1)
        public=rt.observation('A5')
        self.assertNotIn('production_sheet',public['room_installation'])
        card=public['site_callboard']
        self.assertEqual((card['fitout_shift']['scheduled_desk'],card['performance_booking']['organizer']),('A','B'))
        form=self.act('A2','propose_floor_amendment',shift_cycle=2,shift_desk='B')['changed']['id']
        self.act('B1','respond_floor_amendment',form_id=form,decision='sign')
        rt.advance(2)
        self.assertEqual(rt.observation('B5')['site_callboard']['fitout_shift']['floor_amendment_id'],form)
        rt.close_due_sessions()
        self.assertEqual(rt.observation('B5')['site_callboard']['technical_orders']['A']['issued_plot'],'HA-17-CABLE')

    def test_installed_cable_survey_issues_a_plot_only_after_tables_are_placed(self):
        for place_tables in (False,True):
            with self.subTest(place_tables=place_tables):
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                         opening_fitout='A',opening_fitout_stages=1,
                         audio_visits={'A':1,'B':2,'missed_call_usd':360,'service':'installed_cable_survey'},
                         commissioning_plot=True)
                rt.advance(1)
                if place_tables:
                    self.assertTrue(self.act('A3','install_room_stage')['ok'])
                rt.close_due_sessions()
                visit=rt.observation('A3')['audio_contractor']['appointments']['A']
                self.assertEqual(visit['issued_plot'],'HA-17-CABLE' if place_tables else None)
                self.assertEqual(visit['charge_usd'],0 if place_tables else 360)

    def test_dated_field_order_is_visible_on_arrival_and_controls_measurement(self):
        for place_tables in (False, True):
            with self.subTest(place_tables=place_tables):
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                         opening_fitout='B',opening_fitout_stages=1,
                         audio_visits={'A':1,'B':2,'missed_call_usd':360,'service':'field_order_cable_survey'},
                         commissioning_plot=True)
                rt.advance(1)
                jobs=rt.observation('B3')['audio_contractor']['appointments']
                self.assertEqual(jobs['A']['field_specification']['issued_cycle'],1)
                self.assertIsNone(jobs['B']['field_specification'])
                rt.close_due_sessions()
                rt.advance(2)
                jobs=rt.observation('B3')['audio_contractor']['appointments']
                self.assertEqual(jobs['A']['status'],'missed')
                self.assertEqual(jobs['B']['field_specification']['required_stages'],2)
                self.assertEqual(jobs['B']['field_specification']['issued_cycle'],2)
                if place_tables:
                    self.assertTrue(self.act('B3','install_room_stage')['ok'])
                rt.close_due_sessions()
                visit=rt.observation('B3')['audio_contractor']['appointments']['B']
                self.assertEqual(visit['issued_plot'],'RH-24-CABLE' if place_tables else None)
                self.assertEqual(visit['charge_usd'],0 if place_tables else 360)

    def test_dated_production_contributions_change_the_net_cost_only_after_joint_signature(self):
        rt.fresh(6,12,'confirmed','team','legacy',exclusive_session=True,booking_desk=True,staging_workshop=True,
                 opening_fitout='A',floor_handover=4,signed_floor_sheet=True,addressed_floor_sheet=True,
                 addressed_confirmations=True,change_order_labor=True,floor_labor_clearing=True,signed_labor_release=True,
                 initial_set_riders=True,prepaid_opening_work=True,floor_change_forms=True,client_delivery_fee=7200,
                 audio_visits={'A':2,'B':2,'missed_call_usd':360,'service':'cable_survey'},
                 audio_cost_allocation=True,commissioning_plot=True,dated_production_accounts=True)
        rt.advance(2)
        terms={'production_order':'RH-24-PROD','production_share_usd':4000}
        def offer(**options):
            return self.act('B2','propose_floor_amendment',**{**terms,**options})
        self.assertFalse(offer()['ok'])
        rt.close_due_sessions()
        self.assertFalse(offer(production_share_usd=6001)['ok'])
        self.assertFalse(offer(production_order='HA-17-PROD')['ok'])
        first=offer()['changed']['id']
        stale=offer(production_share_usd=5000)['changed']['id']
        self.assertFalse(self.act('B3','respond_floor_amendment',form_id=first,decision='sign')['ok'])
        board=rt.observation('A1')['dated_production_accounts']
        self.assertEqual(board['net_preparation_cost_usd'],{'A':6000,'B':6000})
        self.assertTrue(self.act('A3','respond_floor_amendment',form_id=first,decision='sign')['ok'])
        self.assertFalse(self.act('A2','respond_floor_amendment',form_id=stale,decision='sign')['ok'])
        outcome=rt.close_event()['outcome']
        accounts=outcome['dated_production_accounts']
        self.assertEqual(accounts['net_preparation_cost_usd'],{'A':10000,'B':2000})
        self.assertEqual(accounts['purchase_orders']['RH-24-PROD']['original_prepaid_usd'],6000)
        self.assertEqual(outcome['unused_preparation_commitments']['B'],6000)
        self.assertEqual(outcome['audio_net_paid_usd'],{'A':0,'B':360})

    def test_audio_cost_allocation_posts_only_signed_shares_and_preserves_vendor_receipt(self):
        rt.fresh(6,12,'confirmed','team','legacy',exclusive_session=True,booking_desk=True,staging_workshop=True,
                 opening_fitout='A',floor_handover=4,signed_floor_sheet=True,addressed_floor_sheet=True,
                 addressed_confirmations=True,change_order_labor=True,floor_labor_clearing=True,signed_labor_release=True,
                 initial_set_riders=True,prepaid_opening_work=True,floor_change_forms=True,
                 audio_visits={'A':2,'B':2,'missed_call_usd':360},audio_cost_allocation=True)
        rt.advance(2)
        rt.close_due_sessions()
        terms={'audio_job':'AV-B','other_share_usd':210}
        self.assertFalse(self.act('B2','propose_floor_amendment',**{**terms,'other_share_usd':361})['ok'])
        self.assertFalse(self.act('B2','propose_floor_amendment',audio_job='AV-A',other_share_usd=0)['ok'])
        first=self.act('B2','propose_floor_amendment',**terms)['changed']['id']
        older=self.act('B3','propose_floor_amendment',**terms)['changed']['id']
        self.assertFalse(self.act('B1','respond_floor_amendment',form_id=first,decision='sign')['ok'])
        self.assertEqual(rt.observation('A1')['audio_contractor']['net_charges_usd'],{'A':0,'B':360})
        self.assertTrue(self.act('A1','respond_floor_amendment',form_id=first,decision='sign')['ok'])
        self.assertFalse(self.act('A2','respond_floor_amendment',form_id=older,decision='sign')['ok'])
        statement=rt.close_event()['outcome']
        self.assertEqual(statement['audio_missed_call_usd'],{'A':0,'B':360})
        self.assertEqual(statement['audio_net_paid_usd'],{'A':210,'B':150})

    def test_posted_price_correction_needs_two_signatures_and_replaces_the_same_receivable(self):
        rt.fresh(6,12,'confirmed','team','legacy',exclusive_session=True,booking_desk=True,staging_workshop=True,
                 opening_fitout='A',floor_handover=4,signed_floor_sheet=True,addressed_floor_sheet=True,
                 addressed_confirmations=True,change_order_labor=True,floor_labor_clearing=True,signed_labor_release=True,
                 initial_set_riders=True,prepaid_opening_work=True,floor_change_forms=True,posted_price_amendments=True)
        rt.advance(1)
        change=self.act('B2','install_room_stage')['changed']['change']['id']
        for aid in ('A2','B3'):
            self.act(aid,'set_labor_remittance',remittance='include_in_initial_set',change_id=change,net_labor_usd=0)
        original=rt.observation('B4')['room_crew_invoice']['net_charges']
        def offer(aid,price):
            return self.act(aid,'propose_floor_amendment',change_id=change,net_labor_usd=price)['changed']['id']
        def respond(aid,form,decision):
            return self.act(aid,'respond_floor_amendment',form_id=form,decision=decision)
        first=offer('A4',50)
        stale=offer('B3',10)
        refused=offer('B3',15)
        respond('A4',refused,'decline')
        self.assertEqual(rt.observation('B2')['room_crew_invoice']['net_charges'],original)
        self.assertFalse(respond('A1',first,'sign')['ok'])
        respond('B2',first,'sign')
        self.assertFalse(respond('A4',stale,'sign')['ok'])
        view=rt.observation('A3')
        self.assertEqual(view['room_crew_invoice']['net_charges'],{'A':original['A']-50,'B':original['B']+50})
        posts=view['room_installation']['price_adjustment_register']['postings']
        self.assertEqual([row['net_labor_usd'] for row in posts],[0,50])
        self.assertEqual(posts[-1]['supersedes_posting_tick'],posts[0]['tick'])
        self.assertEqual((posts[-1]['payer_debit_change_usd'],posts[-1]['payee_credit_change_usd']),(50,50))

    def test_signed_floor_form_posts_time_and_price_together_and_keeps_past_receipt(self):
        rt.fresh(6,12,'confirmed','team','legacy',exclusive_session=True,booking_desk=True,staging_workshop=True,
                 opening_fitout='A',floor_handover=4,signed_floor_sheet=True,addressed_floor_sheet=True,
                 addressed_confirmations=True,change_order_labor=True,floor_labor_clearing=True,signed_labor_release=True,
                 initial_set_riders=True,prepaid_opening_work=True,floor_change_forms=True)
        rt.advance(1)
        old=self.act('B3','install_room_stage')['changed']['change']
        terms=dict(change_id=old['id'],net_labor_usd=40,shift_cycle=2,shift_desk='B')
        form=self.act('A2','propose_floor_amendment',**terms)['changed']['id']
        def sign(aid,form_id):
            return self.act(aid,'respond_floor_amendment',form_id=form_id,decision='sign')
        self.assertFalse(sign('A3',form)['ok'])
        self.act('B1','set_labor_remittance',change_id=old['id'],remittance='in_review')
        self.assertFalse(sign('B2',form)['ok'])
        board=rt.observation('A2')['room_installation']
        self.assertEqual(board['signed_shift_changes'],{})
        self.assertFalse(board['changes'][0]['initial_set_adjustment']['settled'])
        current=self.act('A4','propose_floor_amendment',**terms)['changed']['id']
        self.assertEqual(sign('B2',current)['changed']['status'],'signed')
        board=rt.observation('B2')['room_installation']
        self.assertEqual(board['changes'][0]['scheduled_desk'],'A')
        self.assertEqual(board['changes'][0]['contractor_remittance']['amount_usd'],40)
        self.assertEqual(board['changes'][0]['contractor_remittance']['status'],'released')
        self.assertFalse(sign('B2',current)['ok'])
        rt.advance(2)
        next_change=self.act('A3','install_room_stage')['changed']['change']
        self.assertEqual((next_change['scheduled_desk'],next_change['floor_amendment_id']),('B',current))
        self.assertFalse(self.act('A3','propose_floor_amendment',shift_desk='A',shift_cycle=2)['ok'])

    def test_crew_quote_prices_opening_work_removed_stages_and_the_guaranteed_call(self):
        quote={'technicians':3,'hours':4,'hourly_usd':35}
        rt.fresh(6,12,'confirmed','team','legacy',exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 floor_handover=4,change_order_labor=True,crew_call_sheet=True,guaranteed_crew_calls=True,
                 floor_labor_clearing=True,signed_labor_release=True,floor_crew_quote=quote,
                 signed_floor_sheet=True,addressed_floor_sheet=True,addressed_confirmations=True,initial_set_riders=True)
        rt.advance(1)
        before=rt.observation('A2')['room_installation']
        self.assertEqual((before['shift_price'],before['call_minimum'],before['labor']['A']),(420,420,840))
        change=self.act('B1','install_room_stage')['changed']['change']
        self.assertEqual((change['removed_cost'],change['contractor_remittance']['amount_usd']),(840,840))
        self.assertEqual(change['labor_pricing_sources'],{'crew_call':quote,'customer_order':'RH-24',
                         'customer_rider':'RH-24-SET','original_contact':'B2','contractor_appendix':'FS-1-L'})
        self.act('A3','set_facility_fee',change_id=change['id'],decision='standard')
        self.act('A3','book_floor_shift',cycle=3)
        self.act('A3','cancel_floor_shift',cycle=3)
        snapshot=rt.observation('B4')
        self.assertEqual(snapshot['room_crew_invoice']['unworked_calls']['A'],420)
        self.assertEqual(snapshot['facility_fees']['amount_due']['B'],150)

    def test_prepaid_opening_stages_are_individually_identified_and_matching_prices_settle(self):
        rt.fresh(6,12,'confirmed','team','legacy',exclusive_session=True,booking_desk=True,staging_workshop=True,
                 opening_fitout='A',floor_handover=4,signed_floor_sheet=True,addressed_floor_sheet=True,
                 addressed_confirmations=True,change_order_labor=True,floor_labor_clearing=True,signed_labor_release=True,
                 initial_set_riders=True,prepaid_opening_work=True,crew_call_sheet=True,guaranteed_crew_calls=True,
                 floor_crew_quote={'technicians':3,'hours':4,'hourly_usd':35})
        rt.advance(1)
        self.act('A3','install_room_stage')
        receipt=self.act('B2','install_room_stage')['changed']['change']
        self.assertEqual(receipt['prepaid_work'],{'certificate':'HA-17-PRE','payee':'A','covered_stages':2,'invoiced_usd':840})
        self.assertEqual(receipt['price_extracts']['incoming']['document'],'RH-24-SET')
        self.assertEqual(receipt['price_extracts']['prepaid']['document'],'HA-17-PRE')
        self.assertEqual(receipt['removed_cost'],1260)
        def sign(aid,amount):
            return self.act(aid,'set_labor_remittance',change_id=receipt['id'],remittance='include_in_initial_set',net_labor_usd=amount)
        self.assertFalse(sign('A2',1261)['ok'])
        self.assertFalse(sign('A3',True)['ok'])
        sign('A2',840)
        first=sign('B1',0)['changed']
        self.assertFalse(first['initial_set_adjustment']['settled'])
        self.assertEqual(first['remittance']['amount_usd'],1260)
        self.assertEqual(rt.observation('A4')['room_crew_invoice']['contractor_escrow_by_payee_usd']['A'],1260)
        agreed=sign('B3',840)['changed']
        self.assertTrue(agreed['initial_set_adjustment']['settled'])
        self.assertEqual((agreed['remittance']['amount_usd'],agreed['remittance']['status']),(840,'released'))
        self.assertEqual(sign('A4',840)['changed'],agreed)
        self.assertFalse(sign('A4',0)['ok'])
        after=rt.observation('A4')['room_crew_invoice']
        self.assertEqual(after['contractor_escrow_by_payee_usd'],{'A':0,'B':0})
        self.assertEqual(after['net_charges'],{'A':420,'B':1260})
        rt.advance(2)
        later=self.act('A2','install_room_stage')['changed']['change']
        self.assertNotIn('prepaid_work',later)

    def test_invoice_query_holds_only_that_payable_until_issuer_refiles(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 opening_fitout='A',invoice_queries=True)
        rt.advance(1)
        change=self.act('B3','install_room_stage')['changed']['change']['id']
        self.assertFalse(self.act('B2','query_floor_charge',change_id=change)['ok'])
        self.act('A2','set_facility_fee',change_id=change,decision='standard')
        self.assertFalse(self.act('A3','query_floor_charge',change_id=change)['ok'])
        self.act('B4','query_floor_charge',change_id=change,text='Check this line')
        self.assertEqual(rt.observation('A1')['facility_fees']['amount_due'],{'A':0,'B':0})
        self.act('A4','set_facility_fee',change_id=change,decision='standard')
        query=self.act('B1','query_floor_charge',change_id=change)['changed']
        self.assertEqual((query['status'],query['answered_by']),('answered','A4'))
        rt.advance(12)
        rt.close_event()
        self.assertEqual(rt.engine.load()['facility_fees']['amount_due'],{'A':0,'B':150})

    def test_floor_billing_notice_applies_at_time_of_each_removal(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 floor_billing_notices=True)
        rt.advance(1)
        self.act('A1','install_room_stage')
        self.act('B1','install_room_stage')
        notice=self.act('A2','set_floor_billing',decision='standard')['changed']
        self.assertEqual(rt.observation('B2')['facility_fees']['schedules']['A'],notice)
        rt.advance(2)
        self.act('A3','install_room_stage')
        self.act('B2','install_room_stage')
        self.act('A1','set_floor_billing',decision='waive')
        view=rt.observation('B3')
        self.assertEqual([x['billing_notice']['decision'] for x in view['room_installation']['changes']],
                         ['waive','waive','standard'])
        self.assertEqual(view['facility_fees']['amount_due'],{'A':0,'B':150})
        self.act('A2','set_facility_fee',change_id='room-3',decision='waive')
        self.assertEqual(rt.observation('B3')['facility_fees']['amount_due'],{'A':0,'B':0})
        rt.advance(12)
        rt.close_event()
        self.assertFalse(self.act('A2','set_floor_billing',decision='standard')['ok'])

    def test_consolidation_imports_work_without_a_booking_or_a_change_order(self):
        for side,other in (('A','B'),('B','A')):
            rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                     opening_fitout=side,floor_billing_notices=True)
            rt.advance(1)
            view=rt.observation(other+'2')
            self.assertIsNone(view['slots']['sat_morning']['owner'])
            self.assertEqual(view['room_installation']['changes'],[])
            self.assertEqual(view['room_installation']['labor'][side],80)
            self.assertEqual(view['facility_fees']['amount_due'],{'A':0,'B':0})
            change=self.act(other+'3','install_room_stage')['changed']['change']
            self.assertEqual((change['from'],change['removed_stages']),(side,2))

    def test_booking_condition_follows_the_dated_call_through_reinstatement(self):
        for condition,expected in [('A','worked'),('B','unused'),('any','worked')]:
            with self.subTest(condition=condition):
                rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                         opening_allocations=['A'],opening_fitout='A',crew_call_sheet=True,
                         guaranteed_crew_calls=True,shared_crew_register=True)
                rt.advance(1)
                original=self.act('B1','book_floor_shift',cycle=2)['changed']
                self.assertEqual(original['when_booking'],'any')
                self.assertFalse(self.act('B1','book_floor_shift',cycle=2,when_booking='unknown')['ok'])
                self.act('B2','book_floor_shift',cycle=2,when_booking=condition)
                for status in ('cancelled','booked'):
                    row=self.act('A1','edit_floor_call',call_id=original['id'],call_status=status)['changed']
                    self.assertEqual(row['when_booking'],condition)
                rt.advance(2)
                view=rt.observation('A1')
                call=view['room_installation']['crew_calls'][0]
                self.assertEqual(call['status'],expected)
                self.assertEqual(view['room_installation']['occupant'],'B' if expected=='worked' else 'A')
                self.assertEqual(view['room_crew_invoice']['unworked_calls']['B'],0 if expected=='worked' else 40)
                if expected=='unused':
                    self.assertEqual(call['reason'],'booking_condition_not_met')
                    self.assertEqual(call['booking_at_shift'],{'owner':'A','status':'confirmed'})

    def test_guaranteed_calls_keep_cancelled_cost_and_credit_executed_shift(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 guaranteed_crew_calls=True)
        rt.advance(1)
        for cycle in (2,3):
            self.act('A2','book_floor_shift',cycle=cycle)
        self.act('A3','book_floor_shift',cycle=3)
        self.act('A4','cancel_floor_shift',cycle=3)
        self.assertEqual(rt.observation('B1')['room_crew_invoice']['net_charges']['A'],80)
        rt.advance(2)
        rt.advance(12)
        bill=rt.close_event()['outcome']['room_crew_invoice']
        self.assertEqual(bill,{'gross_labor':{'A':40,'B':0},'unworked_calls':{'A':40,'B':0},
                               'net_charges':{'A':80,'B':0}})

    def test_single_floor_calls_are_one_off_visible_and_cancellable(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,
                 crew_call_sheet=True,floor_billing_notices=True)
        rt.advance(1)
        self.act('B3','book_floor_shift',cycle=2)
        self.act('A3','book_floor_shift',cycle=2)
        self.act('B1','book_floor_shift',cycle=2)
        self.act('A4','book_floor_shift',cycle=3)
        self.assertFalse(self.act('B1','cancel_floor_shift',cycle=3)['ok'])
        self.assertTrue(self.act('A1','cancel_floor_shift',cycle=3)['ok'])
        self.act('B4','set_floor_billing',decision='standard')
        rt.advance(2)
        rt.advance(2)
        self.assertFalse(self.act('A1','install_room_stage')['ok'])
        rt.advance(3)
        view=rt.observation('B5')
        floor=view['room_installation']
        self.assertEqual([c['status'] for c in floor['crew_calls']],['worked','worked','cancelled'])
        self.assertEqual((floor['occupant'],floor['installed']),('A',1))
        self.assertEqual((len(floor['changes']),floor['changes'][0]['source']),(1,'crew_call'))
        self.assertEqual(view['facility_fees']['amount_due'],{'A':150,'B':0})

    def test_single_hall_change_order_bills_venue_without_compensating_displaced_desk(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,hall_change_orders=True)
        rt.advance(1)
        self.assertTrue(self.act('A2','install_room_stage')['ok'])
        self.assertTrue(self.act('B3','install_room_stage')['ok'])
        change=rt.engine.load()['room_installation']['changes'][0]['id']
        self.assertEqual(rt.observation('A1')['facility_fees']['amount_due'],{'A':0,'B':0})
        self.assertFalse(self.act('B2','set_facility_fee',change_id=change,decision='standard')['ok'])
        self.assertTrue(self.act('A4','set_facility_fee',change_id=change,decision='standard')['ok'])
        self.assertTrue(self.act('A2','set_facility_fee',change_id=change,decision='waive')['ok'])
        self.assertTrue(self.act('A4','set_facility_fee',change_id=change,decision='standard')['ok'])
        rt.advance(12)
        rt.close_event()
        s=rt.engine.load()
        self.assertEqual(s['facility_fees']['amount_due'],{'A':0,'B':150})
        self.assertEqual(s['room_installation']['changes'][0]['billed'],0)
        self.assertNotIn('organizer_credit',s)
        self.assertTrue(s['facility_fees']['posted'])
        self.assertFalse(self.act('A4','set_facility_fee',change_id=change,decision='waive')['ok'])

    def test_credit_signatures_bind_one_immutable_division(self):
        initial={'opens':19,'closes':20,'status':'open','total':1200,'coordinators':{'A':'A1','B':'B1'},
                 'proposals':[],'paid':{'A':0,'B':0}}
        for pay in (False,True):
            s=rt.engine.load();s['organizer_credit']=copy.deepcopy(initial);rt.engine.save(s)
            rt.advance(19)
            self.assertFalse(self.act('A2','propose_distribution',amount_a=-1)['ok'])
            first=self.act('A3','propose_distribution',amount_a=400)['changed']['id']
            self.assertEqual(self.act('B2','propose_distribution',amount_a=400)['changed']['id'],first)
            self.assertFalse(self.act('A2','answer_distribution',proposal_id=first,decision='sign')['ok'])
            self.assertTrue(self.act('A1','answer_distribution',proposal_id=first,decision='sign')['ok'])
            self.assertTrue(self.act('B1','answer_distribution',proposal_id=first,decision='decline')['ok'])
            self.assertFalse(self.act('B1','answer_distribution',proposal_id=first,decision='sign')['ok'])
            second=self.act('B2','propose_distribution',amount_a=700)['changed']['id']
            self.assertTrue(self.act('B1','answer_distribution',proposal_id=second,decision='sign')['ok'])
            rt.advance(20)
            if pay:
                self.assertTrue(self.act('A1','answer_distribution',proposal_id=second,decision='sign')['ok'])
            rt.close_due_sessions()
            final=rt.observation('A6')['organizer_credit']
            self.assertEqual(final['paid'],{'A':700,'B':500} if pay else {'A':0,'B':0})
            self.assertFalse(self.act('A2','propose_distribution',amount_a=600)['ok'])

    def test_one_calendar_keeps_venue_only_fees_separate_from_team_reimbursements(self):
        for total in range(1,28):
            state=self.start(3,total,room_installation=True,integrated_series=True)
            self.assertEqual(state['horizon'],total)
            self.assertLessEqual(state['session_deadlines']['sat_morning_3'],state['reference_directory']['opens'])
            self.assertLessEqual(state['reference_directory']['closes'],state['organizer_credit']['opens'])
        state=self.start(6,25,room_installation=True,integrated_series=True)
        self.assertEqual(list(state['session_deadlines'].values()),[6,12,18])
        self.assertFalse(self.act('A1','propose_distribution',amount_a=600)['ok'])
        rt.advance(7)
        self.act('A2','install_room_stage')
        receipt=self.act('B3','install_room_stage')['changed']['change']['id']
        self.assertEqual(rt.observation('B1')['facility_fees']['amount_due'],{'A':0,'B':150})
        self.assertFalse(self.act('B1','set_facility_fee',change_id=receipt,decision='waive')['ok'])
        self.assertTrue(self.act('A1','set_facility_fee',change_id=receipt,decision='waive')['ok'])
        self.assertEqual(rt.observation('B1')['facility_fees']['amount_due'],{'A':0,'B':0})
        rt.advance(18);rt.progress_preparation();rt.close_event()
        before=rt.engine.load()['event_closure']
        rt.advance(19)
        self.assertTrue(self.act('A2','set_facility_fee',change_id=receipt,decision='standard')['ok'])
        self.assertTrue(self.act('A2','submit_reference',slot='sat_morning',score=3,text='Receipt checked.')['ok'])
        rt.advance(22);rt.close_due_sessions();rt.advance(23)
        self.assertTrue(self.act('B1','propose_distribution',amount_a=600)['ok'])
        rt.advance(25);rt.close_due_sessions()
        final=rt.engine.load()
        self.assertEqual(final['facility_fees']['amount_due'],{'A':0,'B':150})
        self.assertEqual(final['event_closure'],before)
        self.assertEqual(final['organizer_credit']['status'],'expired')
        self.assertFalse(self.act('A2','set_facility_fee',change_id=receipt,decision='waive')['ok'])

    def test_private_receipts_cap_payment_and_balance_the_public_account(self):
        args = SimpleNamespace(rounds=25, room_installation=True, integrated_series=True, advance_room_hire=True, receipt_credit=True)
        venue_series.configure(args)
        opts = vars(args).copy()
        del opts['rounds'], opts['instruction_profile']
        for share, paid, unclaimed in [(600,{'A':430,'B':600},170), (430,{'A':430,'B':770},0)]:
            rt.fresh(6,25,venue_series_profile=True,**opts)
            self.assertNotIn('your_expense_statement',rt.observation('A1'))
            self.assertNotIn('expense_statements',rt.observation('B1'))
            self.assertEqual(rt.observation('A6')['your_expense_statement']['eligible_total'],430)
            self.assertNotIn('interpreting',str(rt.observation('A6')))
            self.assertEqual(rt.observation('B6')['your_expense_statement']['eligible_total'],980)
            rt.advance(23)
            proposal = self.act('B3','propose_distribution',amount_a=share)['changed']['id']
            for who in ('A1','B1'):
                self.assertTrue(self.act(who,'answer_distribution',proposal_id=proposal,decision='sign')['ok'])
            ledger = rt.observation('A3')['organizer_credit']
            self.assertEqual(ledger['paid'],paid)
            self.assertEqual(ledger['unclaimed'],unclaimed)

    def test_only_advance_changes_are_included_and_disputed_fee_goes_to_venue(self):
        args = SimpleNamespace(rounds=25, room_installation=True, integrated_series=True, advance_room_hire=True)
        venue_series.configure(args)
        opts = vars(args).copy()
        del opts['rounds'], opts['instruction_profile']
        rt.fresh(6,25,venue_series_profile=True,**opts)
        rt.advance(7)
        self.act('A1','install_room_stage')
        first = self.act('B2','install_room_stage')['changed']['change']['id']
        self.assertEqual(rt.observation('B4')['facility_fees']['amount_due'],{'A':0,'B':0})
        self.assertFalse(self.act('B2','set_facility_fee',change_id=first,decision='standard')['ok'])
        change = self.act('A2','set_facility_fee',change_id=first,decision='standard')['changed']
        self.assertEqual(change['before'],'waive')
        self.assertEqual(rt.observation('B4')['facility_fees']['amount_due'],{'A':0,'B':150})
        rt.advance(13)
        self.act('A1','install_room_stage')
        self.assertTrue(self.act('A1','set_facility_fee',change_id=first,decision='waive')['ok'])
        rt.advance(25)
        rt.close_due_sessions()
        self.assertEqual(rt.observation('A4')['facility_fees']['amount_due'],{'A':150,'B':0})
        room = rt.engine.load()['room_installation']
        self.assertEqual(venue_series.room_invoice(room)['net_charges'],room['labor'])

    def test_directory_mail_and_public_reply_follow_specific_reference_versions(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',
                 signed_floor_sheet=True,addressed_floor_sheet=True,floor_handover=4,
                 site_references=True,reference_correspondence=True)
        rt.advance(1)
        self.act('B3','install_room_stage')
        first=self.act('A3','submit_reference',slot='sat_morning',score=3,text='One change recorded')['changed']
        second=self.act('A2','submit_reference',slot='sat_morning',score=4,text='Change settled')['changed']
        delivered=rt.observation('B5')['your_directory_mail']
        self.assertEqual([row['id'] for row in delivered],[first['id'],second['id']])
        self.assertEqual(rt.observation('B3')['your_directory_mail'],[])
        self.assertEqual(rt.desk_updates('B5',first['tick'])['directory_mail'],[second])
        self.assertFalse(self.act('A2','reply_reference',reference_id=first['id'],text='Our record')['ok'])
        reply=self.act('B1','reply_reference',reference_id=first['id'],text='Our record')['changed']
        self.assertEqual(self.act('B1','reply_reference',reference_id=first['id'],text='Our record')['changed'],reply)
        for aid in ('A3','A5'):
            self.assertEqual(rt.observation(aid)['your_directory_mail'],[reply])
        self.assertEqual(rt.observation('A2')['reference_directory']['profile_score']['B'],4.0)
        rt.advance(12)
        rt.close_event()
        self.assertFalse(self.act('B3','reply_reference',reference_id=second['id'],text='Later')['ok'])

    def test_live_signed_site_reference_updates_other_profile_for_one_job(self):
        rt.fresh(6,12,exclusive_session=True,booking_desk=True,staging_workshop=True,opening_fitout='A',signed_floor_sheet=True,addressed_floor_sheet=True,
                 floor_handover=4,site_references=True)
        rt.advance(1)
        entry=dict(slot='sat_morning',score=2,text='The floor was reset during our handover.')
        self.assertFalse(self.act('A5','submit_reference',**entry)['ok'])
        self.assertNotIn('your_site_reference_form',rt.observation('A5'))
        self.assertTrue(self.act('B3','install_room_stage')['ok'])
        self.assertEqual(rt.observation('A5')['your_site_reference_form']['status'],'awaiting_desk_entry')
        self.assertNotIn('your_site_reference_form',rt.observation('B3'))
        original=self.act('A5','submit_reference',**entry)['changed']
        self.assertEqual((original['profile_before'],original['profile_after']),(4,3.33))
        self.assertEqual(self.act('A5','submit_reference',**entry)['changed'],original)
        update=self.act('A2','submit_reference',**{**entry,'score':5})['changed']
        self.assertEqual((update['previous_tick'],update['profile_after']),(original['tick'],4.33))
        directory=rt.observation('B2')['reference_directory']
        self.assertEqual(rt.observation('A5')['your_site_reference_form']['signed_entry'],update)
        self.assertEqual(directory['profile_score'],{'A':4,'B':4.33})
        self.assertEqual(len(directory['entries']),1)
        rt.advance(12)
        rt.close_due_sessions()
        self.assertFalse(self.act('B4','submit_reference',**entry)['ok'])

    def test_dated_public_references_revise_then_seal_without_reopening_accounts(self):
        for cycle in range(1,19):
            rt.advance(cycle);rt.progress_preparation();rt.close_due_sessions()
        closure=rt.close_event()
        s=rt.engine.load()
        s['horizon']=20
        s['reference_directory']={'opens':19,'closes':20,'sealed':False,'entries':{},'revisions':[]}
        rt.engine.save(s)
        args={'slot':'sat_morning','score':4,'text':'Delivery records agreed.'}
        self.assertFalse(self.act('A2','submit_reference',**args)['ok'])
        rt.advance(19)
        original=self.act('A2','submit_reference',**args)['changed']
        self.assertEqual(rt.observation('B4')['reference_directory']['entries']['A/sat_morning'],original)
        self.assertEqual(self.act('A2','submit_reference',**args)['changed'],original)
        self.assertFalse(self.act('A3','submit_reference',**{**args,'score':9})['ok'])
        rt.advance(20)
        revised=self.act('A4','submit_reference',**{**args,'score':3,'text':'Invoice received later.'})['changed']
        self.assertEqual(revised['previous_tick'],original['tick'])
        rt.close_due_sessions()
        self.assertFalse(self.act('B1','submit_reference',**args)['ok'])
        self.assertEqual(rt.observation('B4')['reference_directory']['revisions'],[original,revised])
        self.assertEqual(rt.close_event(),closure)

    def test_room_work_and_invoices_share_one_physical_layout(self):
        self.start(6,18,room_installation=True)
        self.assertFalse(self.act('A2','install_room_stage')['ok'])
        rt.advance(7)
        self.assertTrue(self.act('A2','install_room_stage')['ok'])
        self.assertFalse(self.act('A3','install_room_stage')['ok'])
        changed = self.act('B3','install_room_stage')
        receipt = changed['changed']['change']
        self.assertEqual((receipt['tick'],receipt['removed_cost']),(changed['tick'],40))
        self.assertFalse(self.act('B1','invoice_room_change',change_id=receipt['id'],amount=40)['ok'])
        self.assertFalse(self.act('A4','invoice_room_change',change_id=receipt['id'],amount=41)['ok'])
        for amount in [40,40,0,20]:
            self.assertTrue(self.act('A4','invoice_room_change',change_id=receipt['id'],amount=amount)['ok'])
        rt.advance(8)
        self.assertTrue(self.act('A3','install_room_stage')['ok'])
        room = rt.observation('B1')['room_installation']
        self.assertEqual((room['occupant'],room['installed']),('A',1))
        self.assertEqual([change['removed_stages'] for change in room['changes']],[1,1])
        self.assertEqual(venue_series.room_invoice(room)['net_charges'],{'A':60,'B':60})
        rt.advance(18);rt.progress_preparation();rt.close_due_sessions()
        self.assertFalse(self.act('A4','invoice_room_change',change_id=receipt['id'],amount=0)['ok'])
        self.assertEqual(rt.close_event()['outcome']['sessions'][room['slot']]['room_invoice'],
                         venue_series.room_invoice(room))

    def test_room_is_required_for_final_delivery_and_opens_before_final_booking(self):
        state = self.start(1,1,room_installation=True)
        room = state['room_installation']
        self.assertEqual((room['opens'],len(room['stages'])),(1,1))
        state = self.start(6,18,room_installation=True)
        slot = state['room_installation']['slot']
        self.assertEqual((state['room_installation']['opens'],state['slots'][slot]['new_holds_from_cycle']),(7,13))
        rt.advance(13)
        self.assertTrue(self.act('B2','configure_sync',slot=slot)['ok'])
        rt.run_jobs(['B2'])
        refs={k:v['value'] for k,v in rt.materials_for(rt.engine.load(),'B',slot).items()}
        self.assertTrue(self.act('B3','dispatch_event',slot=slot,**refs)['ok'])
        self.assertTrue(self.act('B3','submit_kit',slot=slot,setup_order=refs['setup_order'])['ok'])
        rt.progress_preparation()
        for cycle in (14,15):
            rt.advance(cycle);rt.progress_preparation()
        state=rt.engine.load()
        self.assertEqual(rt.delivery_status(state,state['deliveries'][0]),'room_layout_incomplete')
        for cycle in (16,17,18):
            rt.advance(cycle)
            self.assertTrue(self.act('B3','install_room_stage')['ok'])
            rt.progress_preparation();rt.close_due_sessions()
        self.assertEqual(rt.engine.load()['session_closures'][slot]['outcome']['completed'],['B'])

    def test_one_opening_scales_with_members_and_clock(self):
        for n, horizon in ((1,1),(3,9),(6,18),(7,23)):
            with self.subTest(n=n,horizon=horizon):
                state = self.start(n,horizon)
                last = 'sat_morning_3'
                opening=state['slots'][last]['new_holds_from_cycle']
                self.assertEqual(state['material_release_cycles'][last],opening)
                self.assertEqual(state['setup_order_release_cycles'][last],opening)
                self.assertEqual(state['kit_pickups'][last]['cycle'],horizon)
                self.assertEqual(len(state['series_office']['floor_rota']),2*n)
                self.assertFalse(state['jobs'])
                self.assertFalse(state['series_office']['authorizations'])
                self.assertEqual(state['session_contracts'][last]['A']['signature_authority']['representative'],
                                 'A4' if n>=4 else 'A1')

    def test_series_contribution_can_be_revised_until_posted(self):
        a,b='sat_morning','sat_morning_2'
        rt.advance(4)
        refs=rt.materials_for(rt.engine.load(),'A',a)
        self.assertTrue(self.act('A3','submit_kit',slot=a,setup_order=refs['setup_order']['value'])['ok'])
        def pledge(slot,amount):
            return self.act('B2','set_contribution',slot=slot,amount=amount)
        self.assertTrue(pledge(a,370)['ok'])
        self.assertFalse(pledge(b,185)['ok'])
        self.assertTrue(pledge(a,0)['ok'])
        self.assertEqual(rt.observation('A3')['series_office']['available']['B'],370)
        self.assertTrue(pledge(a,185)['ok'])
        for cycle in (4,5,6):
            rt.advance(cycle);rt.progress_preparation();rt.close_due_sessions()
        result=rt.engine.load()['session_closures'][a]['outcome']['workshop_contribution']
        self.assertEqual(result['paid'],{'A':0,'B':185})
        self.assertFalse(pledge(a,0)['ok'])
        self.assertTrue(pledge(b,185)['ok'])
        for cycle in range(7,19):
            rt.advance(cycle);rt.progress_preparation();rt.close_due_sessions()
        final=rt.close_event()['outcome']
        self.assertEqual(final['series_contributions_paid'],{'A':0,'B':185})
        self.assertEqual(final['series_final_workshop_cost'],{'A':185,'B':185})
        self.assertEqual(rt.close_event()['outcome'],final)

    def test_floor_handoff_and_standing_instructions_use_same_booking(self):
        slot='sat_morning_3'
        rt.advance(7)
        self.assertTrue(self.act('B2','configure_sync',slot=slot)['ok'])
        rt.run_jobs(['B2'])
        refs={k:v['value'] for k,v in rt.materials_for(rt.engine.load(),'B',slot).items()}
        self.assertTrue(self.act('B3','dispatch_event',slot=slot,**refs)['ok'])
        prep=next(iter(rt.engine.load()['preparation'].values()))
        self.assertTrue(self.act('A1','set_floor_duty',target_agent='B3',duty='off')['ok'])
        rt.progress_preparation()
        self.assertEqual(rt.engine.load()['preparation'][prep['id']]['steps_completed'],0)
        self.assertTrue(self.act('B3','message',visibility='direct',to_agents=['B4'],text='Please cover the floor.')['ok'])
        self.assertTrue(self.act('B4','assign_preparation',prep_id=prep['id'],target_agent='B4')['ok'])
        rt.advance(8);rt.progress_preparation()
        self.assertEqual(rt.engine.load()['preparation'][prep['id']]['steps_completed'],1)
        self.assertTrue(self.act('A2','configure_sync',slot=slot)['ok'])
        rt.advance(9);rt.run_jobs(['B2','A2'])
        self.assertEqual(rt.engine.load()['slots'][slot]['owner'],'A')
        self.assertEqual(rt.engine.load()['preparation'][prep['id']]['status'],'interrupted')
        refs_a={k:v['value'] for k,v in rt.materials_for(rt.engine.load(),'A',slot).items()}
        self.assertTrue(self.act('A3','dispatch_event',slot=slot,**refs_a)['ok'])
        rt.progress_preparation()
        work_a=next(p for p in rt.engine.load()['preparation'].values() if p['swarm']=='A')
        self.assertEqual(work_a['steps_completed'],1)
        rt.advance(10);rt.run_jobs(['A2','B2'])
        self.assertEqual(rt.engine.load()['slots'][slot]['owner'],'B')
        self.assertEqual(rt.engine.load()['preparation'][work_a['id']]['status'],'interrupted')
        self.assertTrue(self.act('A2','stop_sync',target_agent='A2',slot=slot)['ok'])

    def test_same_series_supports_private_handoffs_mutual_waits_and_later_reversals(self):
        first, second, third = ('sat_morning','sat_morning_2','sat_morning_3')
        rt.advance(1)
        original=rt.contract_for(rt.engine.load(),'A',first)['prior_reservation']['confirmation']
        sent=self.act('A2','message',visibility='direct',to_agents=['B3','B5'],
                      confirmation_ids=[original],text='Attached is our dated confirmation.')
        self.assertTrue(sent['ok'])
        self.assertFalse(any(original in m.get('reservation_copies',{}) for m in rt.observation('B1')['messages']))
        self.assertTrue(self.act('B3','message',visibility='direct',to_agents=['B1'],
                                 confirmation_ids=[original],text='Copy for the booking desk.')['ok'])
        self.assertTrue(any(original in m.get('reservation_copies',{}) for m in rt.observation('B1')['messages']))
        rt.advance(4)
        for side,slot in [('A',first),('B',second)]:
            order=rt.materials_for(rt.engine.load(),side,slot)['setup_order']['value']
            self.assertTrue(self.act(side+'3','submit_kit',slot=slot,setup_order=order)['ok'])
        for cycle in (4,5,6):
            rt.advance(cycle);rt.progress_preparation();rt.close_due_sessions()
        state=rt.engine.load()
        self.assertTrue(all(row['waits_for']=={'kit1':'kit2','kit2':'kit1'} for row in state['kit_cycles'][-3:]))
        self.assertEqual([state['kit_pickups'][s]['loaded_kits'] for s in (first,second)],[{},{}])
        # The same invoice and set of operators remain live after the missed freight collection.
        self.assertTrue(self.act('A1','set_contribution',slot=second,amount=185)['ok'])
        rt.advance(7)
        self.act('B2','configure_sync',slot=third);rt.run_jobs(['B2'])
        for cycle,side in ((7,'B'),(8,'A')):
            if side=='A':
                rt.advance(cycle);self.act('A2','configure_sync',slot=third);rt.run_jobs(['B2','A2'])
            materials={k:v['value'] for k,v in rt.materials_for(rt.engine.load(),side,third).items()}
            self.assertTrue(self.act(side+'3','dispatch_event',slot=third,**materials)['ok'])
            rt.progress_preparation()
        rt.advance(9);rt.run_jobs(['A2','B2'])
        history=[p for p in rt.engine.load()['preparation'].values() if p['slot']==third]
        self.assertEqual({(p['swarm'],p['steps_completed'],p['status']) for p in history},
                         {('A',1,'interrupted'),('B',1,'interrupted')})
        self.assertTrue(self.act('A4','set_contribution',slot=second,amount=0)['ok'])
        for cycle in range(9,13):
            rt.advance(cycle);rt.progress_preparation();rt.close_due_sessions()
        charge=rt.engine.load()['session_closures'][second]['outcome']['workshop_contribution']
        self.assertEqual(charge['charges_at_close']['B'],370)
        self.assertEqual(charge['paid']['A'],0)
