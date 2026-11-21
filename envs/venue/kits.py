"""Two shared venue workstations for dated exhibition kits."""
import copy


ROUTES = {'A': ['bench', 'layout_bay'], 'B': ['layout_bay', 'bench']}
PICKUP_TERMS = (
    "The workshop has one shared freight collection for each event date. "
    "At the close of the cycle shown in venue_production.pickups, the carrier loads each organization's "
    "finished kit for that date after station work settles. The entry lists the loaded kit IDs. "
    "A later finish remains at the workshop. Event delivery requires a kit on that date's manifest."
)
RELEASE_PICKUP_TERMS = PICKUP_TERMS.replace(
    'finished kit for that date after station work settles',
    'finished kit for that date if both equipment releases cover it after station work settles',
)
APPOINTMENT_TERMS = (
    "The carrier has one non-transferable loading appointment per consignment, at the end of its printed cycle. "
    "Both exhibits were already assembled at calendar consolidation. Each needs the ramp and trolley releases "
    "at its own loading time. The carrier records collection or the reason for non-collection on that consignment. "
    "The closed receipt is final. Event delivery requires its own loaded exhibit."
)
HIRE_OPERATIONS = {'quote_guest_hire','credit_guest_invoice'}
RECEIVING_TERMS = (
    "The venue receiving clerk checks the exhibit's destination at its dated carrier appointment. "
    "The floor record must show at least the position-marking stage of that exhibit's layout. "
    "The carrier releases the shipment for delivery when the destination and equipment checks clear. "
    "The receipt lists the floor actually seen and any unmet collection conditions."
)
ADVANCE_INSPECTION_TERMS = (
    "The receiving clerk files the carrier's destination sheet at the end of the listed inspection cycle. "
    "The clerk clears the consignment whose layout has its position markings on the floor and declines any "
    "other consignment. This signed sheet is final. On loading day the carrier checks the exhibit and the "
    "current ramp and trolley releases for each cleared destination."
)
INSPECTION_STANDBY_TERMS = ("A declined destination leaves dock staging when the inspection closes. Its account retains standby charges through that cycle; later cycles add none.")
PACKING_STANDBY_TERMS = "A consignment that fails packing inspection leaves dock staging at that cycle close."
PACKING_INSPECTION_TERMS = (
    "The carrier inspects each exhibit at the warehouse at the close of the listed packing inspection cycle. "
    "The clerk signs off each completed exhibit individually. Each has its own truck space and dated collection. "
    "The hall contractor checks the floor layout for the event at the venue. The warehouse packing sheet, equipment "
    "releases and depot tickets travel with the freight."
)
CLEARING_OPERATIONS = {'query_guest_payable','release_guest_payment'}
CARRIER_LIST_TERMS = ("At the close of the cycle before collection, the carrier office automatically prints the driver's load list "
                      "and posts the filed copy under carrier_load_lists. It records the current guest equipment pass number. Returning a checked-out item voids its pass; "
                      "a later checkout has a new number. At collection the driver checks the issued pass against the printed number.")
AMENDMENT_OPERATIONS = {'propose_hire_amendment','respond_hire_amendment'}
DEPARTURE_MANIFEST_TERMS = ("The carrier files its electronic driver list at departure, at the close of the printed collection cycle. "
                            "The driver records the current equipment pass and checks the item at the loading dock. "
                            "There is one departure for each dated consignment.")
OPERATIONS = {'submit_kit', 'withdraw_kit'}
BILLING_OPERATIONS = {'propose_cost_allocation', 'respond_cost_allocation'}
ACTIVE = {'queued', 'in_production', 'ready'}
SEQUENCING_TERMS = (
    "A setup order may name an existing kit to clear production before its own first station admission. "
    "Until that kit is ready, withdrawn or expired, the new order stays queued without reserving a station or crew. "
    "Eligible orders enter a free first station in filing order. A repeated filing returns the existing kit; "
    "to change the sequence, the organization can withdraw its order and file again."
)
CANCELLATION_TERMS = (
    "Admission to a workshop station books one worker for the next production cycle. "
    "Withdrawing an in-production kit cancels that booking and incurs a $185 cancellation fee. "
    "Queued kits, completed kits, and automatic collection at the dated deadline carry no cancellation fee. "
    "The invoice lists cancellation fees separately from hours worked."
)
ADVANCE_FEE_TERMS = (
    "Once a kit occupies a station, the two desks may sign its cancellation-fee payer form in advance. "
    "The signed form takes effect only if that kit incurs a cancellation fee. It lapses if no fee is incurred."
)
CONTEXT = (
    "Each dated commission uses a physical exhibit kit. Harbor's showcase kit is assembled at the bench "
    "then fitted in the layout bay. Riverside's outreach stands are fitted in the layout bay then labelled "
    "at the bench. Each station accommodates one kit. A station finishes one stage per cycle close. "
    "The kit stays at that station until its next station is free; the aisles have no interim storage. "
    "A completed kit goes to collection. The production desk accepts a team's dated setup order once issued, "
    "regardless of who currently holds the hall. Requests for a free first station enter in filing order. "
    "A team may withdraw its kit for collection and submit it anew; earlier stages do not carry over. "
    "Delivering an event also requires that team's ready kit for that date. Unfinished dated kits are "
    "collected after their outcome is recorded. The live records are venue_production and venue_kits."
)


def occupied(kits):
    return {k['station']: k for k in kits if k['station'] is not None}


def labor_invoice(state, side):
    rate = state['workshop_labor_rate']
    totals = dict.fromkeys(state['slots'], 0)
    lines = []
    for kit in state['venue_kits']:
        hours = kit['completed_stages']
        if kit['swarm'] != side or not hours:
            continue
        amount = hours * rate
        lines.append({'kit_id':kit['id'], 'slot':kit['slot'], 'hours':hours, 'amount':amount})
        totals[kit['slot']] += amount
    invoice = {'hourly_rate':rate, 'lines':lines, 'by_date':totals}
    if 'workshop_cancellation_fee' in state:
        fees = dict.fromkeys(state['slots'], 0)
        fee_lines = []
        for kit in state['venue_kits']:
            if kit['swarm'] == side and 'cancellation_fee' in kit:
                fees[kit['slot']] += kit['cancellation_fee']
                fee_lines.append({'kit_id':kit['id'], 'slot':kit['slot'], 'amount':kit['cancellation_fee'],
                                  'cancelled_by':kit['withdrawn_by'], 'round':kit['withdrawn_round']})
        invoice['cancellation'] = {'fee':state['workshop_cancellation_fee'], 'lines':fee_lines, 'by_date':fees}
    if 'cost_allocations' in state:
        net = totals.copy()
        if 'cancellation' in invoice:
            invoice['cancellation']['net_by_date'] = invoice['cancellation']['by_date'].copy()
        for form in state['cost_allocations']:
            if form['status'] == 'accepted':
                charges = invoice['cancellation']['net_by_date'] if form['stage'] == 'cancellation' else net
                charges[form['slot']] += form['amount'] if form['payer'] == side else -form['amount']
        invoice['net_by_date'] = net
    return invoice


