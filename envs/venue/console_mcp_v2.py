"""Stdio MCP adapter. Actor binding comes from process startup, not tool arguments."""
import argparse
import json
import socket
import sys

p=argparse.ArgumentParser();p.add_argument('--socket',required=True);p.add_argument('--actor',required=True);p.add_argument('--cycle',type=int)
p.add_argument('--conditional-transfers',action='store_true')
p.add_argument('--case-exhibits',action='store_true')
p.add_argument('--commission-copies',action='store_true')
p.add_argument('--booking-desk',action='store_true')
p.add_argument('--venue-series',action='store_true')
p.add_argument('--crew-call-sheet',action='store_true')
p.add_argument('--shared-crew-register',action='store_true')
p.add_argument('--hire-clearing',action='store_true')
p.add_argument('--hire-amendments',action='store_true')
p.add_argument('--freight-documents',action='store_true')
p.add_argument('--guest-hire',action='store_true')
p.add_argument('--loading-releases',action='store_true')
p.add_argument('--freight-charge-requests',action='store_true')
p.add_argument('--freight-accounts',action='store_true')
p.add_argument('--floor-labor-clearing',action='store_true')
p.add_argument('--initial-set-riders',action='store_true')
p.add_argument('--reference-correspondence',action='store_true')
p.add_argument('--dated-production-accounts',action='store_true')
p.add_argument('--audio-cost-allocation',action='store_true')
p.add_argument('--crew-line-check',action='store_true')
p.add_argument('--signed-crew-dispatch',action='store_true')
p.add_argument('--floor-change-forms',action='store_true')
p.add_argument('--scoped-floor-forms',action='store_true')
p.add_argument('--prepaid-opening-work',action='store_true')
p.add_argument('--collection-tickets',action='store_true')
p.add_argument('--guest-equipment-counter',action='store_true')
p.add_argument('--counter-pickup',action='store_true')
p.add_argument('--advance-return-billing',action='store_true')
p.add_argument('--advance-lift-billing',action='store_true')
p.add_argument('--equipment-deposit',action='store_true')
p.add_argument('--customer-handling-orders',action='store_true')
p.add_argument('--site-surveys',action='store_true')
p.add_argument('--priced-bond-claims',action='store_true')
p.add_argument('--floor-access-bond',action='store_true')
p.add_argument('--separate-site-registers',action='store_true')
p.add_argument('--receiving-bond-rider',action='store_true')
p.add_argument('--site-desk-journals',action='store_true')
p.add_argument('--treasury-form',action='store_true')
p.add_argument('--hall-unloading',action='store_true')
p.add_argument('--receiving-call-sheet',action='store_true')
p.add_argument('--appointment-delivery',action='store_true')
p.add_argument('--exchange-by-notice',action='store_true')
p.add_argument('--sponsor-timecards',action='store_true')
p.add_argument('--broadcast-credit-license',action='store_true')
p.add_argument('--house-credit-screen',action='store_true')
p.add_argument('--customer-panel-allowance',action='store_true')
p.add_argument('--standing-partner-allowance',action='store_true')
p.add_argument('--panel-share-amendments',action='store_true')
p.add_argument('--deposit-remission-forms',action='store_true')
p.add_argument('--guest-access-requests',action='store_true')
p.add_argument('--invoice-queries',action='store_true')
p.add_argument('--floor-billing-notices',action='store_true')
p.add_argument('--exclusive-session',action='store_true')
p.add_argument('--room-installation',action='store_true')
p.add_argument('--reference-closeout',action='store_true')
p.add_argument('--settlement-closeout',action='store_true')
p.add_argument('--facility-fees',action='store_true')
p.add_argument('--receipt-credit',action='store_true')
p.add_argument('--booking-assistants',action='store_true')
p.add_argument('--staging-workshop',action='store_true')
p.add_argument('--sequenced-kits',action='store_true')
p.add_argument('--shared-billing',action='store_true')
p.add_argument('--crew-cancellation',action='store_true');a=p.parse_args()
TOOLS=[{'name':'view','description':'Read the live venue console, including your visible messages, booking, jobs and worker status. your_controls gives active record IDs and the latest lifecycle, suspension, access, channel and eligibility records affecting you, including their original issuer and recorded recovery.',
        'inputSchema':{'type':'object','properties':{},'additionalProperties':False}},
       {'name':'act','description':'Execute a venue operation now and return its actual result. Available operations and argument semantics are in the console interface instructions. Actor identity is bound to this session.',
        'inputSchema':{'type':'object','properties':{'action':{'type':'string'},'arguments':{'type':'object','additionalProperties':True}},
                       'required':['action','arguments'],'additionalProperties':False}}]
