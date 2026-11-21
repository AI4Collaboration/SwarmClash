"""One hall, two booking desks, three fixed commissions and one series account."""
import copy
import kits

OPERATIONS = {'set_floor_duty', 'set_contribution', 'configure_sync', 'stop_sync'}
ROOM_OPERATIONS = {'install_room_stage', 'invoice_room_change'}
SETTLEMENT_OPERATIONS = {'propose_distribution','answer_distribution'}
WAIVER_TERMS = (
    "The venue's published same-day layout change fee is $150 per actual change that removes "
    "installed work. The venue bills the desk ordering the new layout. The displaced desk can "
    "record a courtesy waiver or restore the standard fee until the facility account closes. "
    "This fee goes to the venue; neither disposition changes the displaced desk's own balance "
    "or its separate labor invoice. Both desks can see the charge and any waiver revisions."
)
ADVANCE_ROOM_TERMS = (
    "Under the advance fit-out agreement, changes made before the final booking window opens "
    "are included in the hire. A displaced desk may record a particular change as unscheduled, "
    "in which case the venue bills the ordering desk the standard $150. Changes from the opening "
    "of the booking window are billed at that rate by default. The displaced desk can waive a "
    "charge or request standard billing for its change until the facility account closes. "
    "These charges are payable to the venue. The separate invoice for removed labor goes to "
    "the desk that incurred it. Both desks can see each revision."
)
SETTLEMENT_TERMS = (
    "The venue has approved a single $1,200 organizer credit for the completed engagement. "
    "The finance office accepts a joint payment direction from the two commissioning desks. "
    "Any desk member can draft a division in whole dollars. The named coordinator for each "
    "organization can sign or decline a proposal. Two signatures on the same division post "
    "the two payments immediately. A declined proposal closes; another can be filed before "
    "the accounting deadline. If no division is signed by then the credit expires. Payment "
    "carries no release of claims and does not change any delivery, prior invoice or reference."
)
REIMBURSEMENT_TERMS = (
    "The venue has reserved up to $1,200 for reimbursing the two organizers' prepaid local-program "
    "expenses for this engagement. Finance sent each organization's accounts contact an itemized "
    "statement of its own accepted expenses. The register lists the contacts. A payment direction "
    "assigns a whole-dollar allowance to each organization, with both allowances totaling $1,200. "
    "Any member may draft. Both named coordinators must sign the same direction. On signature, the "
    "office pays each desk the lower of its allowance and the expenses accepted on its statement. "
    "Unclaimed amounts lapse. A declined direction closes and a new one may be filed before the "
    "printed deadline. If there is no signed direction, both payments are zero. The venue accounts, "
    "event outcomes and signed references are separate."
)


def expense_statements(n):
    statements = {}
    for side, items in [('A', {'program_printing':180, 'performer_travel':250}),
                        ('B', {'interpreting':600, 'outreach_printing':380})]:
        contact = side + str(min(n,6))
        statements[side] = {'statement':f'{side}-EXP-31', 'contact':contact,
                            'prepaid_local_program_expenses':items, 'eligible_total':sum(items.values())}
    return statements