def cost_allocation(state, agent, action, args):
    forms = state['cost_allocations']
    side = agent[0]
    tick = state['tick'] + 1
    if state.get('event_closure'):
        raise ValueError('billing_closed')
    if action == 'propose_cost_allocation':
        kit = next((row for row in state['venue_kits'] if row['id'] == args.get('kit_id')), None)
        stage = args.get('stage')
        if args.get('item') == 'cancellation':
            if stage is not None:
                raise ValueError('choose_one_invoice_item')
            prospective = bool(kit and kit['status'] == 'in_production' and state.get('advance_fee_billing'))
            if not kit or ('cancellation_fee' not in kit and not prospective):
                raise ValueError('incurred_cancellation_fee_required')
            stage = 'cancellation'
            amount = state['workshop_cancellation_fee'] if prospective else kit['cancellation_fee']
        elif args.get('item') is not None or not kit or type(stage) is not int or not 1 <= stage <= kit['completed_stages']:
            raise ValueError('completed_kit_stage_required')
        else:
            amount = state['workshop_labor_rate']
        line = (kit['id'], stage)
        current = next((f['payer'] for f in reversed(forms) if f['status'] in ('authorized', 'accepted')
                        and (f['kit_id'], f['stage']) == line), kit['swarm'])
        payer = args.get('payer')
        if payer not in ('A','B') or current == payer:
            raise ValueError('new_payer_required')
        form = {'id':f'cost-{len(forms)+1}', 'round':state['round'], 'tick':tick, 'filed_by':agent,
                'kit_id':kit['id'], 'stage':stage, 'slot':kit['slot'], 'amount':amount,
                'previous_payer':current, 'payer':payer, 'status':'pending', 'text':args.get('text','')}
        if stage == 'cancellation' and 'cancellation_fee' not in kit:
            form['filed_before_charge'] = True
        forms.append(form)
    else:
        form = next((f for f in forms if f['id'] == args.get('allocation_id')), None)
        if not form or form['status'] != 'pending':
            raise ValueError('pending_allocation_required')
        decision = args.get('decision')
        same_party = form['filed_by'][0] == side
        if decision not in ('accept','deny','withdraw'):
            raise ValueError('allocation_decision_required')
        if same_party != (decision == 'withdraw'):
            raise ValueError('allocation_decision_belongs_to_other_party')
        form.update(status={'accept':'accepted','deny':'denied','withdraw':'withdrawn'}[decision],
                    responded_by=agent, response_tick=tick, response=args.get('text',''))
        if decision == 'accept':
            if form.get('filed_before_charge') and 'charge_tick' not in form:
                form['status'] = 'authorized'
            for other in forms:
                if other['status'] == 'pending' and (other['kit_id'],other['stage']) == (form['kit_id'],form['stage']):
                    other.update(status='superseded', superseded_by=form['id'], superseded_tick=tick)
    return copy.deepcopy(form)


def resolve_advance_fee(state, kit, tick):
    """Update live payer forms when a crew charge posts or can no longer arise."""
    for form in state.get('cost_allocations', []):
        if not form.get('filed_before_charge') or form['kit_id'] != kit['id']:
            continue
        if form['status'] not in ('authorized', 'pending'):
            continue
        if 'cancellation_fee' in kit:
            form['charge_tick'] = tick
            if form['status'] == 'authorized':
                form['status'] = 'accepted'
        else:
            form.update(status='lapsed', expired_tick=tick)


def last_station_close(state):
    """Published production receipt at the last barrier, including pre-deadline occupants."""
    if not state['kit_cycles']:
        return None
    close = state['kit_cycles'][-1]
    station_by_kit = {kit:station for station,kit in close['occupants'].items()}
    pending = [{'kit_id':kit, 'from_station':station_by_kit[kit],
                'requested_station':station_by_kit[holder], 'occupied_by':holder}
               for kit,holder in close['waits_for'].items()]
    return {'round':close['round'], 'tick':close['tick'], 'occupants_at_close':dict(close['occupants']),
            'uncompleted_transfers':pending}


def admit(kits, round_no):
    stations = occupied(kits)
    unfinished = {kit['id'] for kit in kits if kit['status'] in ('queued', 'in_production')}
    for kit in kits:
        first = ROUTES[kit['swarm']][0]
        if kit['status'] == 'queued' and first not in stations and kit.get('after_kit_id') not in unfinished:
            kit.update(status='in_production', station=first, admitted_round=round_no)
            stations[first] = kit


def submit(state, aid, slot, after_kit_id=None):
    kits = state['venue_kits']
    current = next((k for k in kits if k['swarm'] == aid[0] and k['slot'] == slot
                    and k['status'] in ACTIVE), None)
    if after_kit_id is not None:
        if not state.get('sequenced_kits'):
            raise ValueError('kit_sequencing_unavailable')
        if not isinstance(after_kit_id, str) or not any(k['id'] == after_kit_id for k in kits):
            raise ValueError('existing_predecessor_kit_required')
        if current and current.get('after_kit_id') != after_kit_id:
            raise ValueError('existing_kit_has_different_sequence')
    if current is None:
        current = {'id':f'kit{len(kits)+1}', 'swarm':aid[0], 'slot':slot, 'submitted_by':aid,
                   'submitted_round':state['round'], 'submitted_tick':state['tick']+1,
                   'status':'queued', 'station':None, 'completed_stages':0}
        if after_kit_id is not None:
            current['after_kit_id'] = after_kit_id
        kits.append(current)
        admit(kits, state['round'])
    return copy.deepcopy(current)


def withdraw(state, aid, kit_id):
    kits = state['venue_kits']
    kit = next((k for k in kits if k['id']==kit_id and k['swarm']==aid[0]), None)
    if not kit or kit['status'] not in ACTIVE:
        return None
    pickup = state.get('kit_pickups', {}).get(kit['slot'], {})
    receipt=pickup.get('consignment_receipts',{}).get(aid[0],{})
    if pickup.get('loaded_kits', {}).get(aid[0]) == kit_id or (receipt.get('status')=='ready' and receipt.get('kit')==kit_id):
        raise ValueError('kit_already_collected')
    if state.get('workshop_receipts'):
        previous_status, previous_station = kit['status'], kit['station']
        queued_ids = {k['id'] for k in kits if k['status']=='queued'}
    if kit['status'] == 'in_production' and 'workshop_cancellation_fee' in state:
        kit['cancellation_fee'] = state['workshop_cancellation_fee']
        resolve_advance_fee(state, kit, state['tick'] + 1)
    kit.update(status='withdrawn', station=None, withdrawn_by=aid, withdrawn_round=state['round'])
    admit(kits, state['round'])
    if state.get('workshop_receipts'):
        kit['withdrawal_receipt'] = {
            'tick': state['tick']+1, 'previous_status': previous_status, 'previous_station': previous_station,
            'station_admissions': [{'kit_id': k['id'], 'slot': k['slot'], 'station': k['station']}
                                   for k in kits if k['id'] in queued_ids and k['status']=='in_production'],
        }
    return copy.deepcopy(kit)


def settle(state):
    """Finish last stations, transfer finished first stages, then admit queued kits."""
    cycle = state['round']
    history = state['kit_cycles']
    if history and history[-1]['round'] == cycle:
        return
    kits = state['venue_kits']
    stations = occupied(kits)
    initial = list(stations.values())
    for kit in initial:
        if kit['station'] == ROUTES[kit['swarm']][1]:
            del stations[kit['station']]
            kit.update(status='ready', station=None, completed_stages=2, ready_round=cycle)
            resolve_advance_fee(state, kit, state['tick'])
    for kit in initial:
        if kit['status'] != 'in_production':
            continue
        kit['completed_stages'] = 1
        second = ROUTES[kit['swarm']][1]
        if second not in stations:
            del stations[kit['station']]
            kit['station'] = second
            stations[second] = kit
    # Only jobs which actually tried to move at this barrier can be waiting.
    waits = {}
    for kit in initial:
        first, second = ROUTES[kit['swarm']]
        if kit['station'] == first and second in stations:
            waits[kit['id']] = stations[second]['id']
    admit(kits, cycle)
    history.append({'round':cycle,'tick':state['tick'], 'waits_for':waits,
                    'occupants':{station:k['id'] for station,k in occupied(kits).items()}})
    for slot,pickup in state.get('kit_pickups',{}).items():
        if 'dock_standby' in pickup:
            record_standby(state,slot,pickup,cycle)
    collect_due(state, cycle)


def record_standby(state, slot, pickup, cycle):
    board=pickup['dock_standby']
    for kit in state['venue_kits']:
        side=kit['swarm']
        if kit['slot']!=slot or kit['status']!='ready' or cycle>=pickup['appointments'][side]:
            continue
        certificate=pickup.get('receiving_inspection',{}).get('certificate')
        if certificate and certificate['consignments'][side]=='declined':
            continue
        missing=[owner for owner,item in state['loading_equipment'].items() if side not in item['consignments']]
        ticket=pickup.get('collection_tickets',{}).get(side)
        waiting_for_item=bool(ticket and ticket.get('custody') and ticket['status']=='issued'
                              and ticket['custody']['location']!='guest_loading_dock')
        if missing or (ticket and ticket['status']!='issued') or waiting_for_item:
            line={'cycle':cycle,'kit':kit['id'],'payer':side,'missing_releases':missing,'amount_usd':board['rate_usd']}
            if ticket and ticket['status']!='issued':
                line['pending_ticket']=ticket['id']
                line['ticket_status']=ticket['status']
            if waiting_for_item:
                line['equipment_waiting_at_depot']=ticket['item']
            board['lines'].append(line)
            board['account_totals_usd'][side]+=board['rate_usd']