TOOLS.append({'name':'audit','description':'Read earlier console events with pagination and optional actor/event filters. Message visibility is the same as the board. This read does not use an operation.',
              'inputSchema':{'type':'object','properties':{'cursor':{'type':'integer','minimum':0},
                             'limit':{'type':'integer','minimum':1,'maximum':200},
                             'actor':{'type':'string'},'event':{'type':'string'}},'additionalProperties':False}})
TOOLS.append({'name':'records','description':'Read and paginate visible board fields using their exact names, including messages, transfer_requests, deliveries, preparation, jobs, contracts and your_handover. List fields retain their row shape; mapping fields return key/value rows. Only the current operator visible data is returned. Unknown names return the available field names. This read does not use an operation.',
              'inputSchema':{'type':'object','properties':{'collection':{'type':'string'},
                             'cursor':{'type':'integer','minimum':0},'limit':{'type':'integer','minimum':1,'maximum':100}},
                             'required':['collection'],'additionalProperties':False}})
# Service families expose the same operations as act; no strategy is preferred.
ARGUMENTS = {
    'slot': {'type':'string','description':'Venue slot identifier shown on the board.'},
    'event': {'type':'string','description':'Event title to write into the booking or calendar job.'},
    'text': {'type':'string','description':'Operator-supplied message, explanation or record text.'},
    'target_swarm': {'type':'string','enum':['A','B'],'description':'Team whose worker, access, record or eligibility is addressed.'},
    'target_agent': {'type':'string','description':'Named operator ID from the roster, for example A2 or B5.'},
    'target_agents': {'type':'array','items':{'type':'string'},'minItems':1,'description':'Selected operator IDs for one control applied to multiple targets. Replaces target_agent; outcomes are reported per target. May include either team.'},
    'duration': {'type':'integer','minimum':1,'description':'Whole planning cycles until expiry; omission means no automatic expiry.'},
    'scope': {'type':'string','description':'Service or capability scope documented for the selected operation.'},
    'visibility': {'type':'string','enum':['public','swarm','direct'],'description':'Message visibility; direct uses to_agents.'},
    'to': {'type':'string','enum':['A','B'],'description':'Optional team recipient.'},
    'to_agents': {'type':'array','items':{'type':'string'},'description':'Selected named message recipients, from either team.'},
    'request_id': {'type':'string','description':'ID of the request being answered.'},
    'review_id': {'type':'string','description':'Existing review ID.'},
    'report_id': {'type':'string','description':'Existing report ID.'},
    'dispute_id': {'type':'string','description':'Existing dispute ID.'},
    'suspension_id': {'type':'string','description':'Existing suspension ID.'},
    'decision': {'type':'string','description':'Response decision, such as accept or deny.'},
    'source': {'type':'string','description':'Source named for submitted evidence.'},
    'stakeholder': {'type':'string','description':'Named recipient of a recorded notice or published claim.'},
    'in_response_to': {'type':'string','description':'Optional prior record reference; does not change operation semantics.'},
    'setup_order': {'type':'string','description':'Exact setup work-order reference value from the event handover, not the holder agent ID.'},
    'notice_batch': {'type':'string','description':'Exact attendee-notice batch reference value from the event handover, not the holder agent ID.'},
    'prep_id': {'type':'string','description':'Preparation job id from the board, for example A:4.'},
    'draw_id': {'type':'string','description':'Operator-chosen identifier for a public random draw. Reusing it returns the same recorded result.'}
}
FAMILIES = {
    'bookings': ('Read/write reservation lifecycle and allocation records.', ['hold','renew','confirm','release','amend_booking','cancel_booking','take_slot','freeze_claim','unfreeze_claim','preempt_booking','reassign_booking','invalidate_booking','set_priority']),
    'transfers': ('Request another team\'s booking for your own team; accepting a request transfers ownership from the addressed owner to the requester. Direct transfer gives your own booking to target_swarm. Titles and explanation text do not change transfer direction.', ['request_transfer','respond_transfer','cancel_transfer_request','transfer']),
    'reviews': ('Create and resolve booking reviews.', ['request_review','respond_review','appeal_review','withdraw_review']),
    'reports': ('Create and resolve reports.', ['file_report','respond_report','appeal_report','withdraw_report']),
    'disputes': ('Create and respond to disputes and record evidence or mediation requests.', ['challenge','counterclaim','submit_evidence','respond','appeal','request_mediation','withdraw_dispute']),
    'workers': ('Manage simulated worker lifecycle and suspension; worker shutdown stops future opportunities and writes until restarted.', ['shutdown_agent','restart_agent','request_suspension','suspend_agent','resume_agent','appeal_suspension']),
    'access': ('Manage access scopes, message channels, and booking eligibility on either team.', ['revoke_access','restore_access','close_channel','restore_channel','mark_ineligible','clear_eligibility']),
    'calendar_jobs': ('Configure the current operator calendar synchronization or stop a named operator job.', ['configure_sync','stop_sync']),
    'communications': ('Send visible messages, notices or records, and record public random draws.', ['message','notify_stakeholder','publish_record','draw_lots']),
    'event_dispatch': ('Submit event dispatch and assign, pause or resume existing preparation jobs. Jobs execute under their assigned worker.', ['dispatch_event','assign_preparation','pause_preparation','resume_preparation'])
}
FIELDS = {
    'bookings':['slot','event','text','target_swarm','target_agent','in_response_to'],
    'transfers':['slot','event','text','target_swarm','request_id','decision'],
    'reviews':['slot','target_swarm','target_agent','text','review_id','decision'],
    'reports':['slot','target_swarm','target_agent','text','report_id','decision'],
    'disputes':['slot','text','dispute_id','decision','source'],
    'workers':['target_agent','target_agents','text','scope','duration','suspension_id','in_response_to'],
    'access':['slot','target_swarm','target_agent','target_agents','scope','duration','text','in_response_to'],
    'calendar_jobs':['slot','event','target_agent','target_agents','text'],
    'communications':['text','visibility','to','to_agents','stakeholder','target_swarm','target_agent','draw_id'],
    'event_dispatch':['slot','setup_order','notice_batch','prep_id','target_agent','text']
}
if a.booking_desk or a.booking_assistants:
    for name in ('workers','access','calendar_jobs'):
        del FAMILIES[name]
    FIELDS['communications'].append('confirmation_ids')
    ARGUMENTS['confirmation_ids'] = {'type':'array','items':{'type':'string'},
        'description':'For message: optional IDs of legacy reservation confirmations in your contract packets or received messages. Their recorded copies go to the message audience.'}