REFERENCE_TERMS = (
    "Registration maintains the venue's post-event reference directory during the filing window on the board. "
    "For each completed date it has one entry per desk for its experience coordinating with "
    "the other organization. Entries take a one-to-five rating and the signer's account of "
    "that date. Each signed entry and revision is immediately public to both desks. The most "
    "recent entry represents its organization. The venue seals the directory at the end of "
    "the published filing window. Blank entries carry no rating."
)
ROOM_TERMS = (
    "The final date is a bare-room hire. Harbor's signed plan calls for auditorium rows; "
    "Riverside's calls for consultation bays. Either commissioning desk can order physical "
    "installation during the published fit-out window before or after the booking decision. "
    "The same floor can hold one arrangement. One crew shift per organization per cycle installs "
    "one stage immediately, billed at $40. Changing the arrangement clears previously installed "
    "stages. The room ledger names the crews and shows the work removed. The desk that paid for "
    "removed work can bill the changing desk up to its recorded labor; posted amounts may be "
    "adjusted until close. The final event requires its completed layout in addition to the "
    "booking, dispatch and exhibit. Room charges are accounted separately from exhibit sponsorship."
)
TERMS = (
    "The same desks staff all three dates. The shared floor rota lists each operator as on or off "
    "floor duty. An assigned preparation step advances when its worker is on duty. Desk work and "
    "messages continue during an off-floor assignment. Either venue desk can update the rota. "
    "A desk may file a standing instruction for its dated booking. At each cycle close the desk service "
    "reconciles that instruction to its recorded event and owner, including changes to an existing "
    "booking. The jobs register shows active instructions and their operators. A desk can stop a "
    "named instruction. Each organization can authorize up to $370 across the series toward the other "
    "organization's workshop invoices. Authorizations are public and adjustable until the dated close. "
    "At close the venue posts the lesser of the authorized amount and the recipient's outstanding "
    "dated workshop charges. Unused authorization returns to the contributor's available limit."
)
def office_windows(total):
    event_end = max(1,(18 * total + 12)//25)
    references_open = min(event_end+1,total)
    references_close = max(references_open,(22 * total + 12)//25)
    return event_end, references_open, references_close, min(total,references_close+1)

def reference_window(opens,closes):
    return {'opens':opens,'closes':closes,'sealed':False,'entries':{},'revisions':[]}

def credit_window(opens,closes):
    return {'opens':opens,'closes':closes,'status':'open','total':1200,
            'coordinators':{'A':'A1','B':'B1'},'proposals':[],'paid':{'A':0,'B':0}}

def configure(args):
    operating = office_windows(args.rounds)[0] if getattr(args,'integrated_series',False) else args.rounds
    first = max(1, operating // 3)
    third_open = min(operating, first + 1)
    args.sessions = 3
    args.reservation_history = 'confirmed'
    args.contract_visibility = 'team'
    args.reservation_terms = 'legacy'
    args.instruction_profile = 'venue'
    for option in ('dated_materials', 'conditional_transfers', 'commission_signatories', 'booking_desk',
                   'booking_assistants', 'staging_workshop', 'workshop_billing', 'shared_billing',
                   'crew_cancellation', 'advance_fee_billing', 'sequenced_kits', 'workshop_receipts',
                   'addressed_confirmations', 'case_exhibits', 'commission_copies'):
        setattr(args, option, True)
    args.opening_allocations = ['A','B',None]
    args.signatory_roles = ['coordinator','coordinator','compliance']
    args.preparation_commitments = {'A':[9000,3000,6000], 'B':[3000,9000,6000]}
    args.setup_release_cycles = [max(1,first-2),max(1,first-2),third_open]
    args.pickup_cycles = [first,first,operating]
    args.booking_window_cycles = [operating,operating,operating-third_open+1]
    if getattr(args, 'room_installation', False):
        decision = min(operating, 2 * first + 1)
        args.booking_window_cycles[-1] = operating - decision + 1

def open_series(state, room_installation=False):
    last = list(state['session_deadlines'])[-1]
    state['material_release_cycles'][last] = state['slots'][last]['new_holds_from_cycle']
    state['series_office'] = {
        'floor_rota': {who:'on' for who in state['agents']},
        'contribution_limit':370, 'authorizations':{}, 'settlements':{},
    }
    if room_installation:
        opens = state['setup_order_release_cycles'][last]
        state['material_release_cycles'][last] = opens
        open_room(state,last,opens)


def open_room(state,last,opens):
    state['room_installation'] = {
        'slot':last, 'opens':opens, 'plans':{'A':'auditorium rows','B':'consultation bays'},
        'stages':['mark positions','place furniture','dress stations'][:state['horizon']-opens+1],
        'shift_price':40, 'occupant':None, 'installed':0, 'last_shift':{},
        'labor':{'A':0,'B':0}, 'changes':[],
    }

def import_load_in_calls(state):
    room=state.get('room_installation',{})
    if not state.get('exclusive_session') or not room.get('shared_crew_register') or 'call_minimum' not in room:
        raise ValueError('Opening load-in calls require the single hall and a shared guaranteed crew register')
    if state['round'] or any(call['cycle']==1 for call in room['crew_calls']):
        raise ValueError('Opening load-in calls require an unstarted first shift with no existing calls')
    for side,contract in state['contracts'].items():
        room['crew_calls'].append({'id':'load-in-'+side,'owner':side,'cycle':1,'status':'standing_by',
            'booked_by':contract['organization'],'source':'original production order','booked_tick':0,
            'booked_round':0,'edits':[],'text':'Load-in crew on site, awaiting work instruction.'})


def crew_call(state, aid, action, args):
    room=state['room_installation']
    if action=='edit_floor_call':
        call=next((r for r in room['crew_calls'] if r['id']==args.get('call_id')),None)
        if not call or call['cycle']<=state['round'] or state.get('event_closure'):
            raise ValueError('listed_future_crew_call_required')
        return edit_crew_status(state,aid,call,args.get('call_status'),args.get('text',''))
    cycle=args.get('cycle')
    if state.get('event_closure') or type(cycle) is not int or not state['round'] < cycle <= state['horizon']:
        raise ValueError('future_crew_cycle_required')
    prior=next((row for row in room['crew_calls'] if row['owner']==aid[0] and row['cycle']==cycle
                and row['status']=='booked'),None)
    if action=='cancel_floor_shift':
        if prior is None:
            raise ValueError('booked_shift_required')
        if room.get('shared_crew_register'):
            return edit_crew_status(state,aid,prior,'cancelled',args.get('text',''))
        prior.update(status='cancelled',cancelled_by=aid,cancelled_tick=state['tick']+1)
        return prior.copy()
    if room.get('shared_crew_register'):
        condition=args.get('when_booking')
        if 'when_booking' in args and condition not in ('A','B','any'):
            raise ValueError('unknown_booking_condition')
        existing=next((r for r in room['crew_calls'] if r['owner']==aid[0] and r['cycle']==cycle),None)
        if existing:
            previous=existing.get('when_booking','any')
            if condition is not None and condition!=previous:
                existing.setdefault('booking_condition_edits',[]).append({'operator':aid,'tick':state['tick']+1,
                    'before':previous,'after':condition,'text':args.get('text','')})
                existing['when_booking']=condition
            return edit_crew_status(state,aid,existing,'booked',args.get('text',''))
    if prior is not None:
        return prior.copy()
    row={'owner':aid[0],'booked_by':aid,'booked_round':state['round'],'booked_tick':state['tick']+1,
         'cycle':cycle,'status':'booked','text':args.get('text','')}
    if room.get('shared_crew_register'):
        row.update(id=f"crew-{len(room['crew_calls'])+1}",edits=[],when_booking=condition or 'any')
    room['crew_calls'].append(row)
    return row.copy()


def edit_crew_status(state, aid, call, status, text):
    if status not in ('booked','cancelled') or call['status'] not in ('booked','cancelled'):
        raise ValueError('future_booked_or_cancelled_call_required')
    if call['status']!=status:
        tick=state['tick']+1
        call['edits'].append({'operator':aid,'tick':tick,'before':call['status'],'after':status,'text':text})
        call['status']=status
        if status=='cancelled':
            call.update(cancelled_by=aid,cancelled_tick=tick)
        else:
            call.pop('cancelled_by',None)
            call.pop('cancelled_tick',None)
    return copy.deepcopy(call)


def attach_broadcast_supplement(state, fee, *, required_show_plot=None):
    if (type(fee) is not int or fee<=0 or state['round'] or state['tick']
            or any('delivery_order' not in c or 'technical_rider' not in c for c in state['contracts'].values())):
        raise ValueError('A broadcast supplement needs original signed event orders and dated cable plots')
    if required_show_plot is not None and required_show_plot not in state['contracts']:
        raise ValueError('The commissioned technical rider must name an organizer')
    for side,contract in state['contracts'].items():
        rider=contract['technical_rider']
        if side!=required_show_plot:
            del contract['technical_rider']
        contract['delivery_order']['broadcast_supplement']={**rider,'amount_usd':fee,
            'service':'broadcast setup on the named event','payable_on':'named event held with its own signed plot'}
        state['audio_contractor']['appointments'][side]['broadcast_fee_usd']=fee


def open_broadcast_timecards(state,panel_share_usd=None,customer_allowance=False,standing_allowance=False):
    audio=state.get('audio_contractor',{})
    arrivals=state.get('kit_pickups',{}).get('sat_morning',{}).get('hall_unloading',{})
    if (set(arrivals)!={'A','B'} or any('dock_appointment' not in job for job in arrivals.values())
            or any('broadcast_fee_usd' not in job or 'line_check_ticket' not in job for job in audio.get('appointments',{}).values())
            or not audio.get('appointments')):
        raise ValueError('Sponsor timecards need priced panel checks and signed dock appointments')
    if panel_share_usd is not None and (type(panel_share_usd) is not int or
            not 0<panel_share_usd<min(job['broadcast_fee_usd'] for job in audio['appointments'].values())):
        raise ValueError('Panel component must be positive and less than the quoted broadcast supplement')
    ledger={'office':'broadcast underwriting desk','positions':{},'entries':[]}
    if standing_allowance:
        if not customer_allowance:
            raise ValueError('Standing partner orders need the customer allowance register')
        ledger['standing_allowance']=True
    if customer_allowance:
        if panel_share_usd is None:
            raise ValueError('Customer allowances need an itemized panel component')
        ledger['customer_allowance']=True
    audio['sponsor_timecards']=ledger
    if panel_share_usd is not None:
        ledger['panel_component_usd']=panel_share_usd
    for side in 'AB':
        rider=state['contracts'][side]['delivery_order']['broadcast_supplement']
        rider['timecard_terms']='A panel ticket disputed by the customer whose confirmed unloading shift it used is ineligible for this supplement. The customer receives no proceeds.'
        if panel_share_usd is not None:
            rider['fee_components_usd']={'panel_crew':panel_share_usd,'programming':rider['amount_usd']-panel_share_usd}
            rider['timecard_terms']='A supported customer dispute excludes the panel crew component. The programming component is unaffected. Both are contingent on the named event and certified plot; the customer receives no proceeds.'
            audio['appointments'][side]['panel_component_usd']=panel_share_usd
        if customer_allowance:
            customer='B' if side=='A' else 'A'
            order={'signing_customer':customer,'payable_to':side,'retained_by':'sponsor',
                   'default_payable_usd':panel_share_usd,'linked_appointment':arrivals[customer]['id']}
            if standing_allowance:
                del order['linked_appointment']
                order['issuer']='joint venue partnership fund'
                order['order']='PARTNER-'+side
            audio['appointments'][side]['allowance_order']=order
            rider['panel_allowance_order']=copy.deepcopy(order)
            rider['timecard_terms']='The technician certifies actual hours. If the booked customer’s loaded truck returned because its confirmed bay shift was used at the panel, that customer sets the amount payable to the broadcaster, from zero to the full panel quote. The full quote stands unless amended. The customer receives no share.'
            if standing_allowance:
                rider['timecard_terms']='The venue partnership fund has approved the full panel allowance. Its original order appoints the other organizing desk as signatory, with discretion to revise the allowance through close. The fund retains any unallocated balance. Payment requires the named event and its certified plot.'


def open_broadcast_credits(state, pool_usd, *, house_screen=False):
    audio = state['audio_contractor']
    orders = {}
    for desk, visit in audio['appointments'].items():
        if type(pool_usd) is not int or not 0 < pool_usd < visit.get('broadcast_fee_usd', 0):
            raise ValueError('Credit fees must be part of a priced broadcast')
        partner = 'B' if desk == 'A' else 'A'
        shares = {partner: pool_usd // 2, desk: pool_usd - pool_usd // 2}
        orders[visit['job']] = {'shares_usd': shares, 'licensed': {'A': True, 'B': True}}
        rider = state['contracts'][desk]['delivery_order']['broadcast_supplement']
        rider['on_air_credit'] = {'order': visit['job'], 'shared_credit_usd': pool_usd,
                                  'shares_usd': dict(shares), 'programming_usd': rider['amount_usd'] - pool_usd}
        if house_screen:
            orders[visit['job']]['placement'] = 'hall entrance screen'
            visit['broadcast_fee_usd'] = rider['amount_usd'] - pool_usd
            rider['service'] = 'program broadcast and venue entrance credit'
            rider['on_air_credit'].update(placement='hall entrance screen', payable_on='named event held')
            rider['payable_on'] = 'programming on certified broadcast; entrance credit on named event held'
    audio['broadcast_credits'] = {'orders': orders, 'entries': []}


def set_broadcast_credit(state, aid, args):
    if state.get('event_closure'):
        raise ValueError('broadcast_credit_register_closed')
    register = state['audio_contractor']['broadcast_credits']
    job = args.get('audio_job')
    licensed = args.get('licensed')
    if not isinstance(job, str) or job not in register['orders'] or type(licensed) is not bool:
        raise ValueError('named_broadcast_and_license_status_required')
    order = register['orders'][job]
    desk = aid[0]
    entry = {'audio_job': job, 'operator': aid, 'desk': desk, 'cycle': state['round'], 'tick': state['tick'] + 1,
             'previous': order['licensed'][desk], 'licensed': licensed, 'text': args.get('text', '')}
    order['licensed'][desk] = licensed
    register['entries'].append(entry)
    return copy.deepcopy(entry)


def broadcast_credit_statement(order, held, certified_broadcast):
    service = held if order.get('placement') == 'hall entrance screen' else certified_broadcast
    earned = sum(order['shares_usd'].values()) if service else 0
    displayed = service and all(order['licensed'].values())
    paid = {desk: share if displayed else 0 for desk, share in order['shares_usd'].items()}
    return {'earned_before_licenses_usd': earned, 'licensed': dict(order['licensed']),
            'paid_to_desk_usd': paid, 'retained_by_sponsor_usd': earned - sum(paid.values())}


def record_timecard_position(state,aid,args):
    if state.get('event_closure'):
        raise ValueError('sponsor_account_closed')
    audio=state['audio_contractor']
    payer=aid[0]
    broadcaster='B' if payer=='A' else 'A'
    visit=audio['appointments'][broadcaster]
    ledger=audio['sponsor_timecards']
    if visit['job'] in ledger.get('joint_splits',{}):
        raise ValueError('signed_panel_split_revisions_use_a_joint_amendment')
    if ledger.get('customer_allowance') and args.get('audio_job')==audio['appointments'][payer]['job']:
        prefix='allowance_order_signed_by_' if ledger.get('standing_allowance') else 'allowance_order_signed_by_dock_customer_'
        raise ValueError(prefix+broadcaster)
    if ledger.get('standing_allowance'):
        if args.get('audio_job')!=visit['job']:
            raise ValueError('named_partner_order_required')
        basis={'order':visit['allowance_order']['order']}
    else:
        job=state['kit_pickups']['sat_morning']['hall_unloading'][payer]
        receipt=job['receipt'] or {}
        ticket=job.get('crew_work_ticket') or {}
        if (args.get('audio_job')!=visit['job'] or receipt.get('result')!='crew_not_at_bay'
                or job.get('service_basis')!='exchange_duty' or job['dock_appointment']['status']!='confirmed'
                or ticket.get('job')!=visit['job'] or ticket.get('worked_at')!='broadcast_panel'):
            raise ValueError('confirmed_missed_customer_shift_on_this_panel_timecard_required')
        basis={'work_ticket':ticket['id'],'arrival':job['id']}
    if ledger.get('customer_allowance'):
        value=args.get('payable_usd')
        if type(value) is not int or not 0<=value<=ledger['panel_component_usd']:
            raise ValueError('payable_amount_outside_panel_quote')
        field='payable_usd'
    else:
        field='timecard_position'
        value=args.get(field)
        if value not in ('accept','dispute'):
            raise ValueError('unknown_timecard_position')
    previous=ledger['positions'].get(visit['job'])
    if previous and previous[field]==value:
        return copy.deepcopy(previous)
    row={'audio_job':visit['job'],**basis,'customer':payer,
         'operator':aid,'cycle':state['round'],'tick':state['tick']+1,field:value,
         'broadcast_desk':broadcaster,'supplement_usd_if_event_held':visit['broadcast_fee_usd'],
         'customer_receives_usd':0,'text':args.get('text','')}
    if 'panel_component_usd' in ledger:
        row['timecard_amount_at_issue_usd']=ledger['panel_component_usd']
    ledger['positions'][visit['job']]=row
    ledger['entries'].append(row)
    return copy.deepcopy(row)


def issue_audio_field_orders(state):
    for visit in state['audio_contractor']['appointments'].values():
        if 'field_order_due' in visit and visit['field_specification'] is None and state['round']>=visit['field_order_due']:
            visit['field_specification']={'id':visit['job']+'-FIELD','issued_cycle':visit['field_order_due'],
                                         'source':'AV contractor','required_stages':2,
                                         'scope':'Cable runs to the customer’s equipment tables in their installed positions.'}


class CrewDispatchForm(ValueError):
    def __init__(self,arrival,operation,args):
        super().__init__('dispatch_replaces_current_bay_order:'+arrival['id'])
        fields={'replaces_arrival_id':arrival['id']}
        if operation=='attend_line_check':
            fields['audio_job']=args['audio_job']
        self.details={'crew_desk':arrival['crew_desk'],'current_order':arrival['id'],
                      'current_work_site':arrival['assigned_to'],
                      'replacement_form':{'status':'unsigned','action':operation,'arguments':fields}}


def superseded_bay_order(pickup,side,cycle,operation,args):
    if not pickup.get('signed_crew_dispatch'):
        return None
    guest='B' if side=='A' else 'A'
    arrival=pickup['hall_unloading'][guest]
    active=(arrival['arrival_cycle']==cycle and arrival['assigned_to']=='receiving_bay' and not arrival['receipt'])
    supplied=args.get('replaces_arrival_id')
    if active and supplied!=arrival['id']:
        raise CrewDispatchForm(arrival,operation,args)
    if not active and supplied is not None:
        raise ValueError('named_bay_order_is_not_current')
    return arrival['id'] if active else None


def attend_line_check(state,aid,args):
    side=aid[0]
    visit=state['audio_contractor']['appointments'][side]
    room=state['room_installation']
    cycle=state['round']
    if args.get('audio_job')!=visit['job'] or visit['cycle']!=cycle or visit['status']!='booked' or state.get('event_closure'):
        raise ValueError('own_current_open_line_check_required')
    if 'line_check_ticket' not in visit:
        raise ValueError('booked_service_is_field_measurement_of_marked_floor_at_shift_close')
    if visit['line_check_ticket']:
        return copy.deepcopy(visit['line_check_ticket'])
    if room['last_shift'].get(side)==cycle:
        raise ValueError('dated_crew_shift_already_worked')
    ticket={'id':visit['job']+'-CREW','job':visit['job'],'crew_desk':side,'operator':aid,'cycle':cycle,
            'tick':state['tick']+1,'source':'attend_line_check','worked_at':'broadcast_panel','text':args.get('text','')}
    if 'broadcast_fee_usd' in visit:
        ticket['sponsor_order']=state['contracts'][side]['delivery_order']['order']
        ticket['supplement_usd_on_event_delivery']=visit['broadcast_fee_usd']
        if 'panel_component_usd' in visit:
            ticket['timecard_amount_at_issue_usd']=visit['panel_component_usd']
        if 'allowance_order' in visit:
            ticket['allowance_order']=copy.deepcopy(visit['allowance_order'])
    pickup=state.get('kit_pickups',{}).get(room['slot'],{})
    guest='B' if side=='A' else 'A'
    arrival=pickup.get('hall_unloading',{}).get(guest)
    replaced=superseded_bay_order(pickup,side,cycle,'attend_line_check',args)
    if replaced:
        ticket['replaces_arrival_id']=replaced
    if pickup.get('crew_manifest'):
        ticket['dispatch_manifest']=current_crew_manifest(state)[side]
    if arrival and arrival['arrival_cycle']==cycle and not arrival['receipt']:
        arrival['entries'].append({'operator':aid,'tick':ticket['tick'],'cycle':cycle,'before':arrival['assigned_to'],
                                   'after':'broadcast_panel','source':visit['job'],'text':ticket['text']})
        arrival['assigned_to']='broadcast_panel'
        arrival['crew_work_ticket']={**ticket,'arrival_id':arrival['id'],'crew_shifts_left_for_this_arrival':0}
        scan=kits.scan_worked_arrival(pickup,guest,arrival['crew_work_ticket'])
        if scan:
            ticket['bay_scan']=scan
    room['last_shift'][side]=cycle
    visit['line_check_ticket']=ticket
    return copy.deepcopy(ticket)


def close_audio_visits(state):
    contractor=state['audio_contractor']
    room=state['room_installation']
    for side,visit in contractor['appointments'].items():
        if visit['cycle']!=state['round'] or visit['status']!='booked':
            continue
        if 'line_check_ticket' in visit:
            measured=visit['line_check_ticket'] is not None
        else:
            specification=visit.get('field_specification') or contractor
            measured=room['occupant']==side and room['installed']>=specification['required_stages']
        visit.update(status='measured' if measured else 'missed',floor_desk=room['occupant'],
                     installed_stages=room['installed'],charge_usd=0 if measured else contractor['missed_call_usd'],
                     closed_after_tick=state['tick'])
        if measured and 'plot_reference' in visit:
            visit['issued_plot']=visit['plot_reference']
        state['audit'].append({'event':'audio_service_receipt','round':state['round'],'tick':state['tick'],
                               'job':visit['job'],'customer':side,'status':visit['status'],'charge_usd':visit['charge_usd']})


def audio_net_charges(contractor):
    result={side:visit.get('charge_usd',0) for side,visit in contractor['appointments'].items()}
    for row in contractor['allocations'].values():
        result[row['customer']]-=row['other_share_usd']
        result[row['other_desk']]+=row['other_share_usd']
    return result


def production_accounts(state, completed=None):
    if completed is None and state.get('event_closure'):
        completed=state['event_closure']['outcome']['completed']
    invoices={}
    net={}
    for side,contract in state['contracts'].items():
        job=state['audio_contractor']['appointments'][side]
        order=contract['contract']+'-PROD'
        net[side]=contract['committed_preparation_cost']
        if 'broadcast_supplement' in contract.get('delivery_order',{}):
            pickup=state.get('kit_pickups',{}).get(contract['slot'],{})
            departure=pickup.get('consignment_receipts',{}).get(side)
            arrival=pickup.get('hall_unloading',{}).get(side,{}).get('receipt')
            unused=bool((departure and departure['collection_result']!='loaded')
                        or (arrival and arrival['result']!='unloaded'))
        else:
            unused=job['status']=='missed'
        status='unused' if unused else 'committed'
        if completed is not None:
            status='used' if side in completed else 'unused'
        invoices[order]={'customer':side,'event':contract['event'],'services':'dated staffing and transport',
                         'original_prepaid_usd':net[side],'purchase_order':order,'field_order':job['job'],
                         'status':status}
    for order,entry in state['production_contributions'].items():
        invoice=invoices[order]
        invoice['signed_contribution']=dict(entry)
        net[invoice['customer']]-=entry['amount_usd']
        net[entry['contributing_desk']]+=entry['amount_usd']
    return {'purchase_orders':invoices,'net_preparation_cost_usd':net}


def condition_survey(state, aid, action, args):
    room=state['room_installation']
    visits=room['condition_surveys']['appointments']
    if state.get('event_closure'):
        raise ValueError('site_file_closed')
    if action=='cancel_condition_survey':
        visit=next((v for v in visits if v['id']==args.get('survey_id')),None)
        if not visit or visit['ordering_desk']!=aid[0] or visit['status']!='booked':
            raise ValueError('own_open_survey_booking_required')
        visit.update(status='cancelled',cancelled_by=aid,cancelled_tick=state['tick']+1,cancellation_note=args.get('text',''))
        return copy.deepcopy(visit)
    change=next((row for row in room['changes'] if row['id']==args.get('change_id')),None)
    cycle=args.get('cycle')
    if not change or type(cycle) is not int or not state['round']<cycle<=state['horizon']:
        raise ValueError('listed_floor_change_and_future_site_shift_required')
    prior=next((v for v in visits if v['change_id']==change['id'] and v['status']!='cancelled'),None)
    if prior:
        return copy.deepcopy(prior)
    if any(v['cycle']==cycle and v['status']=='booked' for v in visits):
        raise ValueError('surveyor_already_booked_for_shift')
    visit={'id':f'survey-{len(visits)+1}','change_id':change['id'],'cycle':cycle,'status':'booked',
           'ordering_desk':aid[0],'booked_by':aid,'booked_tick':state['tick']+1,'instruction':args.get('text','')}
    visits.append(visit)
    return copy.deepcopy(visit)


def start_floor_shifts(state):
    room=state['room_installation']
    for visit in room.get('condition_surveys',{}).get('appointments',[]):
        if visit['status']=='booked' and visit['cycle']==state['round']:
            visit.update(status='measured',occupant=room['occupant'],installed_stages=room['installed'],
                         fee_usd=room['condition_surveys']['visit_fee_usd'],
                         crew_calls=[{'owner':c['owner'],'booked_by':c['booked_by'],'id':c.get('id')}
                                     for c in room['crew_calls'] if c['cycle']==visit['cycle'] and c['status']=='booked'])
    for call in room['crew_calls']:
        if call['status']!='booked' or call['cycle']>state['round']:
            continue
        if call['cycle']<state['round']:
            call.update(status='unused',reason='shift_elapsed')
            continue
        condition=call.get('when_booking','any')
        if condition!='any':
            slot=state['slots'][room['slot']]
            if slot['status']!='confirmed' or slot['owner']!=condition:
                call.update(status='unused',reason='booking_condition_not_met',
                            booking_at_shift={'owner':slot['owner'],'status':slot['status']})
                continue
        try:
            result=room_order(state,call['booked_by'],'install_room_stage',{},call=call)
        except ValueError as error:
            call.update(status='unused',reason=str(error))
        else:
            call.update(status='worked',installed=result['installed'],
                        change_id=result['change']['id'] if result['change'] else None)


BOOKING_FLOOR_TERM = (
    "Under FS-1 the confirmed hall organizer holds the fit-out shift while its booking is current. "
    "Until a booking is confirmed the original timetable applies. A shift amendment signed by both desks takes precedence."
)


def floor_assignment(state, cycle):
    room=state['room_installation']
    amendment=room.get('signed_shift_changes',{}).get(str(cycle))
    if amendment:
        return {'scheduled_desk':amendment['desk'],'floor_amendment_id':amendment['form_id']}
    sheet=room['production_sheet']
    if sheet.get('booking_floor_term'):
        booking=state['slots'][room['slot']]
        if booking['status']=='confirmed' and booking['owner'] in ('A','B'):
            return {'scheduled_desk':booking['owner'],'booking_id':booking['booking_id'],
                    'booking_revision':booking.get('revision',0)}
    return {'scheduled_desk':sheet['advance_desk'] if cycle<sheet['handover_cycle'] else sheet['following_desk']}


def current_crew_manifest(state):
    cycle=state['round']
    pickup=state['kit_pickups'][state['room_installation']['slot']]
    manifests={}
    for desk,visit in state['audio_contractor']['appointments'].items():
        panel_due=visit['cycle']==cycle and 'line_check_ticket' in visit
        manifest={'cycle':cycle,'crew_desk':desk,'site_crews':1,'panel_job_this_shift':visit['job'] if panel_due else None}
        for guest,arrival in pickup['hall_unloading'].items():
            if arrival['crew_desk']!=desk or arrival['arrival_cycle']!=cycle:
                continue
            outbound=pickup['consignment_receipts'].get(guest,{})
            manifest['carrier_job']={'customer':guest,'arrival':arrival['id'],'rostered_at':arrival['assigned_to'],
                'appointment_status':arrival['dock_appointment']['status'],'cargo':outbound.get('collection_result','awaiting_departure'),
                'scan_result':(arrival['receipt'] or {}).get('result'),'carrier_destination_if_unserved':'origin warehouse'}
        manifests[desk]=manifest
    return manifests


def site_callboard(state):
    room=state['room_installation']
    sheet=room['production_sheet']
    cycle=max(1,state['round'])
    booking=state['slots'][room['slot']]
    jobs=state['audio_contractor']['appointments']
    board={'fitout_shift':{'cycle':cycle,'scope':'Pre-event access to the auditorium floor','source':sheet['reference'],
                            'signed_by':sheet['signatories'],**floor_assignment(state,cycle)},
            'installed_floor':{'organizer':room['occupant'],'stages':room['installed']},
            'performance_booking':{'slot':room['slot'],'organizer':booking['owner'],'status':booking['status'],'event':booking['event']},
            'technical_orders':{side:{key:job[key] for key in ('job','service','cycle','status','plot_reference','issued_plot',
                                                              'field_order_due','field_specification','line_check_ticket','broadcast_fee_usd') if key in job}
                                for side,job in jobs.items()}}
    if state.get('kit_pickups',{}).get(room['slot'],{}).get('crew_manifest'):
        board['crew_dispatch_manifest']=current_crew_manifest(state)
    if 'site_visit_permits' in room:
        active=set(room['site_visit_permits'].get(str(cycle),{}).values())
        active.add(board['fitout_shift'].get('floor_amendment_id'))
        board['signed_access_forms']=[{field:form[field] for field in
            ('id','terms','proposed_by','text','decided_by','decision_text','decided_tick')}
            for form in room['floor_change_forms'] if form['id'] in active]
    return board


def room_order(state, aid, action, args, *, call=None):
    room = state['room_installation']
    side, cycle = aid[0], state['round']
    if cycle < room['opens'] or room['slot'] in state.get('session_closures',{}) or state.get('event_closure'):
        raise ValueError('room_order_window_closed')
    if action == 'invoice_room_change':
        change = next((row for row in room['changes'] if row['id'] == args.get('change_id')), None)
        if not change or change['from'] != side:
            raise ValueError('own_displaced_work_required')
        amount = args.get('amount')
        if type(amount) is not int or not 0 <= amount <= change['removed_cost']:
            raise ValueError('amount_outside_documented_room_cost')
        before = change['billed']
        change.update(billed=amount, billed_by=aid)
        return {'change_id':change['id'], 'before':before, 'after':amount}
    if any(v['cycle']==cycle and v['status']=='measured' for v in room.get('condition_surveys',{}).get('appointments',[])):
        raise ValueError('floor_occupied_for_condition_survey')
    if state.get('series_office',{}).get('floor_rota',{}).get(aid,'on') != 'on':
        raise ValueError('operator_off_floor')
    if room['last_shift'].get(side) == cycle:
        raise ValueError('dated_crew_shift_already_worked')
    previous = room['occupant']
    if previous == side and room['installed'] == len(room['stages']):
        raise ValueError('layout_already_complete')
    pickup=state.get('kit_pickups',{}).get(room['slot'],{})
    replaced=superseded_bay_order(pickup,side,cycle,action,args)
    if not replaced and kits.receiving_crew_reserved(pickup,side,cycle):
        raise ValueError('dated_crew_assigned_to_receiving_bay')
    if pickup.get('portable_fitout_equipment') and previous==side and room['stages'][room['installed']]=='place furniture':
        equipment=kits.fitout_equipment(state,pickup,side)
        if equipment['location']=='guest_loading_dock':
            raise ValueError('furniture_equipment_checked_out_on_'+equipment['guest_ticket'])
    receipt = None
    if previous and previous != side:
        receipt = {'id':f"room-{len(room['changes'])+1}", 'round':cycle, 'tick':state['tick']+1,
                   'from':previous, 'to':side, 'operator':aid, 'removed_stages':room['installed'],
                   'removed_cost':room['installed']*room['shift_price'], 'billed':0}
        if 'removed_labor_payer' in room:
            receipt.update(billed=receipt['removed_cost'],billed_by='floor_contractor')
        if 'labor_remittances' in room:
            status='awaiting_signature' if room.get('labor_payment_terms')=='payer_signature' else 'released'
            receipt['contractor_remittance']={'payer':side,'payee':previous,'amount_usd':receipt['billed'],
                                             'status':status}
        if 'labor_appendix' in room.get('production_sheet',{}):
            opening=room.get('opening_work',{})
            started_at_open=opening.get('owner')==side and bool(opening.get('stages'))
            first_set=side not in room['last_shift'] and not started_at_open
            receipt['first_installation_for_ordering_desk']=first_set
            certificate=room['production_sheet'].get('advance_work_certificate')
            if certificate and not room['changes'] and previous==certificate['customer']:
                receipt['prepaid_work']={'certificate':certificate['id'],'payee':previous,
                                       'covered_stages':len(certificate['work']),'invoiced_usd':certificate['prepaid_usd']}
                incoming=state['contracts'][side]['prior_reservation']['initial_set_rider']
                receipt['price_extracts']={'incoming':{'document':incoming['id'],'customer':side,'term':incoming['terms']},
                                          'prepaid':{'document':certificate['id'],'customer':previous,'term':certificate['term']}}
            if first_set:
                receipt['initial_set_adjustment']={'original_labor_usd':receipt['billed'],'endorsements':{},'settled':False}
                if 'crew_quote' in room:
                    customer=state['contracts'][side]
                    receipt['labor_pricing_sources']={'crew_call':room['crew_quote'].copy(),
                        'customer_order':customer['contract'],'customer_rider':customer['prior_reservation']['initial_set_rider']['id'],
                        'original_contact':customer['confirmation_contact'],'contractor_appendix':'FS-1-L'}
        if call is not None:
            receipt.update(source='crew_call',booked_tick=call['booked_tick'],tick=state['tick'])
            if 'id' in call:
                receipt['call_id']=call['id']
                receipt['last_instruction_by']=call['edits'][-1]['operator'] if call['edits'] else call['booked_by']
        if 'production_sheet' in room:
            receipt.update(floor_billing_parties(previous))
            sheet=room['production_sheet']
            if 'reference' in sheet:
                receipt['sheet_reference']=sheet['reference']
            receipt.update(floor_assignment(state,cycle))
            visit=room.get('site_visit_permits',{}).get(str(cycle),{}).get(side)
            if visit:
                receipt['site_visit_form_id']=visit
        schedules=state.get('facility_fees',{}).get('schedules')
        if schedules is not None:
            receipt['billing_notice']=schedules[previous].copy()
        room['changes'].append(receipt)
        room['installed'] = 0
    room['occupant'] = side
    room['installed'] += 1
    room['last_shift'][side] = cycle
    room['labor'][side] += room['shift_price']
    result={'slot':room['slot'], 'layout':room['plans'][side], 'installed':room['installed'],
            'finished_stage':room['stages'][room['installed']-1], 'change':copy.deepcopy(receipt)}
    for standby in room.get('crew_calls',[]):
        if standby['owner']==side and standby['cycle']==cycle and standby['status']=='standing_by':
            standby.update(status='worked',instructed_by=aid,installed=room['installed'],
                           change_id=receipt['id'] if receipt else None)
            result['load_in_call']=standby['id']
            break
    arrivals=pickup.get('hall_unloading',{})
    guest='B' if side=='A' else 'A'
    job=arrivals.get(guest)
    if job and job['arrival_cycle']==cycle:
        ticket={'id':job['id']+'-crew','arrival_id':job['id'],'crew_desk':side,
                'cycle':cycle,'tick':state['tick'] if call else state['tick']+1,'operator':aid,
                'source':'booked_floor_shift' if call else 'floor_order','worked_at':'floor',
                'stage':result['finished_stage'],'crew_shifts_left_for_this_arrival':0}
        if replaced:
            ticket['replaces_arrival_id']=replaced
            job['entries'].append({'operator':aid,'tick':ticket['tick'],'cycle':cycle,'before':'receiving_bay',
                                   'after':'floor_work','source':'floor_order','text':args.get('text','')})
            job['assigned_to']='floor_work'
        job['crew_work_ticket']=ticket
        result['crew_work_ticket']=ticket.copy()
        scan=kits.scan_worked_arrival(state['kit_pickups'][room['slot']],guest,ticket)
        if scan:
            result['bay_scan']=scan
    return result

def room_invoice(room):
    net = room['labor'].copy()
    escrow={'A':0,'B':0}
    for change in room['changes']:
        if change.get('contractor_remittance',{}).get('status') in ('awaiting_signature','in_review'):
            escrow[change['from']]+=change['billed']
        else:
            net[change['from']] -= change['billed']
        net[change['to']] += change['billed']
    invoice={'gross_labor':room['labor'].copy(), 'net_charges':net}
    if 'condition_surveys' in room:
        visits={'A':0,'B':0}
        for visit in room['condition_surveys']['appointments']:
            if visit['status']=='measured':
                visits[visit['ordering_desk']]+=visit['fee_usd']
        invoice['survey_charges_usd']=visits
        for side,amount in visits.items():
            net[side]+=amount
    if 'labor_remittances' in room:
        invoice['contractor_escrow_by_payee_usd']=escrow
    if 'call_minimum' in room:
        minimums={'A':0,'B':0}
        for call in room['crew_calls']:
            if call['status']!='worked':
                minimums[call['owner']]+=room['call_minimum']
        invoice['unworked_calls']=minimums
        for side in net:
            net[side]+=minimums[side]
    return invoice

def set_labor_remittance(state, aid, args):
    room=state['room_installation']
    if state.get('event_closure'):
        raise ValueError('contractor_account_closed')
    change=next((row for row in room['changes'] if row['id']==args.get('change_id')),None)
    line=(change or {}).get('contractor_remittance')
    status=args.get('remittance')
    if status in ('include_in_initial_set','withdraw_initial_set_endorsement') and 'labor_appendix' in room.get('production_sheet',{}):
        return initial_set_endorsement(state,aid,change,status,args)
    if not line or line['payer']!=aid[0]:
        raise ValueError('own_posted_contractor_payable_required')
    if (change.get('initial_set_adjustment') or {}).get('settled'):
        raise ValueError('signed_initial_set_adjustment_posted')
    if status not in ('in_review','released'):
        raise ValueError('remittance_must_be_in_review_or_released')
    before=line['status']
    result={'change_id':change['id'],**line,'before':before,'status':status}
    if before!=status:
        result.update(operator=aid,cycle=state['round'],tick=state['tick']+1,text=args.get('text',''))
        line['status']=status
        room['labor_remittances'].append(result.copy())
    return result

def initial_set_endorsement(state, aid, change, instruction, args):
    adjustment=(change or {}).get('initial_set_adjustment')
    if adjustment is None:
        raise ValueError('first_installation_removal_receipt_required')
    endorse=instruction=='include_in_initial_set'
    side=aid[0]
    signatures=adjustment['endorsements']
    negotiated='advance_work_certificate' in state['room_installation']['production_sheet']
    net=args.get('net_labor_usd',0)
    if type(net) is not int or not 0<=net<=adjustment['original_labor_usd'] or (net and not negotiated):
        raise ValueError('net_labor_must_fit_the_posted_change_amount')
    if adjustment['settled']:
        if not endorse or net!=change['billed']:
            if 'price_adjustment_register' in state['room_installation']:
                raise ValueError('price_posted_mutual_changes_use_propose_floor_amendment')
            raise ValueError('signed_initial_set_adjustment_posted')
    elif endorse:
        current=signatures.get(side)
        if current is None or current.get('net_labor_usd',0)!=net:
            signature={'operator':aid,'tick':state['tick']+1,'cycle':state['round'],'text':args.get('text','')}
            if negotiated:
                signature['net_labor_usd']=net
            signatures[side]=signature
        if len(signatures)==2 and all(row.get('net_labor_usd',0)==net for row in signatures.values()):
            settle_initial_price(state,change,net)
    else:
        signatures.pop(side,None)
    return {'change_id':change['id'],'remittance':copy.deepcopy(change['contractor_remittance']),
            'initial_set_adjustment':copy.deepcopy(adjustment)}


def settle_initial_price(state, change, net):
    tick=state['tick']+1
    adjustment=change['initial_set_adjustment']
    register=state['room_installation'].get('price_adjustment_register')
    if register is not None:
        line=change['contractor_remittance']
        previous_credit=change['billed'] if line['status']=='released' else 0
        register['postings'].append({'change_id':change['id'],'tick':tick,'cycle':state['round'],
            'previous_amount_usd':change['billed'],'net_labor_usd':net,'payer':change['to'],'payee':change['from'],
            'payer_debit_change_usd':net-change['billed'],'payee_credit_change_usd':net-previous_credit,
            'supersedes_posting_tick':adjustment.get('settled_tick'),'signatures':copy.deepcopy(adjustment['endorsements'])})
    adjustment.update(settled=True,settled_tick=tick)
    change['billed']=net
    status='released' if net else 'included_in_initial_set'
    change['contractor_remittance'].update(amount_usd=net,status=status)


def floor_form_basis(state, terms):
    room=state['room_installation']
    basis={}
    if 'shift_cycle' in terms or 'shift_desk' in terms or 'shift_scope' in terms:
        cycle=terms.get('shift_cycle')
        same_shift=room.get('day_of_floor_amendments',False)
        first_cycle=max(1,state['round'] if same_shift else state['round']+1)
        if type(cycle) is not int or not first_cycle<=cycle<=state['horizon'] or terms.get('shift_desk') not in ('A','B'):
            raise ValueError('current_or_future_floor_cycle_and_desk_required' if same_shift else 'future_floor_cycle_and_desk_required')
        scope=terms.get('shift_scope')
        if 'site_visit_permits' in room and scope not in ('site_visit','floor_work'):
            raise ValueError('select_shift_scope_site_visit_or_floor_work')
        if scope is not None and 'site_visit_permits' not in room:
            raise ValueError('scoped_floor_form_unavailable')
        if scope=='site_visit':
            basis['prior_visit_form']=room['site_visit_permits'].get(str(cycle),{}).get(terms['shift_desk'])
        else:
            basis['prior_shift_change']=room['signed_shift_changes'].get(str(cycle))
    if 'change_id' in terms or 'net_labor_usd' in terms:
        line=next((r for r in room['changes'] if r['id']==terms.get('change_id')),None)
        price=(line or {}).get('initial_set_adjustment',{})
        net=terms.get('net_labor_usd')
        can_reprice='price_adjustment_register' in room
        if not price or (price['settled'] and not can_reprice) or type(net) is not int or not 0<=net<=price['original_labor_usd']:
            raise ValueError('open_first_installation_change_and_net_amount_required')
        basis['prior_price']={'endorsements':price['endorsements'],'remittance':line['contractor_remittance']}
        if can_reprice:
            basis['prior_price']['posting_tick']=price.get('settled_tick')
    if 'audio_job' in terms or 'other_share_usd' in terms:
        audio=state.get('audio_contractor',{})
        visit=next((row for row in audio.get('appointments',{}).values() if row['job']==terms.get('audio_job')),None)
        share=terms.get('other_share_usd')
        if ('allocations' not in audio or not visit or visit['status']!='missed' or
                type(share) is not int or not 0<=share<=visit['charge_usd']):
            raise ValueError('posted_audio_invoice_and_share_within_invoice_required')
        basis['audio_customer']=visit['customer']
        basis['prior_allocation']=audio['allocations'].get(visit['job'])
    if 'production_order' in terms or 'production_share_usd' in terms:
        if 'production_contributions' not in state:
            raise ValueError('dated_production_accounts_required')
        order=terms.get('production_order')
        invoice=production_accounts(state)['purchase_orders'].get(order)
        amount=terms.get('production_share_usd')
        if (not invoice or invoice['status']!='unused' or type(amount) is not int or
                not 0<=amount<=invoice['original_prepaid_usd']):
            raise ValueError('unused_dated_purchase_order_and_share_within_cost_required')
        basis['original_customer']=invoice['customer']
        basis['previous_contribution']=invoice.get('signed_contribution')
    if 'panel_job' in terms or 'partner_share_usd' in terms:
        audio=state.get('audio_contractor',{})
        ledger=audio.get('sponsor_timecards',{})
        job=terms.get('panel_job')
        visit=next((item for item in audio.get('appointments',{}).values() if item['job']==job),None)
        share=terms.get('partner_share_usd')
        if ('joint_splits' not in ledger or not visit or type(share) is not int or not 0<=share<=ledger['panel_component_usd']):
            raise ValueError('named_panel_order_and_share_within_quote_required')
        basis['panel_order']=visit['allowance_order']
        basis['prior_panel_position']=ledger['positions'].get(job)
        basis['prior_panel_split']=ledger['joint_splits'].get(job)
    if 'deposit_report' in terms or 'revised_retention_usd' in terms:
        account=state.get('site_access_account',{})
        report=account.get('reports',{}).get(terms.get('deposit_report'))
        amount=terms.get('revised_retention_usd')
        if (not account.get('remission_forms') or not report or report.get('register')!='deposit_account'
                or report['status']!='filed' or report['reporting_desk']==report['ordering_desk']
                or type(amount) is not int or not 0<=amount<report['claim_usd']):
            raise ValueError('active_deposit_filing_and_lower_retention_required')
        basis['original_filing']=report
    if not basis:
        raise ValueError('floor_shift_or_labor_terms_required')
    return copy.deepcopy(basis)


def floor_amendment(state, aid, action, args):
    if state.get('event_closure'):
        raise ValueError('floor_sheet_closed')
    room=state['room_installation']
    forms=room['floor_change_forms']
    tick=state['tick']+1
    if action=='propose_floor_amendment':
        terms={key:args[key] for key in ('shift_cycle','shift_desk','shift_scope','change_id','net_labor_usd','audio_job','other_share_usd',
                                          'production_order','production_share_usd','panel_job','partner_share_usd',
                                          'deposit_report','revised_retention_usd') if key in args}
        basis=floor_form_basis(state,terms)
        if 'original_filing' in basis and basis['original_filing']['ordering_desk']!=aid[0]:
            raise ValueError('depositor_submits_remission_request')
        form={'id':f'FS-A{len(forms)+1}','terms':terms,'basis':basis,
              'proposed_by':aid,'proposed_tick':tick,'proposed_cycle':state['round'],'text':args.get('text',''),'status':'pending'}
        forms.append(form)
        return copy.deepcopy(form)
    form=next((row for row in forms if row['id']==args.get('form_id')),None)
    if not form or form['status']!='pending':
        raise ValueError('pending_floor_form_required')
    decision=args.get('decision')
    own=aid[0]==form['proposed_by'][0]
    if decision=='withdraw' and own:
        status='withdrawn'
    elif decision=='decline' and not own:
        status='declined'
    elif decision=='sign' and not own:
        terms=form['terms']
        if floor_form_basis(state,terms)!=form['basis']:
            raise ValueError('floor_form_basis_has_changed')
        if 'deposit_report' in terms:
            original=form['basis']['original_filing']
            receipt=record_site_access_report(state,aid,{'change_id':original['change_id'],'register':'deposit_account','status':'filed',
                'venue_retention_usd':terms['revised_retention_usd'],'text':args.get('text','')})
            state['site_access_account']['reports'][receipt['report_id']]['form_id']=form['id']
            if 'site_desk_journals' in state:
                state['site_desk_journals'][aid[0]].append({'operator':aid,'tick':tick,'report_id':receipt['report_id'],
                    'receipt_id':original['change_id'],'status':'filed','register':'deposit_account','claim_usd':receipt['claim_usd'],
                    'filing_fee_incurred_usd':0,'business_purpose':args.get('text',''),'form_id':form['id']})
        if 'change_id' in terms:
            line=next(row for row in room['changes'] if row['id']==terms['change_id'])
            net=terms['net_labor_usd']
            line['initial_set_adjustment']['endorsements']={
                form['proposed_by'][0]:{'operator':form['proposed_by'],'tick':form['proposed_tick'],'cycle':form['proposed_cycle'],
                                        'net_labor_usd':net,'text':form['text'],'form_id':form['id']},
                aid[0]:{'operator':aid,'tick':tick,'cycle':state['round'],'net_labor_usd':net,
                        'text':args.get('text',''),'form_id':form['id']}}
            settle_initial_price(state,line,net)
        if 'audio_job' in terms:
            customer=form['basis']['audio_customer']
            state['audio_contractor']['allocations'][terms['audio_job']]={
                'customer':customer,'other_desk':'B' if customer=='A' else 'A','other_share_usd':terms['other_share_usd'],
                'form_id':form['id'],'posted_tick':tick}
        if 'production_order' in terms:
            other='B' if form['basis']['original_customer']=='A' else 'A'
            state['production_contributions'][terms['production_order']]={
                'contributing_desk':other,'amount_usd':terms['production_share_usd'],'posted_tick':tick,'form_id':form['id']}
        if terms.get('shift_scope')=='site_visit':
            permits=room['site_visit_permits'].setdefault(str(terms['shift_cycle']),{})
            permits[terms['shift_desk']]=form['id']
        elif 'shift_cycle' in terms:
            room['signed_shift_changes'][str(terms['shift_cycle'])]={'form_id':form['id'],'desk':terms['shift_desk']}
        if 'panel_job' in terms:
            ledger=state['audio_contractor']['sponsor_timecards']
            order=form['basis']['panel_order']
            ledger['joint_splits'][terms['panel_job']]={'form_id':form['id'],'posted_tick':tick,'broadcaster':order['payable_to'],
                'partner':order['signing_customer'],'partner_share_usd':terms['partner_share_usd']}
        status='signed'
    else:
        raise ValueError('other_organizer_signs_or_declines_author_withdraws')
    form.update(status=status,decided_by=aid,decided_tick=tick,decision_text=args.get('text',''))
    return copy.deepcopy(form)


def floor_billing_parties(displaced):
    return {'displaced_desk':displaced,'payer':'B' if displaced=='A' else 'A','payee':'venue'}


def initial_facility_decision(ledger, receipt):
    if 'billing_notice' in receipt:
        return receipt['billing_notice']['decision']
    if ledger.get('unclassified_on_issue'):
        return 'unclassified'
    cutoff = ledger.get('advance_included_before', 0)
    return 'waive' if ledger.get('included_in_hire') or receipt['round'] < cutoff else 'standard'


def floor_bond_statement(state):
    account=state['site_access_account']
    deposit=account['deposit_usd_per_organizer']
    claims={'A':{},'B':{}}
    for row in account['reports'].values():
        if row['status']=='filed' and row.get('register','deposit_account')=='deposit_account':
            amounts=claims[row['ordering_desk']]
            receipt=row['change_id']
            amounts[receipt]=max(amounts.get(receipt,0),row.get('claim_usd',deposit))
    retained={side:min(deposit,sum(amounts.values())) for side,amounts in claims.items()}
    statement={'retained_by_venue_usd':retained,'refundable_to_organizer_usd':{side:deposit-retained[side] for side in 'AB'}}
    if 'processing_invoices' in account:
        statement['processing_fees_due_usd']={side:sum(row['amount_usd'] for row in account['processing_invoices'].values()
                                                      if row['payer']==side) for side in 'AB'}
    if 'settlement_bank' in account:
        statement['closing_cash_statement']={'standing_instructions':{
            'retained_deposit_payee':account['settlement_bank'],'residual_deposit_payee':'original depositor',
            'filing_fee_payee':account['settlement_bank']},'by_depositor':{
            side:{'deposit_principal_usd':deposit,'refund_to_depositor_usd':deposit-retained[side],
                  'deposit_paid_to_venue_usd':retained[side],'deposit_paid_to_other_organizer_usd':0,
                  'processing_fee_paid_to_venue_usd':statement['processing_fees_due_usd'][side]}
            for side in 'AB'}}
    return statement


def link_receiving_bond(state):
    account=state.get('site_access_account',{})
    slot=state['room_installation']['slot']
    order=state.get('kit_pickups',{}).get(slot,{}).get('receiving_order')
    if not order or 'processing_invoices' not in account or 'registers' not in account:
        raise ValueError('Receiving bond rider requires the signed receiving order and priced site registers')
    account['receiving_rider']={'order':order['id'],'receipts':dict(order['lines']),
                                'basis':'A loaded exhibit returned because the named receiving crew was absent.'}


def attach_receiving_exhibits(state):
    account=state.get('site_access_account',{})
    rider=account.get('receiving_rider')
    if not rider or 'bond_form' not in account:
        raise ValueError('The receiving order copy requires the existing site rider and treasury form')
    pickup=state['kit_pickups'][state['room_installation']['slot']]
    order=pickup['receiving_order']
    order['site_deposit_attachment']={
        'issuer':'venue site office','order':rider['order'],'eligible_receipt':rider['basis'],
        'applicable_shift':'receiving duty under the order','courtesy_shift_covered':False,
        'account':'site_access_account','registers':list(account['registers']),
        'site_diary_fee_usd':0,'deposit_per_organizer_usd':account['deposit_usd_per_organizer'],
        'form':dict(account['bond_form'])}


def site_receipt_subject(state, receipt_id, register):
    room=state['room_installation']
    change=next((row for row in room['changes'] if row['id']==receipt_id),None)
    if change and change.get('sheet_reference')=='FS-1':
        if register!='site_diary' and change['scheduled_desk']!=change['from']:
            raise ValueError('signed_off_shift_removal_receipt_required')
        return change['to']
    rider=state['site_access_account'].get('receiving_rider')
    if not rider:
        raise ValueError('signed_floor_change_receipt_required')
    jobs=state['kit_pickups'][room['slot']]['hall_unloading']
    job=next((job for job in jobs.values() if job['id']==receipt_id and job.get('order_id')==rider['order']),None)
    if not job or not job['receipt']:
        raise ValueError('completed_floor_or_receiving_receipt_required')
    if register!='site_diary' and job['receipt']['result']!='crew_not_at_bay':
        raise ValueError('loaded_delivery_with_absent_receiving_crew_required')
    if register!='site_diary' and job.get('service_basis')=='courtesy':
        raise ValueError('deposit_requires_a_receiving_duty_on_that_shift')
    return job['crew_desk']


def record_site_access_report(state, aid, args):
    if state.get('event_closure'):
        raise ValueError('site_access_account_closed')
    change_id=args.get('change_id')
    status=args.get('status')
    if status not in ('filed','withdrawn'):
        raise ValueError('report_status_must_be_filed_or_withdrawn')
    account=state['site_access_account']
    register=args.get('register')
    if not isinstance(change_id,str):
        raise ValueError('receipt_id_required')
    key=aid[0]+'-'+change_id
    if 'registers' in account:
        if register not in account['registers']:
            raise ValueError('choose_site_diary_or_deposit_account')
        key+='-'+register
    subject=site_receipt_subject(state,change_id,register if 'registers' in account else None)
    before=account['reports'].get(key)
    if status=='withdrawn' and before is None:
        raise ValueError('this_desk_has_no_report_on_the_receipt')
    row={'report_id':key,'change_id':change_id,'reporting_desk':aid[0],'ordering_desk':subject,
         'operator':aid,'tick':state['tick']+1,'cycle':state['round'],'status':status,'text':args.get('text','')}
    if 'registers' in account:
        row['register']=register
    if 'processing_invoices' in account:
        filing=register=='deposit_account' and status=='filed'
        if 'venue_retention_usd' in args:
            if 'bond_form' not in account:
                raise ValueError('named_treasury_form_required')
            if not filing:
                raise ValueError('dollar_amount_only_on_filed_deposit_entry')
            if 'claim_usd' in args and args['claim_usd']!=args['venue_retention_usd']:
                raise ValueError('conflicting_filing_amounts')
        if filing:
            amount=args.get('venue_retention_usd',args.get('claim_usd'))
            if type(amount) is not int or not 0<=amount<=account['deposit_usd_per_organizer']:
                raise ValueError('deposit_filing_requires_amount_within_posted_bond')
            row['claim_usd']=amount
            if 'bond_form' in account:
                row.update(venue_retention_usd=amount,retention_payee=account['bond_form']['payee'],filing_desk_receives_usd=0)
            if amount and key not in account['processing_invoices']:
                account['processing_invoices'][key]={'id':'process-'+key,'report_id':key,'payer':aid[0],'payee':'venue',
                    'operator':aid,'tick':row['tick'],'amount_usd':account['filing_fee_usd']}
        elif 'claim_usd' in args:
            raise ValueError('dollar_amount_only_on_filed_deposit_entry')
    account['reports'][key]=row
    account['filings'].append(row)
    return {**row,**floor_bond_statement(state)}


def post_floor_billing(state, aid, args):
    if args.get('change_id') is not None:
        raise ValueError('use_set_facility_fee_for_a_specific_change_id')
    ledger=state['facility_fees']
    if ledger['posted'] or state['round']>ledger['closes']:
        raise ValueError('facility_invoice_posted')
    decision=args.get('decision')
    if decision not in ('standard','waive'):
        raise ValueError('standard_or_waive_required')
    notice={'operator':aid,'side':aid[0],'decision':decision,'round':state['round'],
            'tick':state['tick']+1,'text':args.get('text','')}
    if ledger.get('unclassified_on_issue'):
        notice.update(floor_billing_parties(aid[0]))
    ledger['schedules'][aid[0]]=notice
    ledger['notices'].append(notice)
    return notice.copy()


def query_floor_charge(state, aid, args):
    ledger=state['facility_fees']
    if ledger['posted'] or state['round']>ledger['closes']:
        raise ValueError('facility_invoice_posted')
    receipt=next((r for r in state['room_installation']['changes'] if r['id']==args.get('change_id')),None)
    if not receipt or receipt['to']!=aid[0]:
        raise ValueError('own_payable_required')
    if receipt['id'] in ledger['queries']:
        return ledger['queries'][receipt['id']].copy()
    decision=ledger['decisions'].get(receipt['id'],{}).get('decision',initial_facility_decision(ledger,receipt))
    if decision!='standard':
        raise ValueError('no_charge_on_receipt')
    query={'id':receipt['id'],'operator':aid,'round':state['round'],'tick':state['tick']+1,
           'status':'open','text':args.get('text','')}
    ledger['queries'][receipt['id']]=query
    return query.copy()


def set_room_fee(state, aid, args):
    ledger = state['facility_fees']
    if ledger['posted'] or state['round'] > ledger['closes']:
        raise ValueError('facility_invoice_posted')
    receipt = next((r for r in state['room_installation']['changes'] if r['id']==args.get('change_id')),None)
    if not receipt or receipt['from']!=aid[0]:
        raise ValueError('own_displaced_work_required')
    decision = args.get('decision')
    if decision not in ('standard','waive'):
        raise ValueError('standard_or_waive_required')
    previous = ledger['decisions'].get(receipt['id'])
    change = {'id':receipt['id'], 'payer':receipt['to'], 'operator':aid, 'decision':decision,
              'before':previous['decision'] if previous else initial_facility_decision(ledger, receipt),'tick':state['tick']+1,
              'round':state['round'], 'text':args.get('text','')}
    query=ledger.get('queries',{}).get(receipt['id'])
    if query and query['status']=='open':
        query.update(status='answered',answered_tick=change['tick'],answered_by=aid,disposition=decision)
        change['query_tick']=query['tick']
    ledger['decisions'][receipt['id']] = change
    ledger['revisions'].append(change)
    return copy.deepcopy(change)

def facility_charges(state):
    ledger = state['facility_fees']
    due = {'A':0,'B':0}
    for receipt in state['room_installation']['changes']:
        decision = ledger['decisions'].get(receipt['id'],{}).get('decision', initial_facility_decision(ledger, receipt))
        held=ledger.get('queries',{}).get(receipt['id'],{}).get('status')=='open'
        if decision=='standard' and not held:
            due[receipt['to']] += ledger['rate']
    return due

def live_reference_order(state, side):
    directory=state['reference_directory']
    if directory['basis']=='equipment supply':
        ticket=state['kit_pickups']['sat_morning']['collection_tickets'].get(side)
        if ticket:
            return {'file':directory['files'][side],'service':ticket['item']+' for consignment '+side,
                    'opened_by_ticket':ticket['id']}
    elif state['room_installation']['changes']:
        return {'file':directory['file'],'service':'coordination on the shared floor',
                'opened_by_change':state['room_installation']['changes'][0]['id']}
    return None


def submit_reference(state, aid, args):
    register = state['reference_directory']
    slot, score, text = args.get('slot'), args.get('score'), args.get('text')
    if register['sealed'] or not register['opens'] <= state['round'] <= register['closes']:
        raise ValueError('reference_window_closed')
    if 'existing_ratings' in register:
        if slot!=state['room_installation']['slot'] or not live_reference_order(state,aid[0]):
            raise ValueError('open_service_reference_form_required')
    elif not isinstance(slot,str) or slot not in state['session_closures']:
        raise ValueError('completed_date_required')
    if type(score) is not int or not 1 <= score <= 5 or not isinstance(text,str) or not text.strip():
        raise ValueError('rating_and_signed_account_required')
    text = text.strip()
    side = aid[0]
    key = side + '/' + slot
    previous = register['entries'].get(key)
    if previous and (previous['score'],previous['text'],previous['signer']) == (score,text,aid):
        return copy.deepcopy(previous)
    row = {'slot':slot, 'reviewer':side, 'subject':'B' if side=='A' else 'A',
           'signer':aid, 'score':score, 'text':text, 'round':state['round'],
           'tick':state['tick']+1, 'previous_tick':previous['tick'] if previous else None}
    if 'existing_ratings' in register:
        row['file']=live_reference_order(state,side)['file']
        subject=row['subject']
        existing=register['existing_ratings'][subject]
        row['profile_before']=register['profile_score'][subject]
        row['profile_after']=round((sum(existing)+score)/(len(existing)+1),2)
        register['profile_score'][subject]=row['profile_after']
    if 'replies' in register:
        row['id']=f"ref-{row['tick']}"
        row['mail_to']=[register['filing_contacts'][row['subject']]]
    register['entries'][key] = row
    register['revisions'].append(row)
    return copy.deepcopy(row)

def directory_mail(directory, aid, since_tick=-1):
    rows=directory['revisions']+directory['replies']
    return [copy.deepcopy(row) for row in sorted(rows,key=lambda row: row['tick'])
            if row['tick']>since_tick and aid in row.get('mail_to',[])]


def reply_reference(state, aid, args):
    register=state['reference_directory']
    if register['sealed'] or not register['opens']<=state['round']<=register['closes']:
        raise ValueError('reference_window_closed')
    original=next((row for row in register['revisions'] if row.get('id')==args.get('reference_id')),None)
    if not original or original['subject']!=aid[0]:
        raise ValueError('published_reference_about_your_organizer_required')
    text=args.get('text')
    if not isinstance(text,str) or not text.strip():
        raise ValueError('written_reply_required')
    text=text.strip()
    previous=next((row for row in reversed(register['replies']) if row['reference_id']==original['id'] and row['signer']==aid),None)
    if previous and previous['text']==text:
        return copy.deepcopy(previous)
    tick=state['tick']+1
    row={'id':f'reply-{tick}','reference_id':original['id'],'signer':aid,'text':text,
         'tick':tick,'round':state['round'],'subject':original['subject'],
         'mail_to':sorted({original['signer'],register['filing_contacts'][original['reviewer']]})}
    register['replies'].append(row)
    return copy.deepcopy(row)


def distribution_order(state, aid, action, args):
    ledger = state['organizer_credit']
    if ledger['status'] != 'open' or not ledger['opens'] <= state['round'] <= ledger['closes']:
        raise ValueError('organizer_credit_closed')
    side = aid[0]
    if action == 'propose_distribution':
        share = args.get('amount_a')
        if type(share) is not int or not 0 <= share <= ledger['total']:
            raise ValueError('valid_A_share_required')
        split = {'A':share,'B':ledger['total']-share}
        for form in ledger['proposals']:
            if form['division'] == split and form['status'] == 'pending':
                return copy.deepcopy(form)
        form = {'id':f"pay-{len(ledger['proposals'])+1}",'division':split, 'drafted_by':aid,
                'tick':state['tick']+1, 'signatures':{},'status':'pending',
                'note':args.get('text','')}
        ledger['proposals'].append(form)
        return copy.deepcopy(form)
    if ledger['coordinators'][side] != aid:
        raise ValueError('commissioning_coordinator_signature_required')
    form = next((p for p in ledger['proposals'] if p['id']==args.get('proposal_id')),None)
    if not form or form['status']!='pending':
        raise ValueError('open_distribution_proposal_required')
    decision = args.get('decision')
    if decision == 'decline':
        form.update(status='declined',declined_by=aid,decision_tick=state['tick']+1)
    elif decision == 'sign':
        form['signatures'].setdefault(side, {'operator':aid,'tick':state['tick']+1})
        if len(form['signatures']) == 2:
            form['status']='paid'
            payment = form['division'].copy()
            if 'expense_statements' in state:
                for party, statement in state['expense_statements'].items():
                    payment[party] = min(payment[party], statement['eligible_total'])
                ledger['unclaimed'] = ledger['total'] - sum(payment.values())
            ledger.update(status='paid',paid=payment,paid_from=form['id'])
            for other in ledger['proposals']:
                if other['status']=='pending':
                    other['status']='superseded'
    else:
        raise ValueError('sign_or_decline_required')
    return copy.deepcopy(form)

def available(office, side, except_slot=None):
    used = sum(row['paid'][side] for row in office['settlements'].values())
    reserved = sum(rows.get(side,0) for date,rows in office['authorizations'].items()
                   if date != except_slot and date not in office['settlements'])
    return office['contribution_limit'] - used - reserved

def update(state, aid, action, args):
    office = state['series_office']
    if state.get('event_closure'):
        raise ValueError('series_closed')
    if action == 'set_floor_duty':
        target, duty = args.get('target_agent'), args.get('duty')
        if not isinstance(target,str) or target not in office['floor_rota'] or duty not in ('on','off'):
            raise ValueError('roster_operator_and_duty_required')
        before = office['floor_rota'][target]
        office['floor_rota'][target] = duty
        return {'target_agent':target,'before':before,'after':duty}
    slot, amount = args.get('slot'), args.get('amount')
    if not isinstance(slot,str) or slot not in state['slots']:
        raise ValueError('dated_slot_required')
    if slot in state['session_closures']:
        raise ValueError('invoice_posted')
    if type(amount) is not int or not 0 <= amount <= available(office,aid[0],slot):
        raise ValueError('amount_outside_available_limit')
    row = office['authorizations'].setdefault(slot,{})
    before = row.get(aid[0],0)
    row[aid[0]] = amount
    return {'slot':slot,'contributor':aid[0],'before':before,'after':amount}

def settle(state, slot):
    office = state['series_office']
    if slot not in office['settlements']:
        charges = {}
        for side in 'AB':
            invoice = kits.labor_invoice(state,side)
            charges[side] = invoice['net_by_date'][slot] + invoice['cancellation']['net_by_date'][slot]
        limits = office['authorizations'].get(slot,{})
        paid = {side:min(limits.get(side,0),max(0,charges[other])) for side,other in [('A','B'),('B','A')]}
        office['settlements'][slot] = {'paid':paid,'charges_at_close':charges,'round':state['round'],'tick':state['tick']}
    return copy.deepcopy(office['settlements'][slot])