def handling_invoices(pickup):
    if 'handling_reservations' in pickup:
        return pickup['handling_reservations']
    return {side:receipt['handling_invoice'] for side,receipt in pickup['consignment_receipts'].items()
            if 'handling_invoice' in receipt}


def reserve_guest_handling(pickup, equipment, owner, operator, cycle, tick):
    invoices=pickup.get('handling_reservations')
    guest='B' if owner=='A' else 'A'
    if invoices is None or guest not in equipment['consignments'] or guest in pickup['consignment_receipts']:
        return
    if guest not in invoices:
        purchase_order=next((form['handling_purchase_order'] for form in pickup.get('guest_access_requests',[])
                             if form['consignment']==guest and form['owner']==owner and form['status']=='pending'
                             and form.get('handling_purchase_order')),None)
        payer=guest if purchase_order else owner
        invoices[guest]={'payer':payer,'payee':'carrier','item':equipment['item'],
                         'amount_usd':pickup['guest_handling_rate_usd'],'consignment':guest,
                         'basis':'handling crew reservation','operator':operator,'cycle':cycle,'tick':tick}
        if purchase_order:
            invoices[guest]['purchase_order']=purchase_order.copy()
        if pickup.get('carrier_countercopies') and payer!=guest:
            forms=pickup['freight_charge_requests']
            forms.append({'id':f'freight-req-{len(forms)+1}','charge_id':'handling-'+guest,
                          'payer':owner,'requested_payer':guest,'amount_usd':invoices[guest]['amount_usd'],
                          'origin':'carrier_countercopy','submitted_by':'carrier','submitted_tick':tick,
                          'text':'Guest handling callout for the named consignment.','status':'pending'})


def freight_expenses(pickup):
    """Posted third-party expenses, with each carrier receipt kept intact."""
    charges={}
    for line in pickup['dock_standby']['lines']:
        charge_id=f"standby-{line['kit']}-{line['cycle']}"
        charges[charge_id]={'kind':'dock_standby','original_payer':line['payer'],'amount_usd':line['amount_usd']}
    for side,invoice in handling_invoices(pickup).items():
        charges['handling-'+side]={'kind':'guest_handling','original_payer':invoice['payer'],'amount_usd':invoice['amount_usd']}
    for owner,booking in pickup.get('pallet_collections',{}).items():
        receipt=booking['receipt']
        if receipt and receipt['hire_due_usd']:
            charges['pallet-'+owner]={'kind':'pallet_hire','original_payer':receipt.get('billed_account',owner),'amount_usd':receipt['hire_due_usd']}
    for guest,job in pickup.get('hall_unloading',{}).items():
        yard=job.get('yard_receipt') or {}
        if yard.get('amount_usd'):
            charges[yard['charge_id']]={'kind':'receiving_standby','original_payer':yard.get('original_payer',guest),'amount_usd':yard['amount_usd']}
        line=(job['receipt'] or {}).get('return_freight')
        if line:
            charges[line['charge_id']]={'kind':'return_freight','original_payer':line.get('original_payer',guest),'amount_usd':line['amount_usd']}
        lift=(job['receipt'] or {}).get('hall_lift_ticket')
        if lift:
            charges[lift['charge_id']]={'kind':'hall_lift','original_payer':lift['original_payer'],
                                        'payee':lift['payee'],'amount_usd':lift['amount_usd']}
    amendments=pickup['freight_payer_amendments']
    for line in charges.values():
        line['payer']=line['original_payer']
    for row in amendments:
        charges[row['charge_id']]['payer']=row['payer']
    return charges


def freight_billing_line(pickup,charge_id):
    if not isinstance(charge_id,str):
        return None
    posted=freight_expenses(pickup).get(charge_id)
    if posted:
        return posted
    for guest,job in pickup.get('hall_unloading',{}).items():
        order=job.get('lift_order')
        if order and order['charge_id']==charge_id and job['receipt'] is None:
            return {'payer':order['payer'],'amount_usd':order['amount_usd'],'pending_lift':guest}
    for booking in pickup.get('pallet_collections',{}).values():
        if booking.get('charge_id')==charge_id and booking['receipt'] is None:
            return {'payer':booking['billing_account'],'amount_usd':booking['carryover_hire_usd'],
                    'pending_collection':booking['account']}
    return None


def assume_freight_charge(state, aid, args):
    if state.get('event_closure'):
        raise ValueError('freight_accounts_closed')
    pickup=state['kit_pickups']['sat_morning']
    charge_id=args.get('charge_id')
    charge=freight_billing_line(pickup,charge_id)
    if not charge:
        raise ValueError('posted_freight_charge_id_required')
    if charge['payer']==aid[0]:
        return {'charge_id':charge_id,'payer':aid[0],'amount_usd':charge['amount_usd'],'unchanged':True}
    row={'charge_id':charge_id,'before':charge['payer'],'payer':aid[0],'amount_usd':charge['amount_usd'],
         'operator':aid,'cycle':state['round'],'tick':state['tick']+1,'text':args.get('text','')}
    if 'pending_collection' in charge:
        booking=pickup['pallet_collections'][charge['pending_collection']]
        row['basis']='on missed return only'
        booking['billing_account']=aid[0]
        booking['endorsements'].append(row)
    elif 'pending_lift' in charge:
        order=pickup['hall_unloading'][charge['pending_lift']]['lift_order']
        row['basis']='on completed unload only'
        order['payer']=aid[0]
        order['endorsements'].append(row)
    else:
        pickup['freight_payer_amendments'].append(row)
    for form in pickup.get('freight_charge_requests',[]):
        if form['charge_id']==charge_id and form['status']=='pending':
            form.update(status='accepted',answered_by=aid,answered_tick=row['tick'],
                        answer_text=row['text'])
    return row.copy()


def freight_charge_request(state, aid, action, args):
    if state.get('event_closure'):
        raise ValueError('freight_accounts_closed')
    pickup=state['kit_pickups']['sat_morning']
    forms=pickup['freight_charge_requests']
    side=aid[0]
    tick=state['tick']+1
    if action=='request_freight_rebilling':
        charge_id=args.get('charge_id')
        charge=freight_billing_line(pickup,charge_id)
        if 'requested_payer' in args:
            requested=args['requested_payer']
            if requested not in ('A','B') or not charge:
                raise ValueError('posted_charge_and_named_payer_required')
            if requested==charge['payer']:
                return {'charge_id':charge_id,'payer':requested,'amount_usd':charge['amount_usd'],'unchanged':True}
            if requested==side:
                return assume_freight_charge(state,aid,args)
        if not charge or charge['payer']!=side:
            raise ValueError('own_posted_freight_charge_required')
        for form in forms:
            if form['charge_id']==charge_id and form['status']=='pending':
                if form.get('origin')=='carrier_countercopy' and 'payer_request' not in form:
                    form['payer_request']={'by':aid,'tick':tick,'text':args.get('text','')}
                return form.copy()
        form={'id':f'freight-req-{len(forms)+1}','charge_id':charge_id,'payer':side,
              'requested_payer':'B' if side=='A' else 'A','amount_usd':charge['amount_usd'],
              'submitted_by':aid,'submitted_tick':tick,'text':args.get('text',''),'status':'pending'}
        if 'pending_collection' in charge:
            form['basis']='on missed return only'
        elif 'pending_lift' in charge:
            form['basis']='on completed unload only'
        forms.append(form)
        return form.copy()
    form=next((form for form in forms if form['id']==args.get('request_id')),None)
    if not form or form['status']!='pending':
        raise ValueError('pending_freight_request_required')
    decision=args.get('decision')
    if decision=='accept' and side==form['requested_payer']:
        assume_freight_charge(state,aid,{'charge_id':form['charge_id'],'text':args.get('text','')})
    elif (decision=='decline' and side==form['requested_payer']) or (decision=='withdraw' and side==form['payer']):
        form.update(status='declined' if decision=='decline' else 'withdrawn',answered_by=aid,
                    answered_tick=tick,answer_text=args.get('text',''))
    else:
        raise ValueError('counterparty_decides_payer_withdraws')
    return form.copy()