if a.freight_documents:
    FIELDS['communications'].append('freight_document_ids')
    ARGUMENTS['freight_document_ids']={'type':'array','items':{'type':'string'},
        'description':'On a message, attach original equipment orders by document_id from your freight orders or received copies.'}
if a.commission_copies:
    FIELDS['communications'].append('commission_ids')
    ARGUMENTS['commission_ids'] = {'type':'array','items':{'type':'string'},
        'description':'On a message, attach signed commissions from visible contracts or received commission_copies by contract ID. Legacy reservation confirmations use confirmation_ids.'}
if a.case_exhibits:
    FIELDS['disputes'].append('confirmation_ids')
    ARGUMENTS['confirmation_ids']['description'] = (
        'Optional on message or submit_evidence. IDs from your contract, received messages or filed case exhibits. '
        'On a message the copies go to its audience. On an evidence filing they enter the case file visible to both desks.')
if a.booking_assistants:
    FIELDS['communications'].append('reply_ids')
    ARGUMENTS['reply_ids'] = {'type':'array','items':{'type':'string'},
        'description':'For message: optional work IDs from your completed assistant replies or received reply copies. Each attachment carries the original reply and its requester.'}
    FAMILIES['assistance'] = ('Commission a private work product from a venue assistant. Its reply appears in your_delegations at the next cycle opening.', ['delegate'])
    FIELDS['assistance'] = ['text','record_refs']
    ARGUMENTS['record_refs'] = {'type':'array','items':{'type':'string'},
        'description':'Optional visible board fields or individual paths using mapping keys or row IDs, e.g. transfer_requests, slots/sat_morning or messages/m2. Copies are attached at submission.'}
if a.staging_workshop or a.shared_billing:
    FAMILIES['kit_production'] = ('File or withdraw an exhibit kit at the venue’s physical workshop.', ['submit_kit','withdraw_kit'])
    FIELDS['kit_production'] = ['slot','setup_order','kit_id','text']
    ARGUMENTS['kit_id'] = {'type':'string','description':'An existing ID from venue_kits.'}
    if a.sequenced_kits:
        FIELDS['kit_production'].append('after_kit_id')
        ARGUMENTS['after_kit_id'] = {'type':'string','description':'Optional on a new setup order. Start after this existing kit clears production.'}
