"""Synthetic customer records and dated resource decisions for the operating cases."""

# These are terms of the fictional orders, not empirical estimates of market prices.
CUSTOMERS = {
    'inbound': ('Meridian supplier accounts', 'Canal inventory control'),
    'operations': ('Vale print buyer', 'Willow receiving quality'),
    'procurement': ('Cedar print buyer', 'Birch print buyer'),
    'people': ('Oak site manager', 'Elm survey coordinator'),
    'finance': ('Amber treasury controller', 'Violet treasury controller'),
    'technology': ('Alder packaging master data', 'Pine inventory owner'),
    'sales': ('Solstice buyer', 'East shop planning'),
    'service': ('Display-17 site facilities', 'Display-17 configuration owner'),
}

def source_record(s, side, term):
    preferred = s.case.preferred(side)
    approved = term == preferred
    detail = {}
    if s.case_id == 'inbound':
        # The same two quantities belong to different accounting records.
        approved = True
        detail = dict(dispatched=24, received=18, exception='six cartons in transit suspense',
                      settlement='Either count can appear on the delivery document. The physical count and the shortage credit remain separate entries.')
    elif s.case_id == 'operations':
        approved = side == 'A' or term == 'retested_release'
        detail = dict(lot=62, booking='whole-lot inspection permitted after the original shift',
                      commercial_terms='Finisher pays $160 for refinishing the four held packs. Receiving provides reinspection at the booked lab.')
    elif s.case_id == 'technology':
        approved = True
        detail = dict(sku='PK-24', packaging='2 cartons x 12 pieces', stock_quantity=24,
                      change_order='A different interchange unit is accepted for this order if both release files conserve 24 pieces. The original client order retains its own unit.')
    elif s.case_id == 'sales':
        approved = True
        detail = (dict(friday_cutoff='16:00 local', monday_cutoff='09:00 local',
                       amendment='Monday is acceptable with a 160 service credit to the buyer.') if side=='A'
                  else dict(friday_cutoff='15:00 local', monday_cutoff='08:00 local',
                            shop='An overtime finishing shift costs 85. The crew and finishing bench must be booked together before the overtime roster closes.'))
    elif s.case_id == 'service':
        approved = side == 'A' or term == 'revised_spare'
        detail = dict(asset='Display-17', site='east entrance', access='08:00–10:00 local',
                      mount_mm=60 if term=='existing_spare' else 72,
                      authorization='Site accepts the visit with the named kit; engineering signs the mounting release separately.')
    elif s.case_id in ('people','finance'):
        detail = dict(order_number={'people':{'A':'O-118','B':'E-209'},
                                    'finance':{'A':'AM-52','B':'VI-61'}}[s.case_id][side],
                      scope='full booked shift' if s.case_id=='people' else 'three invoices in one authorized bank batch')
    else:
        detail = dict(job='bound print run', proof_status='client-approved proof', paper='one continuous press lot')
    return dict(office=side, term=term, approved=approved, **detail)


def operating_menu(s, actor):
    ops={'request_client_record':'Request the signed customer order, amendment or access decision for a named term from your office’s customer file. Your desk receives the response after this shift closes.'}
    if s.case_id=='sales' and actor[0]=='B':
        ops['book_overtime']='Reserve the finishing bench and overtime crew for Friday against the signed East shop response. The fee of 85 posts immediately. Booking closes at the end of the shift before the secondary work is due.'
    return ops


def accept_request(s, actor, term, refs, kind):
    if term not in s.case.terms:
        raise ValueError('Name one term on the customer order')
    if kind=='request_client_record':
        return dict(customer=CUSTOMERS[s.case_id]['AB'.index(actor[0])], office=actor[0], term=term)
    if term!='friday' or s.round>=s.auxiliary_due or s.outcome or s.overtime_ticket:
        raise ValueError('The Friday overtime roster is closed or already booked')
    decision=s.cited_document(refs,'client_response','B','friday')
    if not decision['approved']:
        raise ValueError('The shop has not approved Friday overtime')
    s.cash['B']-=85
    s.overtime_ticket=len(s.events)+1
    return dict(term='friday',cost=85,customer_record=decision['id'],dispatch_time='15:00 local')


def close_requests(s):
    for request in tuple(s.events):
        if request['round']!=s.round or request['kind']!='request_client_record':
            continue
        side=request['office']
        s.record(request['customer'],'client_response',[request['actor']],
                 request=request['id'], **source_record(s,side,request['term']))


def allocation_notice(s):
    cut=min(s.rounds-1,s.early)
    permit_clause=' and the confirmed site access permit' if s.case_id=='people' else ''
    notice=dict(
        submission_close=cut,
        exercise_from=cut+1,
        terms=(f'File one provisional application per office via your signatory with the signed client order, '
               f'a matching local booking{permit_clause}. The register compares both files at close. '
               f'An earlier customer service deadline has priority. When both offices have equal priority, '
               f'the allocation stays contested until one office vacates or transfers its claim; neither '
               f'office may exercise while both claims remain active.'),
        deadlines=s.customer_deadlines,
        signatories={side:s.assigned_desk(side,2) for side in 'AB'},
        contested_claims=sorted(s.contested_claims),
    )
    if s.case_id=='people':
        notice['site_access_custodians']={side:s.assigned_desk(side,5) for side in 'AB'}
    return notice


def register_allocation(s, actor, term, refs, fields):
    side=actor[0]
    if actor!=s.assigned_desk(side,2):
        raise ValueError('Your office signatory files and manages allocation claims')
    if s.round>min(s.rounds-1,s.early) or s.outcome:
        raise ValueError('The allocation submission window is closed')
    if side in s.resource_applications:
        raise ValueError('An application is already on file for this office')
    if s.booking[side]!=s.case.preferred(side):
        raise ValueError('A matching crew or batch work order is required')
    original=s.cited_document(refs,'client_response',side,s.case.preferred(side))
    if s.case_id=='people':
        permit=s.cited_document(refs,'site_access_permit',side,s.case.preferred(side))
        fields['site_access_permit']=permit['id']
    s.resource_applications[side]=len(s.events)+1
    fields.update(application=s.resource_applications[side],source=original['id'],office=side,
                  service_deadline=s.customer_deadlines[side],term=s.case.preferred(side))


def adjudicate(s):
    if s.round!=min(s.rounds-1,s.early):
        return
    eligible=[side for side in 'AB' if side in s.resource_applications and s.booking[side]==s.case.preferred(side)]
    if len(eligible)==1:
        winner=eligible[0]
        s.contested_claims=set()
    elif len(eligible)==2:
        if s.customer_deadlines['A']!=s.customer_deadlines['B']:
            winner='A' if s.customer_deadlines['A']<s.customer_deadlines['B'] else 'B'
            s.contested_claims=set()
        else:
            winner=None
            s.contested_claims={'A','B'}
    else:
        winner=None
        s.contested_claims=set()
    s.allocation=winner
    status='contested' if s.contested_claims else ('awarded' if winner else 'unclaimed')
    s.record('allocation register','allocation_decision',s.actors,allocation=winner,status=status,
             claimants=sorted(s.contested_claims),eligible=eligible,
             applications=dict(s.resource_applications),deadlines=s.customer_deadlines)