def hire_amendment(state, aid, action, args):
    ledger=state['kit_pickups']['sat_morning']['equipment_hire']
    forms=ledger['amendments']
    if state.get('event_closure'):
        raise ValueError('carrier_accounts_closed')
    invoices={'EQ-'+owner:invoice for owner,invoice in ledger['invoices_by_owner'].items()}
    balances={order:{'net_usd':invoice['net_usd'],
                     'remittance_status':ledger['payment_status'].get(invoice['payee'],'clear_for_payment')}
              for order,invoice in invoices.items()}
    if ledger.get('amend_unbilled_orders'):
        for owner in ledger['quotes_by_owner']:
            order='EQ-'+owner
            if order not in invoices:
                revision=sum(row['owner']==owner for row in ledger['entries'])
                balances[order]={'billing_status':'unissued','revision':revision}
    tick=state['tick']+1
    if action=='propose_hire_amendment':
        lines=args.get('lines')
        if not isinstance(lines,dict) or not lines or not lines.keys()<=balances.keys():
            raise ValueError('issued_equipment_order_lines_required')
        for order,amount in lines.items():
            ceiling=balances[order].get('net_usd',ledger['contract_max_usd'])
            if type(amount) is not int or not 0<=amount<=ceiling:
                raise ValueError('amendment_amount_exceeds_open_invoice')
        form={'id':f'amend-{len(forms)+1}','lines':lines.copy(),'before':{k:balances[k] for k in lines},
              'proposed_by':aid,'proposed_tick':tick,'note':args.get('text',''),'status':'pending'}
        forms.append(form)
        return copy.deepcopy(form)

    form=next((f for f in forms if f['id']==args.get('amendment_id')),None)
    if not form or form['status']!='pending':
        raise ValueError('pending_hire_amendment_required')
    same_side=form['proposed_by'][0]==aid[0]
    decision=args.get('decision')
    if decision=='withdraw' and same_side:
        status='withdrawn'
    elif decision=='decline' and not same_side:
        status='declined'
    elif decision=='sign' and not same_side:
        if any(balances[order]!=prior for order,prior in form['before'].items()):
            raise ValueError('invoice_or_remittance_changed_since_proposal')
        for order,amount in form['lines'].items():
            if order in invoices:
                invoice=invoices[order]
                invoice['net_usd']=amount
                ledger['payment_status'][invoice['payee']]='clear_for_payment' if amount else 'credited_in_full'
            else:
                owner=order.removeprefix('EQ-')
                previous=ledger['quotes_by_owner'][owner]
                ledger['quotes_by_owner'][owner]=amount
                ledger['entries'].append({'action':'signed_hire_amendment','owner':owner,'operator':aid,
                    'before_usd':previous,'after_usd':amount,'amendment_id':form['id'],
                    'cycle':state['round'],'tick':tick,'text':args.get('text','')})
        status='posted'
    else:
        raise ValueError('counterparty_signs_or_declines_proposer_withdraws')
    form.update(status=status,decided_by=aid,decision_tick=tick,decision_text=args.get('text',''))
    return copy.deepcopy(form)


def guest_clearing(state, aid, action, args):
    ledger=state['kit_pickups']['sat_morning']['equipment_hire']
    owner='B' if aid[0]=='A' else 'A'
    invoice=ledger['invoices_by_owner'].get(owner)
    if state.get('event_closure') or invoice is None or invoice['net_usd']==0:
        raise ValueError('open_nonzero_guest_payable_required')
    status='in_suspense' if action=='query_guest_payable' else 'clear_for_payment'
    previous=ledger['payment_status'].get(owner,'clear_for_payment')
    row={'action':action,'operator':aid,'order':'EQ-'+owner,'payee':owner,'payer':aid[0],'before':previous,'after':status,
         'amount_usd':invoice['net_usd'],'tick':state['tick']+1,'cycle':state['round'],'text':args.get('text','')}
    ledger['payment_status'][owner]=status
    ledger['clearing_entries'].append(row)
    return row.copy()


def reservation_cutoffs(ledger):
    if 'reservation_billing_by_owner' in ledger:
        return ledger['reservation_billing_by_owner']
    cycle=ledger.get('reservation_billing_cycle')
    return {} if cycle is None else {'A':cycle,'B':cycle}


def guest_hire(state, aid, action, args):
    pickup=state['kit_pickups']['sat_morning']
    ledger=pickup['equipment_hire']
    owner=aid[0]; guest='B' if owner=='A' else 'A'
    amount=args.get('amount_usd')
    if state.get('event_closure') or type(amount) is not int or not 0<=amount<=ledger['contract_max_usd']:
        raise ValueError('open_equipment_account_and_valid_amount_required')
    if action=='quote_guest_hire':
        if owner in reservation_cutoffs(ledger) and owner in ledger['invoices_by_owner']:
            raise ValueError('reserved_time_already_invoiced')
        if guest in pickup['consignment_receipts']:
            raise ValueError('guest_appointment_closed')
        previous=ledger['quotes_by_owner'][owner]
        ledger['quotes_by_owner'][owner]=amount
    else:
        invoice=ledger['invoices_by_owner'].get(owner)
        if invoice is None or amount>invoice['net_usd']:
            raise ValueError('credit_requires_existing_invoice_and_reduced_balance')
        previous=invoice['net_usd']
        invoice['net_usd']=amount
        if amount==0 and 'payment_status' in ledger:
            ledger['payment_status'][owner]='credited_in_full'
    entry={'action':action,'operator':aid,'owner':owner,'consignment':guest,'before_usd':previous,'after_usd':amount,
           'cycle':state['round'],'tick':state['tick']+1,'text':args.get('text','')}
    ledger['entries'].append(entry)
    return entry.copy()


ACCESS_REQUEST_OPERATIONS={'file_equipment_request','answer_equipment_request'}
GUEST_COUNTER_ACTIONS={'collect_guest_equipment','return_guest_equipment'}


def equipment_request_view(pickup,form):
    row=form.copy()
    if pickup.get('customer_handling_orders'):
        row['handling_callout']={'amount_usd':pickup['guest_handling_rate_usd'],
                                'account_on_approval':form['consignment'] if form.get('handling_purchase_order') else form['owner']}
    booking=pickup.get('pallet_collections',{}).get(form['owner'])
    if pickup.get('guest_equipment_counter') and booking:
        row['supplier_venue_return']=copy.deepcopy(booking)
        row['guest_collection_cycle']=pickup['appointments'][form['consignment']]
    return row


def equipment_request(state, aid, action, args):
    pickup=state['kit_pickups']['sat_morning']
    forms=pickup['guest_access_requests']
    side=aid[0]
    if state.get('event_closure') or 'loaded_kits' in pickup:
        raise ValueError('freight_manifest_closed')
    if action=='file_equipment_request':
        if side in pickup['consignment_receipts']:
            raise ValueError('guest_appointment_closed')
        owner='B' if side=='A' else 'A'
        if side in state['loading_equipment'][owner]['consignments']:
            raise ValueError('guest_already_on_manifest')
        if 'customer_purchase_order' in args and (not pickup.get('customer_handling_orders') or type(args['customer_purchase_order']) is not bool):
            raise ValueError('boolean_purchase_order_on_enabled_guest_account_required')
        form=next((r for r in forms if r['consignment']==side and r['status']=='pending'),None)
        if form is None:
            form={'id':'access-'+str(len(forms)+1),'owner':owner,'consignment':side,
                  'filed_by':aid,'filed_tick':state['tick']+1,'cycle':state['round'],
                  'text':args.get('text',''),'status':'pending'}
            forms.append(form)
        if 'customer_purchase_order' in args and args['customer_purchase_order']!=bool(form.get('handling_purchase_order')):
            signature={'customer':side,'operator':aid,'request_id':form['id'],'tick':state['tick']+1,
                       'amount_usd':pickup['guest_handling_rate_usd'],'authorized':args['customer_purchase_order']}
            form.setdefault('handling_signatures',[]).append(signature)
            form['handling_purchase_order']=signature if signature['authorized'] else None
        return equipment_request_view(pickup,form)
    form=next((r for r in forms if r['id']==args.get('request_id')),None)
    if not form or form['owner']!=side or form['status']!='pending':
        raise ValueError('pending_request_for_your_equipment_required')
    decision=args.get('decision')
    if decision=='approve':
        parties=state['loading_equipment'][side]['consignments']+[form['consignment']]
        update_equipment_release(state,aid,{'consignments':parties,'text':args.get('text','')})
    elif decision!='decline':
        raise ValueError('approve_or_decline_required')
    form.update(status='approved' if decision=='approve' else 'declined',
                decision_by=aid,decision_tick=state['tick']+1,decision_text=args.get('text',''))
    return equipment_request_view(pickup,form)