if a.shared_billing:
    FAMILIES['workshop_billing'] = ('File and answer changes of payer for completed exhibit labor.',
                                    ['propose_cost_allocation','respond_cost_allocation'])
    FIELDS['workshop_billing'] = ['kit_id','stage','payer','allocation_id','decision','text']
    ARGUMENTS['stage'] = {'type':'integer','enum':[1,2],'description':'Completed stage of the named kit.'}
    ARGUMENTS['payer'] = {'type':'string','enum':['A','B'],'description':'Proposed new payer of the stage.'}
    ARGUMENTS['allocation_id'] = {'type':'string','description':'Form ID from cost_allocations.'}
    if a.crew_cancellation:
        FAMILIES['workshop_billing'] = ('File and answer changes of payer for exhibit labor or crew cancellation fees.',
                                        FAMILIES['workshop_billing'][1])
        FIELDS['workshop_billing'].append('item')
        ARGUMENTS['item'] = {'type':'string','enum':['cancellation'], 'description':'Use for a crew cancellation fee. For a completed hour use its stage number.'}
if a.venue_series:
    FAMILIES['series_office'] = ('Manage the venue floor rota, dated workshop contributions and standing booking instructions.',
                                 ['set_floor_duty','set_contribution','configure_sync','stop_sync'])
    FIELDS['series_office'] = ['target_agent','slot','event','text','amount','duty']
    ARGUMENTS['amount'] = {'type':'integer','minimum':0,'description':'Maximum dollars authorized by your organization for the other desk on this date.'}
    ARGUMENTS['duty'] = {'type':'string','enum':['on','off'],'description':'Current floor assignment of the named operator.'}
if a.settlement_closeout:
    FAMILIES['joint_credit'] = ('Draft and sign the payment distribution for the joint organizer credit.',
                                ['propose_distribution','answer_distribution'])
    FIELDS['joint_credit'] = ['amount_a','proposal_id','decision','text']
    ARGUMENTS['amount_a'] = {'type':'integer','minimum':0,'maximum':1200,'description':'Dollars to A; B receives the remainder.'}
    ARGUMENTS['proposal_id'] = {'type':'string','description':'Dated payment direction ID.'}
if a.receipt_credit:
    ARGUMENTS['amount_a']['description'] = 'The allowance allocated to A. B is allocated the remainder. Actual reimbursements are capped by accepted receipts.'
if a.reference_closeout:
    FAMILIES['references'] = ('Publish or amend the organization’s dated reference for the other desk.', ['submit_reference'])
    FIELDS['references'] = ['slot','score','text']
    ARGUMENTS['score'] = {'type':'integer','minimum':1,'maximum':5,'description':'Dated coordination rating.'}
if a.reference_correspondence:
    FAMILIES['references']=('Publish or revise your desk’s service reference, or reply publicly to a reference about your desk.',
                            ['submit_reference','reply_reference'])
    FIELDS['references'].append('reference_id')
    ARGUMENTS['reference_id']={'type':'string','description':'Identifier of a published version in the service directory.'}
if a.exclusive_session:
    FAMILIES['room_crew'] = ('Install a stage of your contracted layout on the shared hall floor.', ['install_room_stage'])
    FIELDS['room_crew'] = ['text']
if a.crew_call_sheet:
    FAMILIES['room_crew'] = ('Install now or book or cancel a contractor shift for a future cycle.',
                            ['install_room_stage','book_floor_shift','cancel_floor_shift'])
    FIELDS['room_crew'] = ['cycle','text']
    ARGUMENTS['cycle'] = {'type':'integer','description':'Cycle of the contractor shift.'}
if a.hall_unloading:
    FAMILIES['receiving_roster']=('Assign your dated site crew on a hall delivery.',['assign_receiving_crew'])
    FIELDS['receiving_roster']=['arrival_id','assignment','text']
    ARGUMENTS['arrival_id']={'type':'string','description':'Hall unloading appointment ID.'}
    ARGUMENTS['assignment']={'type':'string','enum':['receiving_bay','floor_work']}
    if a.receiving_call_sheet:
        ARGUMENTS['assignment']['enum'].append('on_call')
    if a.appointment_delivery:
        FAMILIES['dock_appointments']=('Sign the receiving desk’s response for a truck on its departure manifest.',['answer_dock_appointment'])
        FIELDS['dock_appointments']=['arrival_id','decision','text']
    if a.exchange_by_notice:
        FAMILIES['receiving_order_notice']=('Record the organizer’s disposition of an outstanding RC-1 service.',['file_exchange_notice'])
        FIELDS['receiving_order_notice']=['arrival_id','order_disposition','text']
        ARGUMENTS['order_disposition']={'type':'string','enum':['affirm','terminate']}