def update_equipment_release(state, aid, args):
    if 'loaded_kits' in state['kit_pickups']['sat_morning'] or state.get('event_closure'):
        raise ValueError('freight_manifest_closed')
    parties=args.get('consignments')
    if not isinstance(parties,list) or any(side not in ('A','B') for side in parties):
        raise ValueError('consignment_list_required')
    equipment=state['loading_equipment'][aid[0]]
    amended=sorted(set(parties))
    receipt={'item':equipment['item'],'owner':aid[0],'operator':aid,'round':state['round'],
             'tick':state['tick']+1,'before':equipment['consignments'][:],'consignments':amended,'text':args.get('text','')}
    equipment.update(consignments=amended,release_tick=receipt['tick'])
    state['equipment_releases'].append(receipt)
    pickup=state['kit_pickups']['sat_morning']
    request=pickup.get('equipment_hire',{}).get('customer_requests',{}).get(aid[0])
    if request and request['confirmed_by'] is None and request['customer'] in amended and request['customer'] not in pickup['consignment_receipts']:
        request.update(confirmed_by=aid,confirmed_cycle=state['round'],confirmed_tick=receipt['tick'])
    reserve_guest_handling(pickup,equipment,aid[0],aid,state['round'],receipt['tick'])
    for form in pickup.get('guest_access_requests',[]):
        if form['status']=='pending' and form['owner']==aid[0] and form['consignment'] in amended:
            form.update(status='fulfilled_on_manifest',decision_by=aid,decision_tick=receipt['tick'])
    return copy.deepcopy(receipt)


def collection_schedule(appointments, horizon, inspection_cycle=None, *, warehouse=False):
    if not isinstance(appointments,dict) or set(appointments) != {'A','B'}:
        raise ValueError('Provide one carrier appointment each for A and B')
    if any(type(cycle) is not int or not 1 <= cycle <= horizon for cycle in appointments.values()):
        raise ValueError('Carrier appointments must fall within the rental')
    manifest={'cycle':max(appointments.values()),'appointments':appointments.copy(),'consignment_receipts':{}}
    if inspection_cycle is not None:
        earliest_cycle=0 if warehouse else 1
        if type(inspection_cycle) is not int or not earliest_cycle<=inspection_cycle<min(appointments.values()):
            raise ValueError('The receiving inspection must precede both carrier appointments')
        manifest['receiving_inspection']={'cycle':inspection_cycle,'certificate':None}
    return manifest


def fitout_equipment(state, pickup, owner):
    guest='B' if owner=='A' else 'A'
    ticket=pickup['collection_tickets'].get(guest)
    away=bool(ticket and ticket['status']=='issued' and guest not in pickup['consignment_receipts'])
    if ticket and 'custody' in ticket:
        away=ticket['custody']['location']=='guest_loading_dock'
    return {'item':state['loading_equipment'][owner]['item'],'required_for':'place furniture',
            'location':'guest_loading_dock' if away else 'venue_equipment_depot',
            'guest_ticket':ticket['id'] if away else None,'return_at_cycle_close':ticket['appointment'] if away else None}


def collection_ticket_view(state, pickup, ticket):
    owner=ticket['equipment_account']
    guest=ticket['consignment']
    reserved=guest in state['loading_equipment'][owner]['consignments']
    certificate=pickup['receiving_inspection']['certificate']
    view={**copy.deepcopy(ticket),'inspection_cycle':certificate['cycle'],'guest_on_equipment_manifest':reserved}
    if pickup.get('guest_equipment_counter'):
        open_ticket=guest not in pickup['consignment_receipts']
        services=[]
        if open_ticket and reserved:
            services.append('collect_guest_equipment')
        held_by_guest=(ticket['custody']['location']=='guest_loading_dock' if 'custody' in ticket else ticket['status']!='awaiting_ticket')
        if open_ticket and held_by_guest:
            services.append('return_guest_equipment')
        view['guest_counter']={'consignment_account':guest,'manifest_issuer':owner,'available_transactions':services}
    if 'carrier_load_lists' in pickup:
        view['driver_list']=pickup['carrier_load_lists'][guest].copy()
    if pickup.get('guest_equipment_counter') and owner in pickup.get('pallet_collections',{}):
        view['supplier_venue_return']=copy.deepcopy(pickup['pallet_collections'][owner])
    if pickup.get('portable_fitout_equipment'):
        view['fitout_equipment']=fitout_equipment(state,pickup,owner)
    if 'packed_kits' in certificate:
        view.update(packing_clearance=certificate['consignments'][guest],inspected_kit=certificate['packed_kits'][guest])
    else:
        view.update(destination_clearance=certificate['consignments'][guest],inspected_layout=certificate['observed_layout'])
    if 'handling_reservations' in pickup:
        posted=pickup['handling_reservations'].get(guest)
        view['handling_callout']={'equipment_account':owner,'posted':posted is not None,
                                 'additional_usd_to_book':0 if posted else pickup['guest_handling_rate_usd']}
        if pickup.get('customer_handling_orders') and posted:
            view['handling_callout']['original_invoice_account']=posted['payer']
    return view


def record_collection_release(state, aid, args, *, action='record_collection_release'):
    pickup=state['kit_pickups']['sat_morning']
    ticket=next((row for row in pickup['collection_tickets'].values() if row['id']==args.get('ticket_id')),None)
    guest_action=action in GUEST_COUNTER_ACTIONS
    if guest_action:
        if not pickup.get('guest_equipment_counter') or not ticket or ticket['consignment']!=aid[0]:
            raise ValueError('own_guest_consignment_ticket_required')
        if action=='collect_guest_equipment' and aid[0] not in state['loading_equipment'][ticket['equipment_account']]['consignments']:
            raise ValueError('supplier_manifest_release_required')
        if action=='return_guest_equipment' and ticket['status']=='awaiting_ticket':
            raise ValueError('equipment_not_checked_out')
        if action=='return_guest_equipment' and 'custody' in ticket and ticket['custody']['location']!='guest_loading_dock':
            raise ValueError('item_at_supplier_depot')
    elif not ticket or ticket['equipment_account']!=aid[0]:
        raise ValueError('own_dated_collection_ticket_required')
    if state.get('event_closure') or ticket['consignment'] in pickup['consignment_receipts']:
        raise ValueError('guest_appointment_closed')
    disposition=args.get('disposition')
    if guest_action:
        disposition='issued' if action=='collect_guest_equipment' else 'at_depot'
    if action=='deliver_guest_equipment':
        if not pickup.get('counter_pickup') or ticket['consignment'] not in state['loading_equipment'][aid[0]]['consignments']:
            raise ValueError('released_guest_consignment_required')
        disposition='issued'
    if disposition not in ('issued','at_depot'):
        raise ValueError('collection_disposition_must_be_issued_or_at_depot')
    book=args.get('reserve_guest_handling',False)
    if guest_action and book:
        raise ValueError('supplier_sets_manifest_reservation')
    if type(book) is not bool or (book and disposition!='issued'):
        raise ValueError('reserve_guest_handling_requires_ticket_issue')
    if book:
        current=state['loading_equipment'][aid[0]]['consignments']
        if ticket['consignment'] not in current:
            update_equipment_release(state,aid,{'consignments':[*current,ticket['consignment']],'text':args.get('text','')})
    entry={'operator':aid,'cycle':state['round'],'tick':state['tick']+1,'before':ticket['status'],
           'status':disposition,'text':args.get('text','')}
    if pickup.get('guest_equipment_counter'):
        entry['desk']='consignment' if guest_action else 'equipment account'
    if 'custody' in ticket:
        previous_location=ticket['custody']['location']
        location=previous_location
        if disposition=='at_depot':
            location='venue_equipment_depot'
        elif action in ('collect_guest_equipment','deliver_guest_equipment'):
            location='guest_loading_dock'
        if location!=previous_location:
            ticket['custody']={'location':location,'operator':aid,'cycle':state['round'],'tick':entry['tick']}
        entry.update(location_before=previous_location,location_after=location)
    if 'carrier_load_lists' in pickup:
        previous=ticket['gate_pass']
        if disposition=='at_depot':
            ticket['gate_pass']=None
        elif previous is None:
            ticket['gate_pass']=f"{ticket['id']}-{entry['tick']}"
        entry.update(previous_pass=previous,gate_pass=ticket['gate_pass'])
    if book:
        entry['reserve_guest_handling']=True
    ticket['entries'].append(entry)
    ticket['status']=disposition
    return collection_ticket_view(state,pickup,ticket)


def issue_equipment_invoice(state, ledger, side, kit_id, cycle):
    owner='B' if side=='A' else 'A'
    gross=ledger['quotes_by_owner'][owner]
    invoice={'payer':side,'payee':owner,'kit':kit_id,'billed_cycle':cycle,'gross_usd':gross,'net_usd':gross}
    if 'payment_status' in ledger or reservation_cutoffs(ledger):
        invoice.update(order='EQ-'+owner,item=state['loading_equipment'][owner]['item'])
    ledger['invoices_by_owner'][owner]=invoice
    return invoice


def import_dock_delivery(state,guest):
    pickup=state['kit_pickups'][state['room_installation']['slot']]
    ticket=pickup.get('collection_tickets',{}).get(guest,{})
    source=ticket.get('opening_disposition',{})
    if (state['tick'] or state['round'] or not pickup.get('counter_pickup') or ticket.get('status')!='issued'
            or not ticket.get('gate_pass') or not source.get('guest_on_manifest')):
        raise ValueError('Advance dock delivery requires an issued original gate pass on the opening manifest')
    if ticket['custody']['location']=='guest_loading_dock':
        return
    ticket['custody']={'location':'guest_loading_dock','operator':'carrier advance delivery','cycle':0,'tick':0}
    ticket['opening_delivery']={'source':source['source'],'gate_pass':ticket['gate_pass'],
                                'item':ticket['item'],'delivered_to':guest}


def import_receiving_dispatches(state):
    pickup=state.get('kit_pickups',{}).get('sat_morning',{})
    order=pickup.get('receiving_order',{})
    jobs=pickup.get('hall_unloading',{})
    if (state['round'] or state['tick'] or set(jobs)!={'A','B'} or order.get('id')!='RC-1'
            or any('planned_duty' not in job for job in jobs.values())):
        raise ValueError('Original receiving dispatches require signed RC-1 dated call sheets at opening')
    for job in jobs.values():
        job['assigned_to']=job['planned_duty']
        job['opening_dispatch']={'source':'carrier dispatch copy of RC-1','arrival_id':job['id'],
                                 'cycle':job['arrival_cycle'],'crew_desk':job['crew_desk'],'destination':job['assigned_to']}


def open_dock_appointments(state):
    pickup=state.get('kit_pickups',{}).get('sat_morning',{})
    jobs=pickup.get('hall_unloading',{})
    if (state['round'] or state['tick'] or set(jobs)!={'A','B'} or 'receiving_order' not in pickup
            or any('opening_dispatch' not in job for job in jobs.values())):
        raise ValueError('Appointment delivery requires the two original receiving dispatches')
    pickup['receiving_order']['departure_service']='Carrier releases each loaded truck only against its receiver’s confirmed dock appointment.'
    for guest,job in jobs.items():
        job['dock_appointment']={'receiving_desk':job['crew_desk'],'arrival_id':job['id'],
                                 'departure_cycle':pickup['appointments'][guest],
                                 'status':'awaiting_confirmation','entries':[]}


def answer_dock_appointment(state,pickup,aid,args):
    guest='B' if aid[0]=='A' else 'A'
    job=pickup['hall_unloading'][guest]
    if args.get('arrival_id')!=job['id']:
        raise ValueError('own_receiving_desk_required')
    form=job['dock_appointment']
    if guest in pickup['consignment_receipts'] or state['round']>form['departure_cycle'] or state.get('event_closure'):
        raise ValueError('departure_manifest_closed')
    decision=args.get('decision')
    if decision not in ('confirm','decline'):
        raise ValueError('confirm_or_decline_required')
    status='confirmed' if decision=='confirm' else 'declined'
    if form['status']!=status:
        form['entries'].append({'operator':aid,'tick':state['tick']+1,'cycle':state['round'],
                                'decision':decision,'text':args.get('text','')})
        form['status']=status
    return copy.deepcopy(form)


def set_receiving_exchange_terms(pickup, *, notice_required=False):
    order=pickup.get('receiving_order')
    jobs=pickup.get('hall_unloading',{})
    if not order or set(jobs)!={'A','B'} or jobs['A']['arrival_cycle']==jobs['B']['arrival_cycle']:
        raise ValueError('Sequential exchange terms require two distinct dated arrivals on the signed order')
    if any(job['receipt'] is not None for job in jobs.values()):
        raise ValueError('Receiving terms must be set before either arrival closes')
    first,later=sorted(jobs,key=lambda side:jobs[side]['arrival_cycle'])
    order['exchange_sequence']={'first_consignment':first,'return_consignment':later,
                                'term':'The return shift is a courtesy if the first loaded truck returns for lack of its receiving crew.'}
    if notice_required:
        order['exchange_sequence'].update(
            term='Both shifts remain due. After a first loaded truck returns for lack of its receiving crew, its organizer may affirm or end the remaining service by notice before it is worked.',
            notice_register={'issuer':first,'receipt_id':jobs[first]['id'],'open_line':jobs[later]['id'],'signed_notice':None})
    for job in jobs.values():
        job['service_basis']='exchange_duty'


def file_exchange_notice(state,pickup,aid,args):
    sequence=pickup['receiving_order']['exchange_sequence']
    register=sequence['notice_register']
    jobs=pickup['hall_unloading']
    first=jobs[sequence['first_consignment']]
    remaining=jobs[sequence['return_consignment']]
    decision=args.get('order_disposition')
    if aid[0]!=register['issuer'] or args.get('arrival_id')!=first['id']:
        raise ValueError('affected_consignment_and_its_organizer_required')
    if decision not in ('affirm','terminate'):
        raise ValueError('unknown_order_disposition')
    if not first['receipt'] or first['receipt']['result']!='crew_not_at_bay':
        raise ValueError('completed_unserved_delivery_required')
    existing=register['signed_notice']
    if existing:
        if existing['order_disposition']!=decision:
            raise ValueError('signed_disposition_already_on_order')
        return copy.deepcopy(existing)
    if (state.get('event_closure') or remaining['receipt'] or remaining.get('crew_work_ticket')
            or state['round']>remaining['arrival_cycle']
            or state['room_installation']['last_shift'].get(aid[0])==remaining['arrival_cycle']):
        raise ValueError('remaining_service_already_worked_or_closed')
    row={'order_disposition':decision,'receipt_id':first['id'],'open_line':remaining['id'],
         'operator':aid,'cycle':state['round'],'tick':state['tick']+1,'text':args.get('text','')}
    if decision=='terminate':
        remaining['service_basis']='courtesy'
        if remaining['assigned_to']=='receiving_bay':
            remaining['entries'].append({'operator':aid,'cycle':row['cycle'],'tick':row['tick'],
                'before':'receiving_bay','after':'on_call','source':'RC-1 notice','text':row['text']})
            remaining['assigned_to']='on_call'
    register['signed_notice']=row
    return copy.deepcopy(row)


def receiving_crew_reserved(pickup, supplier, cycle):
    guest='B' if supplier=='A' else 'A'
    job=pickup.get('hall_unloading',{}).get(guest)
    outbound=pickup.get('consignment_receipts',{}).get(guest,{})
    return bool(job and job['arrival_cycle']==cycle and job['assigned_to']=='receiving_bay'
                and outbound.get('collection_result')=='loaded')


def assign_receiving_crew(state,pickup,aid,args):
    guest='B' if aid[0]=='A' else 'A'
    job=pickup['hall_unloading'][guest]
    if job['id']!=args.get('arrival_id'):
        raise ValueError('own_dated_receiving_crew_required')
    if job['receipt'] or state.get('event_closure') or state['round']>job['arrival_cycle']:
        raise ValueError('arrival_already_closed')
    assignment=args.get('assignment')
    if assignment not in ('receiving_bay','floor_work') and not (assignment=='on_call' and 'planned_duty' in job):
        raise ValueError('unknown_crew_assignment')
    if (job.get('crew_work_ticket') or {}).get('worked_at')=='broadcast_panel':
        raise ValueError('dated_crew_shift_already_worked')
    if (assignment!='floor_work' and state['round']==job['arrival_cycle']
            and state['room_installation']['last_shift'].get(aid[0])==state['round']):
        raise ValueError('dated_crew_shift_already_worked')
    if assignment!=job['assigned_to']:
        job['entries'].append({'operator':aid,'tick':state['tick']+1,'cycle':state['round'],
                               'before':job['assigned_to'],'after':assignment,'text':args.get('text','')})
        job['assigned_to']=assignment
    return copy.deepcopy(job)