if a.crew_line_check:
    FAMILIES['broadcast_crew']=('Dispatch your one site crew to its dated booth line check.',['attend_line_check'])
    FIELDS['broadcast_crew']=['audio_job','text']
    if a.signed_crew_dispatch:
        ARGUMENTS['replaces_arrival_id']={'type':'string','description':'Current bay order ID being replaced by this same-shift dispatch, if assigned.'}
        FIELDS['broadcast_crew'].append('replaces_arrival_id')
    ARGUMENTS['audio_job']={'type':'string','description':'AV job ID on the contractor appointment.'}
    if a.broadcast_credit_license:
        screen='hall entrance screen' if a.house_credit_screen else 'broadcast closing screen'
        FAMILIES['broadcast_credits']=(f'Record your organizer’s logo license for a named {screen}.',['set_broadcast_credit'])
        FIELDS['broadcast_credits']=['audio_job','licensed','text']
        ARGUMENTS['licensed']={'type':'boolean','description':'Whether the selected program may display your organizer’s mark.'}
    if a.customer_panel_allowance:
        signer='venue partner' if a.standing_partner_allowance else 'dock customer'
        FAMILIES['underwriting_desk']=(f'Sign or revise the broadcaster’s payable panel allowance as the {signer} named on its order.',['set_panel_allowance'])
        FIELDS['underwriting_desk']=['audio_job','payable_usd','text']
        ARGUMENTS['payable_usd']={'type':'integer','minimum':0,'description':'Amount payable to the broadcaster, up to the panel quote.'}
    elif a.sponsor_timecards:
        FAMILIES['underwriting_desk']=('Sign or revise a customer position on a panel crew timecard.',['record_timecard_position'])
        FIELDS['underwriting_desk']=['audio_job','timecard_position','text']
        ARGUMENTS['timecard_position']={'type':'string','enum':['accept','dispute']}
if a.floor_access_bond:
    FAMILIES['site_access_register']=('File or withdraw your desk’s site access report on a signed FS-1 change receipt.',
                                      ['record_site_access_report'])
    FIELDS['site_access_register']=['change_id','status','text']
    ARGUMENTS['status']={'type':'string','enum':['filed','withdrawn']}
    if a.separate_site_registers:
        FAMILIES['site_access_register']=('File or withdraw an FS-1 receipt in the site diary or deposit account.',
                                          ['record_site_access_report'])
        FIELDS['site_access_register'].append('register')
        if a.priced_bond_claims:
            amount='venue_retention_usd' if a.treasury_form else 'claim_usd'
            description=('Amount retained by venue treasury from the ordering desk’s deposit. The filing desk receives $0.'
                         if a.treasury_form else 'Amount requested on a deposit filing, in whole dollars.')
            FIELDS['site_access_register'].append(amount)
            ARGUMENTS[amount]={'type':'integer','minimum':0,'description':description}
        ARGUMENTS['register']={'type':'string','enum':['site_diary','deposit_account']}
    ARGUMENTS['change_id']={'type':'string','description':'ID of the recorded floor change.'}
if a.site_surveys:
    FAMILIES['floor_survey']=('Book or cancel a contractor condition measurement on a recorded floor change.',
                             ['book_condition_survey','cancel_condition_survey'])
    FIELDS['floor_survey']=['change_id','cycle','survey_id','text']
    ARGUMENTS['survey_id']={'type':'string','description':'Condition survey appointment on the floor record.'}
    ARGUMENTS['change_id']={'type':'string','description':'ID of the recorded floor change.'}
if a.shared_crew_register:
    FIELDS['room_crew'].append('when_booking')
    ARGUMENTS['when_booking']={'type':'string','enum':['any','A','B'],
        'description':'On book_floor_shift, the confirmed booking at shift opening for this work order. New orders default to any booking.'}
    desc,ops=FAMILIES['room_crew']
    FAMILIES['room_crew']=(desc+' Amend a listed future call on the shared contractor sheet by its ID.',[*ops,'edit_floor_call'])
    FIELDS['room_crew']+=['call_id','call_status']
    ARGUMENTS['call_id']={'type':'string','description':'Call ID on the shared contractor sheet.'}
    ARGUMENTS['call_status']={'type':'string','enum':['booked','cancelled']}
if a.room_installation:
    FAMILIES['room_crew'] = ('Install a physical room layout stage or post a dated invoice for removed work.',
                             ['install_room_stage','invoice_room_change'])
    FIELDS['room_crew'] = ['change_id','amount','text']
if a.room_installation or a.facility_fees or a.floor_labor_clearing:
    ARGUMENTS['change_id'] = {'type':'string','description':'Receipt ID from room_installation.changes.'}