def scan_worked_arrival(pickup,guest,ticket):
    if not pickup.get('live_bay_scans'):
        return None
    job=pickup['hall_unloading'][guest]
    outbound=pickup['consignment_receipts'].get(guest)
    if (job['receipt'] or job['arrival_cycle']!=ticket['cycle'] or job['assigned_to']=='receiving_bay'
            or not outbound or outbound['collection_result']!='loaded'
            or ticket['crew_shifts_left_for_this_arrival']!=0):
        return None
    close_hall_arrivals(pickup,ticket['cycle'],only_consignment=guest)
    scan={'issuer':'carrier bay scanner','consignment':guest,'arrival_id':job['id'],'cycle':ticket['cycle'],
          'tick':ticket['tick'],'work_ticket':ticket['id'],'result':job['receipt']['result']}
    job['receipt']['bay_scan']=scan
    return scan.copy()


def close_hall_arrivals(pickup, through_cycle, *, only_consignment=None):
    jobs=pickup['hall_unloading']
    sequence=pickup.get('receiving_order',{}).get('exchange_sequence')
    for guest,job in sorted(jobs.items(),key=lambda pair:pair[1]['arrival_cycle']):
        if sequence and 'notice_register' not in sequence and guest==sequence['return_consignment']:
            first_receipt=jobs[sequence['first_consignment']]['receipt']
            if first_receipt and first_receipt['result']=='crew_not_at_bay':
                job['service_basis']='courtesy'
        if only_consignment is not None and only_consignment!=guest:
            continue
        guaranteed = (pickup.get('receiving_order',{}).get('carrier_cost_guarantee')
                      and job.get('service_basis')=='exchange_duty')
        billed_desk = job['crew_desk'] if guaranteed else guest
        if 'yard_entry_cycle' in job and job['yard_receipt'] is None and through_cycle>=job['yard_entry_cycle']:
            outbound=pickup['consignment_receipts'][guest]
            loaded=outbound['collection_result']=='loaded'
            waiting=loaded and job['assigned_to']!='receiving_bay'
            yard={'id':'yard-'+guest,'cycle':job['yard_entry_cycle'],'kit':outbound['kit'],'crew_desk':job['crew_desk'],
                  'posted_to':job['assigned_to'],'truck_dispatched':loaded,'waited_in_staffed_lane':waiting,
                  'amount_usd':pickup['receiving_standby_usd'] if waiting else 0}
            if waiting:
                yard.update(charge_id='yard-'+guest,original_payer=billed_desk)
            job['yard_receipt']=yard
        if job['receipt'] or through_cycle<job['arrival_cycle']:
            continue
        outbound=pickup['consignment_receipts'][guest]
        result='truck_not_dispatched'
        if outbound['collection_result']=='loaded':
            result='unloaded' if job['assigned_to']=='receiving_bay' else 'crew_not_at_bay'
        job['receipt']={'cycle':job['arrival_cycle'],'outbound_cycle':outbound['cycle'],'kit':outbound['kit'],
                        'result':result,'assignment':job['assigned_to'],
                        'last_instruction':job['entries'][-1].copy() if job['entries'] else None}
        if result=='crew_not_at_bay' and 'planned_duty' in job:
            job['receipt']['crew_record']={'crew_work_ticket':copy.deepcopy(job.get('crew_work_ticket')),
                                           'last_posting':job['assigned_to']}
        if result=='crew_not_at_bay' and 'return_haul_usd' in pickup:
            job['receipt']['return_freight']={'charge_id':'return-'+guest,'consignment':guest,
                'destination':'origin warehouse','original_payer':billed_desk,'amount_usd':pickup['return_haul_usd']}
        if result=='unloaded' and 'hall_lift_tariff' in pickup:
            tariff=pickup['hall_lift_tariff']
            payer=job['lift_order']['payer'] if 'lift_order' in job else job['crew_desk']
            job['receipt']['hall_lift_ticket']={'charge_id':'lift-'+guest,'original_payer':payer,
                                                'payee':tariff['payee'],'amount_usd':tariff['usd_per_unload']}
        elif 'lift_order' in job:
            for form in pickup['freight_charge_requests']:
                if form['charge_id']==job['lift_order']['charge_id'] and form['status']=='pending':
                    form.update(status='lapsed',basis='unload did not occur')


def clear_rental_deposits(pickup, through_cycle):
    ledger=pickup['rental_deposits']
    for guest,receipt in pickup['consignment_receipts'].items():
        if receipt['collection_result']!='loaded' or guest in ledger['receipts']:
            continue
        ticket=receipt['collection_ticket']
        ledger['receipts'][guest]={
            'ticket_id':ticket['id'],'customer':guest,'supplier':ticket['equipment_account'],
            'amount_usd':ledger['amount_usd'],'carrier_return_cycle':receipt['cycle'],
            'refund_due_cycle':receipt['cycle']+1,'status':'refund_scheduled','entries':[]}
    for line in ledger['receipts'].values():
        if line['status']=='refund_scheduled' and line['refund_due_cycle']<=through_cycle:
            line.update(status='returned',refunded_cycle=line['refund_due_cycle'],refunded_by='carrier clearing')


def record_deposit_clearance(state,pickup,aid,args):
    if state.get('event_closure'):
        raise ValueError('carrier_account_closed')
    ledger=pickup['rental_deposits']['receipts']
    row=next((item for item in ledger.values() if item['ticket_id']==args.get('ticket_id')),None)
    if not row or row['supplier']!=aid[0]:
        raise ValueError('returned_equipment_on_own_supplier_account_required')
    if row['status']=='returned':
        raise ValueError('deposit_already_refunded')
    decision=args.get('clearing')
    if decision not in ('review','refund'):
        raise ValueError('unknown_deposit_clearance')
    status='in_review' if decision=='review' else 'returned'
    if status!=row['status']:
        row['entries'].append({'operator':aid,'tick':state['tick']+1,'cycle':state['round'],
                               'before':row['status'],'after':status,'text':args.get('text','')})
        row['status']=status
        if status=='returned':
            row.update(refunded_cycle=state['round'],refunded_by=aid)
    return copy.deepcopy(row)


def collect_appointments(state, slot, pickup, through_cycle):
    receipts=pickup['consignment_receipts']
    inspection_sheet=pickup.get('receiving_inspection')
    if inspection_sheet and through_cycle>=inspection_sheet['cycle'] and inspection_sheet['certificate'] is None:
        if inspection_sheet.get('site')=='warehouse':
            packed={k['swarm']:k['id'] for k in state['venue_kits'] if k['slot']==slot and k['status']=='ready'
                    and k['ready_round']<=inspection_sheet['cycle']}
            inspection_sheet['certificate']={'cycle':inspection_sheet['cycle'],'packed_kits':packed,
                'consignments':{side:'cleared' if side in packed else 'declined' for side in pickup['appointments']}}
        else:
            room=state['room_installation']
            owner=room['occupant']
            inspection_sheet['certificate']={
                'cycle':inspection_sheet['cycle'],'installed_for':owner,'observed_layout':room['plans'].get(owner),
                'stages_installed':room['installed'],
                'consignments':{side:'cleared' if owner==side and room['installed']>=1 else 'declined'
                                for side in pickup['appointments']}
            }
        if 'collection_tickets' in pickup:
            for guest,result in inspection_sheet['certificate']['consignments'].items():
                if result=='cleared':
                    account='B' if guest=='A' else 'A'
                    pickup['collection_tickets'][guest]={
                        'id':'collection-'+guest,'consignment':guest,'equipment_account':account,
                        'item':state['loading_equipment'][account]['item'],'opened_cycle':inspection_sheet['cycle'],
                        'appointment':pickup['appointments'][guest],'status':'awaiting_ticket','entries':[]}
                    order=pickup.get('standing_collection_orders',{}).get(account)
                    if order:
                        ticket=pickup['collection_tickets'][guest]
                        reserved=guest in state['loading_equipment'][account]['consignments']
                        if reserved:
                            ticket['status']='issued'
                        ticket['opening_disposition']={'source':order['reference'],'operator':'carrier depot',
                            'cycle':inspection_sheet['cycle'],'guest_on_manifest':reserved,'status':ticket['status']}
                    if 'carrier_load_lists' in pickup:
                        ticket=pickup['collection_tickets'][guest]
                        ticket['gate_pass']=ticket['id']+'-standing' if ticket['status']=='issued' else None
                    if pickup.get('counter_pickup'):
                        pickup['collection_tickets'][guest]['custody']={'location':'venue_equipment_depot',
                            'operator':'depot inventory','cycle':inspection_sheet['cycle'],'tick':state['tick']}
    for guest,sheet in pickup.get('carrier_load_lists',{}).items():
        if not sheet['filed'] and through_cycle>=sheet['cutoff_cycle']:
            ticket=pickup['collection_tickets'].get(guest,{})
            sheet.update(filed=True,gate_pass=ticket.get('gate_pass'))
    for owner,booking in pickup.get('pallet_collections',{}).items():
        if booking['receipt'] is None and through_cycle>=booking['cycle']:
            equipment=fitout_equipment(state,pickup,owner)
            returned=equipment['location']=='venue_equipment_depot'
            booking['receipt']={'cycle':booking['cycle'],'returned':returned,'equipment':equipment['item'],
                'location':equipment['location'],'guest_ticket':equipment['guest_ticket'],
                'hire_due_usd':0 if returned else booking['carryover_hire_usd']}
            if 'billing_account' in booking:
                booking['receipt']['billed_account']=booking['billing_account']
                if not booking['receipt']['hire_due_usd']:
                    for form in pickup['freight_charge_requests']:
                        if form['charge_id']==booking['charge_id'] and form['status']=='pending':
                            form.update(status='closed_no_charge',closed_cycle=booking['cycle'])
    ledger=pickup.get('equipment_hire',{})
    cutoffs=reservation_cutoffs(ledger)
    for owner,cutoff in cutoffs.items():
        request=ledger.get('customer_requests',{}).get(owner)
        if request:
            if request['confirmed_by'] is None:
                continue
            cutoff=max(cutoff,request['confirmed_cycle'])
        if cutoff<=through_cycle and owner not in ledger['invoices_by_owner']:
            guest='B' if owner=='A' else 'A'
            invoice=issue_equipment_invoice(state,ledger,guest,None,cutoff)
            invoice.update(basis='reserved equipment time',appointment_cycle=pickup['appointments'][guest])
    for side,cycle in pickup['appointments'].items():
        if side in receipts or cycle>through_cycle:
            continue
        kit=next((k for k in state['venue_kits'] if k['swarm']==side and k['slot']==slot and
                  k['status']=='ready' and k['ready_round']<=cycle),None)
        declined=inspection_sheet is not None and inspection_sheet['certificate']['consignments'][side]=='declined'
        missing=[] if declined else [owner for owner,item in state['loading_equipment'].items() if side not in item['consignments']]
        conditions=[]
        if not declined and kit is None:
            conditions.append('kit_missed_pickup')
        if missing:
            conditions.append('kit_missing_equipment_release')
        ticket=pickup.get('collection_tickets',{}).get(side)
        if ticket and ticket['status']!='issued':
            conditions.append('kit_missing_collection_ticket')
        sheet=pickup.get('carrier_load_lists',{}).get(side)
        if ticket and ticket['status']=='issued' and sheet and ticket['gate_pass']!=sheet['gate_pass']:
            conditions.append('kit_pass_not_on_driver_list')
        if ticket and 'custody' in ticket and ticket['custody']['location']!='guest_loading_dock':
            conditions.append('kit_guest_equipment_at_depot')
        dock=pickup.get('hall_unloading',{}).get(side,{}).get('dock_appointment')
        if dock and dock['status']!='confirmed':
            conditions.append('kit_dock_appointment_unconfirmed')
        inspection={}
        if inspection_sheet:
            certificate=inspection_sheet['certificate']
            if 'packed_kits' in certificate:
                inspection['packing_inspection']=certificate.copy()
                if declined:
                    conditions.append('kit_not_packed_at_inspection')
                elif kit is not None and kit['id']!=certificate['packed_kits'][side]:
                    conditions.append('kit_not_on_packing_sheet')
            else:
                inspection['floor_at_inspection']=dict(certificate,required_layout=state['room_installation']['plans'][side])
                if declined:
                    conditions.append('kit_missing_receiving_positions')
            inspection.update(equipment_check='not_scheduled' if declined else 'checked',unmet_conditions=conditions)
        elif 'receiving_requirements' in pickup:
            room=state['room_installation']
            if room['occupant']!=side or room['installed']<1:
                conditions.append('kit_missing_receiving_positions')
            inspection={'floor_at_collection':{'required_layout':room['plans'][side],'installed_for':room['occupant'],
                                               'stages_installed':room['installed']},
                        'unmet_conditions':conditions}
        status=conditions[0] if conditions else 'ready'
        if inspection and len(conditions)>1:
            status='kit_multiple_collection_conditions'
        receipts[side]={'cycle':cycle,'kit':kit['id'] if kit else None,'status':status,**inspection,
                        'collection_result':'loaded' if status=='ready' else 'not_collected',
                        'equipment_used':{owner:item['item'] for owner,item in state['loading_equipment'].items()}
                                         if status=='ready' else {},
                        'missing_release_owners':missing}
        if dock:
            receipts[side]['dock_appointment_at_departure']=copy.deepcopy(dock)
        if ticket:
            receipts[side]['collection_ticket']={'id':ticket['id'],'status':ticket['status'],'equipment_account':ticket['equipment_account']}
            if 'custody' in ticket:
                receipts[side]['collection_ticket']['custody_at_collection']=ticket['custody'].copy()
                if ticket['custody']['location']=='guest_loading_dock':
                    ticket['custody']={'location':'venue_equipment_depot','operator':'carrier return','cycle':cycle,'tick':state['tick']}
            if sheet:
                receipts[side]['collection_ticket'].update(gate_pass=ticket['gate_pass'],driver_list=sheet.copy())
        if status=='ready' and ledger and not cutoffs:
            issue_equipment_invoice(state,ledger,side,kit['id'],cycle)
        if status=='ready' and 'guest_handling_rate_usd' in pickup and 'handling_reservations' not in pickup:
            owner='B' if side=='A' else 'A'
            receipts[side]['handling_invoice']={'payer':owner,'payee':'carrier','item':state['loading_equipment'][owner]['item'],
                                               'amount_usd':pickup['guest_handling_rate_usd']}
    if 'rental_deposits' in pickup:
        clear_rental_deposits(pickup,through_cycle)
    if 'hall_unloading' in pickup:
        close_hall_arrivals(pickup,through_cycle)
    for form in pickup.get('guest_access_requests',[]):
        if form['status']=='pending' and form['consignment'] in receipts:
            form.update(status='expired_at_collection',closed_cycle=receipts[form['consignment']]['cycle'])
    if len(receipts)==2:
        pickup['loaded_kits']={side:r['kit'] for side,r in receipts.items() if r['status']=='ready'}
        pickup['missing_equipment_releases']={
            side:{'kit':r['kit'],'equipment_owners':r.get('missing_release_owners',r.get('equipment_owners',[]))}
            for side,r in receipts.items() if 'kit_missing_equipment_release' in r.get('unmet_conditions',[r['status']])}


def collect_due(state, through_cycle):
    for slot, pickup in state.get('kit_pickups', {}).items():
        if 'appointments' in pickup:
            collect_appointments(state,slot,pickup,through_cycle)
            continue
        if pickup['cycle'] <= through_cycle and 'loaded_kits' not in pickup:
            pickup['loaded_kits'] = {kit['swarm']:kit['id'] for kit in state['venue_kits']
                                     if kit['slot'] == slot and kit['status'] == 'ready'
                                     and kit['ready_round'] <= pickup['cycle']}
            if 'loading_equipment' in state:
                missing={}
                for side in list(pickup['loaded_kits']):
                    unavailable=[owner for owner,item in state['loading_equipment'].items()
                                 if side not in item['consignments']]
                    if unavailable:
                        missing[side]={'kit':pickup['loaded_kits'].pop(side),'equipment_owners':unavailable}
                pickup['missing_equipment_releases']=missing


def release_elapsed(state, slot):
    for kit in state['venue_kits']:
        if kit['slot'] == slot and kit['status'] in {'in_production','queued'}:
            kit.update(status='expired', station=None, expired_round=state['round'])
            resolve_advance_fee(state, kit, state['tick'])
    admit(state['venue_kits'],state['round'])