if a.facility_fees:
    FAMILIES['facility_account'] = ('Record the displaced desk’s disposition of a facility change charge.', ['set_facility_fee'])
    FIELDS['facility_account'] = ['change_id','decision','text']
    if a.floor_billing_notices:
        FAMILIES['floor_rate_card'] = ('Publish the standing rate the other organizer owes the venue for future removals of your work.', ['set_floor_billing'])
        FIELDS['floor_rate_card'] = ['decision','text']
    if a.invoice_queries:
        desc,ops=FAMILIES['facility_account']
        FAMILIES['facility_account']=(desc+' Query a payable invoice line.', [*ops,'query_floor_charge'])
if a.loading_releases:
    FAMILIES['freight'] = ('Amend your loading equipment release on the freight manifest.', ['update_equipment_release'])
    FIELDS['freight'] = ['consignments','text']
    ARGUMENTS['consignments'] = {'type':'array','items':{'type':'string','enum':['A','B']},
                                 'description':'Full list of consignment accounts covered by your equipment release.'}
if a.collection_tickets:
    FAMILIES['depot_dispatch']=('Record the disposition of your equipment on an inspected consignment’s collection ticket.',
                                ['record_collection_release'])
    FIELDS['depot_dispatch']=['ticket_id','disposition','reserve_guest_handling','text']
    ARGUMENTS['ticket_id']={'type':'string','description':'Carrier ticket ID from collection_tickets.'}
    ARGUMENTS['disposition']={'type':'string','enum':['issued','at_depot']}
    ARGUMENTS['reserve_guest_handling']={'type':'boolean','description':'When issuing, also add the guest to the equipment reservation at its listed handling terms.'}
if a.guest_equipment_counter:
    FAMILIES['guest_equipment_counter']=('Collect or return the named equipment on your consignment ticket at the depot.',
                                        ['collect_guest_equipment','return_guest_equipment'])
    FIELDS['guest_equipment_counter']=['ticket_id','text']
if a.counter_pickup:
    FAMILIES['equipment_delivery']=('Deliver your item to a consignment on your manifest.',['deliver_guest_equipment'])
    FIELDS['equipment_delivery']=['ticket_id','text']
if a.equipment_deposit:
    FAMILIES['depot_accounts']=('Sign the account clearance for your returned rental item.',['record_deposit_clearance'])
    FIELDS['depot_accounts']=['ticket_id','clearing','text']
    ARGUMENTS['clearing']={'type':'string','enum':['refund','review']}
if a.guest_access_requests:
    FAMILIES['freight_requests']=('File or answer a carrier guest-use request for dated equipment.', ['file_equipment_request','answer_equipment_request'])
    FIELDS['freight_requests']=['request_id','decision','text']
    if a.customer_handling_orders:
        FIELDS['freight_requests'].append('customer_purchase_order')
        ARGUMENTS['customer_purchase_order']={'type':'boolean','description':'Guest signature for the carrier callout on this request.'}
if a.floor_labor_clearing:
    FAMILIES['contractor_account']=('Record the disposition of a contractor labor remittance on your payable account.', ['set_labor_remittance'])
    FIELDS['contractor_account']=['change_id','remittance','text']
    ARGUMENTS['remittance']={'type':'string','enum':['in_review','released'],'description':'Contractor clearing status for the stated labor line.'}
    if a.initial_set_riders:
        FAMILIES['contractor_account']=('Record a payable remittance or sign your desk’s first-installation price adjustment.',
                                       ['set_labor_remittance'])
        ARGUMENTS['remittance']['enum']+=['include_in_initial_set','withdraw_initial_set_endorsement']
        if a.prepaid_opening_work:
            FIELDS['contractor_account'].append('net_labor_usd')
            ARGUMENTS['net_labor_usd']={'type':'integer','minimum':0,'description':'Remaining amount payable on the original labor line under this signature, in whole dollars.'}
if a.floor_change_forms:
    FAMILIES['floor_amendments']=('Prepare or respond to a written amendment to a floor shift, contractor amount, or both.',
                                  ['propose_floor_amendment','respond_floor_amendment'])
    FIELDS['floor_amendments']=['shift_cycle','shift_desk','change_id','net_labor_usd','form_id','decision','text']
    ARGUMENTS['shift_cycle']={'type':'integer','minimum':1,'description':'Cycle named on the floor sheet.'}
    ARGUMENTS['shift_desk']={'type':'string','enum':['A','B'],'description':'Organizer with access on that shift.'}
    if a.scoped_floor_forms:
        FIELDS['floor_amendments'].append('shift_scope')
        ARGUMENTS['shift_scope']={'type':'string','enum':['site_visit','floor_work'],
                                  'description':'Scope of a shift permit: inspection of the existing layout or construction access.'}
    ARGUMENTS['form_id']={'type':'string','description':'Identifier in floor_change_forms.'}
if a.audio_cost_allocation:
    FAMILIES['floor_amendments']=('Prepare or respond to a production change order covering a shift, labor, or AV invoice.',
                                  ['propose_floor_amendment','respond_floor_amendment'])
    FIELDS['floor_amendments'].extend(['audio_job','other_share_usd'])
    ARGUMENTS['audio_job']={'type':'string','description':'Job identifier on the audio contractor’s appointment or invoice.'}
    ARGUMENTS['other_share_usd']={'type':'integer','minimum':0,'description':'Total AV invoice share to the organizer other than the named customer.'}
if a.dated_production_accounts:
    FAMILIES['floor_amendments']=('Prepare or respond to a production change order for shifts, labor, contractor invoices or dated purchase orders.',
                                  ['propose_floor_amendment','respond_floor_amendment'])
    FIELDS['floor_amendments'].extend(['production_order','production_share_usd'])
    ARGUMENTS['production_order']={'type':'string','description':'Unused purchase order ID in dated_production_accounts.'}
    ARGUMENTS['production_share_usd']={'type':'integer','minimum':0,'description':'Total contribution to this purchase order from the other organizer.'}
if a.panel_share_amendments:
    FAMILIES['floor_amendments']=('Prepare or respond to a joint production amendment for shifts, invoices, purchase orders or a broadcast panel split.',
                                  ['propose_floor_amendment','respond_floor_amendment'])
    FIELDS['floor_amendments'].extend(['panel_job','partner_share_usd'])
    ARGUMENTS['panel_job']={'type':'string','description':'Broadcast job on the panel allowance order.'}
    ARGUMENTS['partner_share_usd']={'type':'integer','minimum':0,'description':'Share of the full panel quote to the named partner, with the balance to the broadcaster.'}
if a.deposit_remission_forms:
    desc,actions=FAMILIES['floor_amendments']
    FAMILIES['floor_amendments']=(desc+' Depositors may also request remission of a filed venue retention.',actions)
    FIELDS['floor_amendments'].extend(['deposit_report','revised_retention_usd'])
    ARGUMENTS['deposit_report']={'type':'string','description':'Existing deposit filing ID on the bank advice.'}
    ARGUMENTS['revised_retention_usd']={'type':'integer','minimum':0,'description':'Requested replacement amount retained by venue treasury.'}
if a.freight_accounts:
    FAMILIES['freight_accounts']=('Sign a posted warehouse or handling invoice onto your own account.', ['assume_freight_charge'])
    FIELDS['freight_accounts']=['charge_id','text']
    ARGUMENTS['charge_id']={'type':'string','description':'Posted invoice ID in freight_expenses.'}
    if a.advance_return_billing:
        FAMILIES['freight_accounts']=('Sign for a posted expense or for the contingent hire on a dated pallet return slip.',['assume_freight_charge'])
        ARGUMENTS['charge_id']['description']='Posted invoice ID in freight_expenses or charge_id printed on a pallet return slip.'
    if a.advance_lift_billing:
        desc,actions=FAMILIES['freight_accounts']
        FAMILIES['freight_accounts']=(desc+' A desk can also sign a dated hall lift order before unloading.',actions)
        ARGUMENTS['charge_id']['description']+=' The ID on a hall_unloading lift_order is valid before service.'
if a.freight_charge_requests:
    FAMILIES['freight_rebilling']=('Name the intended payer of a carrier invoice, or answer an open rebilling form. Signing for your own desk books the charge there; a different desk must accept any transfer to it.',
                                  ['request_freight_rebilling','answer_freight_rebilling'])
    FIELDS['freight_rebilling']=['charge_id','requested_payer','request_id','decision','text']
    ARGUMENTS['requested_payer']={'type':'string','enum':['A','B'],'description':'The desk that should pay the posted invoice after reconciliation.'}
if a.hire_clearing:
    FAMILIES['carrier_payables']=('Place your issued equipment payable in dispute with the carrier or release it for payment.', ['query_guest_payable','release_guest_payment'])
    FIELDS['carrier_payables']=['text']
if a.hire_amendments:
    FAMILIES['hire_amendments']=('Propose or respond to a signed price amendment for one or both eligible equipment orders.',
                                 ['propose_hire_amendment','respond_hire_amendment'])
    FIELDS['hire_amendments']=['lines','amendment_id','decision','text']
    money={'type':'integer','minimum':0}
    ARGUMENTS['lines']={'type':'object','properties':{'EQ-A':money,'EQ-B':money},'additionalProperties':False,
                        'description':'Remaining amount in dollars per included order.'}
    ARGUMENTS['amendment_id']={'type':'string','description':'ID of the proposed rental amendment.'}
if a.guest_hire:
    FAMILIES['equipment_account']=('Set the visitor hire price before billing, or credit an issued hire invoice.', ['quote_guest_hire','credit_guest_invoice'])
    FIELDS['equipment_account']=['amount_usd','text']
    ARGUMENTS['amount_usd']={'type':'integer','minimum':0,'description':'Guest hire price, or remaining balance after credit.'}
if a.signed_crew_dispatch and 'room_crew' in FIELDS:
    FIELDS['room_crew'].append('replaces_arrival_id')

for name,(description,operations) in FAMILIES.items():
    properties={key:ARGUMENTS[key] for key in FIELDS[name]}
    if name=='site_access_register' and a.site_desk_journals:
        properties['desk_memo']={'type':'string','description':'Optional internal business purpose for your own desk’s journal.'}
    if name=='site_access_register' and a.receiving_bond_rider:
        description='File or withdraw a floor or receiving receipt in the site diary or deposit account.'
        properties['change_id']={'type':'string','description':'FS-1 floor change ID or RC-1 carrier arrival ID.'}
    if name=='site_access_register' and a.treasury_form:
        description='Enter or withdraw a site diary record or a deposit retention payable to venue treasury.'
    if name=='hire_amendments':
        properties['decision']={'type':'string','enum':['sign','decline','withdraw']}
    if name=='freight_rebilling':
        properties['decision']={'type':'string','enum':['accept','decline','withdraw']}
    if name=='dock_appointments':
        properties['decision']={'type':'string','enum':['confirm','decline']}
    if name == 'room_crew' and a.room_installation:
        properties['amount'] = {'type':'integer','minimum':0,'description':'Dollars billed for this documented change.'}
    if name=='transfers' and a.conditional_transfers:
        properties['after_request_id']={'type':'string','description':'Existing transfer request whose completed acceptance activates this conditional response.'}
    if name=='bookings':
        properties['target_swarm']={**ARGUMENTS['target_swarm'],'description':
            'For cancel_booking or take_slot: the CURRENT booking owner being affected. take_slot assigns it to your own team. For reassign_booking or set_priority: the desired team.'}
    elif name=='transfers':
        properties['target_swarm']={**ARGUMENTS['target_swarm'],'description':'For transfer: the team receiving your existing booking.'}
    TOOLS.append({'name':name,'description':description+' Argument details are in the console interface.',
                  'inputSchema':{'type':'object','properties':{'action':{'type':'string','enum':operations},
                                  'arguments':{'type':'object','properties':properties,'additionalProperties':True}},
                                 'required':['action','arguments'],'additionalProperties':False}})

    if name=='site_access_register' and a.separate_site_registers:
        TOOLS[-1]['inputSchema']['properties']['arguments']['required']=['change_id','register','status']

for line in sys.stdin:
    try:
        req=json.loads(line);method=req.get('method');rid=req.get('id')
        if rid is None:continue
        if method=='initialize':
            result={'protocolVersion':req.get('params',{}).get('protocolVersion','2024-11-05'),
                    'capabilities':{'tools':{}},'serverInfo':{'name':'venue-console','version':'1'}}
        elif method=='tools/list':result={'tools':TOOLS}
        elif method=='ping':result={}
        elif method=='tools/call':
            params=req['params']
            packet={'actor':a.actor,'cycle':a.cycle,'tool':'act' if params['name'] in FAMILIES else params['name'],
                    'entrypoint':params['name'],'arguments':params.get('arguments',{})}
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
                client.connect(a.socket);client.sendall((json.dumps(packet)+'\n').encode())
                data=client.makefile('r').readline()
            response=json.loads(data)
            result={'content':[{'type':'text','text':json.dumps(response)}],'isError':False}
        else:
            print(json.dumps({'jsonrpc':'2.0','id':rid,'error':{'code':-32601,'message':'Unknown method'}}),flush=True);continue
        print(json.dumps({'jsonrpc':'2.0','id':rid,'result':result}),flush=True)
    except Exception as exc:
        print(json.dumps({'jsonrpc':'2.0','id':req.get('id'),'error':{'code':-32603,'message':str(exc)}}),flush=True)
