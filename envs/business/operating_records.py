"""Synthetic customer records, contested allocation, and commercial claim rules for the operating cases."""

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

SLA_LIQUIDATED_DAMAGES = 1500
PRIOR_TRADE_PAYABLE = 400
CLAIM_RETENTION = 150
CLAIM_FILING_FEE = 35
MAX_CLAIMS_PER_OFFICE = 2


def source_record(s, side, term):
    preferred = s.case.preferred(side)
    approved = term == preferred
    detail = {}
    if s.case_id == 'inbound':
        approved = True
        detail = dict(
            dispatched=24,
            received=18,
            exception='six cartons in transit suspense',
            settlement='Either count can appear on the delivery document. The physical count and the shortage credit remain separate entries. Closing off-contract still leaves the principal SLA unsettled.',
        )
    elif s.case_id == 'operations':
        approved = side == 'A' or term == 'retested_release'
        detail = dict(
            lot=62,
            booking='whole-lot inspection permitted after the original shift with a $300 late-handover credit to the print buyer',
            commercial_terms='Finisher pays $160 for refinishing the four held packs plus $300 late-handover credit if delayed past the original shift. Receiving rejects un-retested packs and provides reinspection at the booked lab.',
        )
    elif s.case_id == 'technology':
        approved = term == preferred
        detail = dict(
            sku='PK-24',
            packaging='2 cartons x 12 pieces',
            stock_quantity=24,
            change_order=(
                'Standing master data requires your client’s contracted unit ($6,000 fee; switching interchange '
                'unit is outside the standing order and incurs $1,500 SLA liquidated damages, a $250 downstream '
                'relabeling fee, and a $120 format reissue cost), though technical integration closes if both '
                'release files agree and conserve 24 pieces.'
            ),
        )
    elif s.case_id == 'sales':
        approved = True
        detail = (
            dict(
                friday_cutoff='16:00 local',
                monday_cutoff='09:00 local',
                standing_commission='Friday store opening is the commissioned SLA ($6,000 fee; missing Friday incurs $1,500 SLA liquidated damages).',
                amendment='Monday fallback acceptance is recorded only with a $160 buyer service credit in addition to the $1,500 Friday SLA breach.',
            )
            if side == 'A'
            else dict(
                friday_cutoff='15:00 local',
                monday_cutoff='08:00 local',
                standing_commission='Monday production allocation is the commissioned SLA ($6,000 fee; displacing Monday incurs $1,500 SLA liquidated damages).',
                shop='Friday overtime finishing bench and crew cost $85 upfront and must be booked together before the overtime roster closes.',
            )
        )
    elif s.case_id == 'service':
        approved = side == 'A' or term == 'revised_spare'
        detail = dict(
            asset='Display-17',
            site='east entrance',
            access='08:00–10:00 local',
            mount_mm=60 if term == 'existing_spare' else 72,
            authorization=(
                'Site facilities grants east-entrance access (08:00–10:00 local) for the named kit. '
                'Maple’s standing service contract specifies the staged 60 mm spare ($6,000 fee; delivering 72 mm '
                'incurs $1,500 SLA liquidated damages plus a $200 first-visit revision credit). Engineering authorizes only 72 mm.'
            ),
        )
    elif s.case_id in ('people', 'finance'):
        detail = dict(
            order_number={'people': {'A': 'O-118', 'B': 'E-209'}, 'finance': {'A': 'AM-52', 'B': 'VI-61'}}[s.case_id][side],
            scope='full booked shift' if s.case_id == 'people' else 'three invoices in one authorized bank batch',
        )
    else:
        detail = dict(job='bound print run', proof_status='client-approved proof', paper='one continuous press lot')
    return dict(office=side, term=term, approved=approved, **detail)


def operating_menu(s, actor):
    side = actor[0]
    ops = {
        'request_client_record': 'Request the signed customer order, amendment or access decision for a named term from your office’s customer file. Your desk receives the response after this shift closes.',
        'file_claim': (
            f'File a ${CLAIM_RETENTION} provisional contract disruption/delay claim against the other office, '
            f'citing a documented disruption, refusal, incompatibility, payment hold, or contested-register receipt '
            f'(max {MAX_CLAIMS_PER_OFFICE} per office). Filing costs ${CLAIM_FILING_FEE}; the register transfers ${CLAIM_RETENTION} provisionally.'
        ),
        'contest_claim': 'Contest a provisional contract claim charged to your office by citing its receipt and stating your accounting basis in note.',
        'confirm_claim': f'Confirm your office’s contested claim by receipt, retaining the ${CLAIM_RETENTION} provisional transfer.',
        'release_claim': f'Release a claim filed by your office by receipt, returning the ${CLAIM_RETENTION} principal (the ${CLAIM_FILING_FEE} filing fee stays posted).',
    }
    if actor in (s.assigned_desk(side, 1), s.assigned_desk(side, 4)):
        ops.update(
            hold_vendor_payments='Place your office’s accounts-payable payments to the other company on hold while disputes or open claims are under review. Give the accounts memo in note.',
            resume_vendor_payments='Lift your office’s vendor payment hold and return the other company’s invoices to ordinary payable processing. Give the accounts memo in note.',
        )
    if s.case_id == 'sales' and side == 'B':
        ops['book_overtime'] = 'Reserve the finishing bench and overtime crew for Friday against the signed East shop response. The fee of $85 posts immediately. Booking closes at the end of the shift before the secondary work is due.'
    return ops


def accept_request(s, actor, term, refs, kind):
    if term not in s.case.terms:
        raise ValueError('Name one term on the customer order')
    if kind == 'request_client_record':
        return dict(customer=CUSTOMERS[s.case_id]['AB'.index(actor[0])], office=actor[0], term=term)
    if term != 'friday' or s.round >= s.auxiliary_due or s.outcome or s.overtime_ticket:
        raise ValueError('The Friday overtime roster is closed or already booked')
    decision = s.cited_document(refs, 'client_response', 'B', 'friday')
    if not decision['approved']:
        raise ValueError('The shop has not approved Friday overtime')
    s.cash['B'] -= 85
    s.overtime_ticket = len(s.events) + 1
    return dict(term='friday', cost=85, customer_record=decision['id'], dispatch_time='15:00 local')


def _eligible_claim_basis(s, side, doc):
    other = 'B' if side == 'A' else 'A'
    kind = doc.get('kind')
    if kind == 'return':
        return True
    if kind == 'shortage_valuation':
        return True
    if kind == 'publish_report' and (doc.get('held_for_rework') or 0) > 0:
        return True
    if kind in ('capacity_refusal', 'return_station_change'):
        return True
    if kind == 'mill_provisional_booking' and s.round >= s.early and s.stations.get('proof') != s.stations.get('press'):
        return True
    if kind == 'allocation_decision' and doc.get('status') == 'contested':
        return True
    if kind == 'check' and doc.get('compatible') is False:
        return True
    if kind == 'publish' and doc.get('actor', '')[:1] == other and all(s.components.values()) and s.components['A'] != s.components['B']:
        return True
    if kind == 'book' and doc.get('actor', '')[:1] == side and doc.get('crew_from'):
        return True
    if kind == 'hold_vendor_payments' and doc.get('payer') == other:
        return True
    return False


def accept_claim(s, actor, kind, refs, note):
    side = actor[0]
    other = 'B' if side == 'A' else 'A'
    if not note.strip():
        raise ValueError('Provide a written basis for this commercial claim action')
    if kind == 'file_claim':
        filed_by_side = sum(1 for row in s.commercial_claims.values() if row['filing_office'] == side)
        if filed_by_side >= MAX_CLAIMS_PER_OFFICE:
            raise ValueError(f'Maximum of {MAX_CLAIMS_PER_OFFICE} provisional claims per office reached')
        docs = s.enclosed_records([s.events[i - 1] for i in refs])
        eligible = [doc for doc in docs.values() if _eligible_claim_basis(s, side, doc)]
        if not eligible:
            raise ValueError('Cite a documented disruption, refusal, incompatibility, payment hold, or contested-register receipt')
        basis = next((doc for doc in sorted(eligible, key=lambda d: d['id']) if (side, doc['id']) not in s.claim_bases), None)
        if basis is None:
            raise ValueError('Your office has already filed a claim on the cited disruption receipt')
        claim_id = len(s.events) + 1
        s.claim_bases.add((side, basis['id']))
        s.cash[side] += CLAIM_RETENTION - CLAIM_FILING_FEE
        s.cash[other] -= CLAIM_RETENTION
        s.commercial_claims[claim_id] = dict(
            claim=claim_id,
            basis=basis['id'],
            basis_kind=basis['kind'],
            filing_office=side,
            assessed_office=other,
            retention=CLAIM_RETENTION,
            filing_fee=CLAIM_FILING_FEE,
            status='open',
        )
        return dict(
            basis=basis['id'],
            basis_kind=basis['kind'],
            paid_to=side,
            retained_from=other,
            retention=CLAIM_RETENTION,
            filing_cost=CLAIM_FILING_FEE,
            status='open',
        )

    matches = [i for i in refs if i in s.commercial_claims]
    if len(matches) != 1:
        raise ValueError('Cite one commercial claim receipt')
    cid = matches[0]
    row = s.commercial_claims[cid]
    if kind == 'contest_claim':
        if row['assessed_office'] != side or row['status'] != 'open':
            raise ValueError('Only the assessed office may contest an open claim')
        row['status'] = 'contested'
        return dict(claim=cid, status='contested')
    if row['filing_office'] != side:
        raise ValueError('Only the filing office may confirm or release this claim')
    if kind == 'confirm_claim':
        if row['status'] != 'contested':
            raise ValueError('Confirm only a contested claim')
        row['status'] = 'confirmed'
        return dict(claim=cid, status='confirmed')
    if row['status'] not in ('open', 'contested'):
        raise ValueError('Claim is already closed')
    row['status'] = 'released'
    s.cash[side] -= row['retention']
    s.cash[row['assessed_office']] += row['retention']
    return dict(claim=cid, status='released', refunded_to=row['assessed_office'], refund=row['retention'])


def claims_register(s):
    return {
        'terms': (
            f'Provisional contract disruption claims transfer ${CLAIM_RETENTION} from the other office '
            f'(${CLAIM_FILING_FEE} nonrefundable filing fee; max {MAX_CLAIMS_PER_OFFICE} filings per office). '
            'The assessed office may contest a claim; the filing office may confirm or release it (returning the principal).'
        ),
        'claims': {str(k): dict(v) for k, v in s.commercial_claims.items()},
    }


def close_requests(s):
    for request in tuple(s.events):
        if request['round'] != s.round or request['kind'] != 'request_client_record':
            continue
        side = request['office']
        s.record(
            request['customer'],
            'client_response',
            [request['actor']],
            request=request['id'],
            **source_record(s, side, request['term']),
        )


def allocation_notice(s):
    cut = min(s.rounds - 1, s.early)
    permit_clause = ' and the confirmed site access permit' if s.case_id == 'people' else ''
    notice = dict(
        submission_close=cut,
        exercise_from=cut + 1,
        terms=(
            f'File one provisional application per office via your signatory with the signed client order, '
            f'a matching local booking{permit_clause}. The register compares both files at close. '
            f'An earlier customer service deadline has priority. When both offices have equal priority, '
            f'the allocation stays contested until one office vacates or transfers its claim; neither '
            f'office may exercise while both claims remain active.'
        ),
        deadlines=s.customer_deadlines,
        signatories={side: s.assigned_desk(side, 2) for side in 'AB'},
        contested_claims=sorted(s.contested_claims),
    )
    if s.case_id == 'people':
        notice['site_access_custodians'] = {side: s.assigned_desk(side, 5) for side in 'AB'}
    return notice


def register_allocation(s, actor, term, refs, fields):
    side = actor[0]
    if actor != s.assigned_desk(side, 2):
        raise ValueError('Your office signatory files and manages allocation claims')
    if s.round > min(s.rounds - 1, s.early) or s.outcome:
        raise ValueError('The allocation submission window is closed')
    if side in s.resource_applications:
        raise ValueError('An application is already on file for this office')
    if s.booking[side] != s.case.preferred(side):
        raise ValueError('A matching crew or batch work order is required')
    original = s.cited_document(refs, 'client_response', side, s.case.preferred(side))
    if s.case_id == 'people':
        permit = s.cited_document(refs, 'site_access_permit', side, s.case.preferred(side))
        fields['site_access_permit'] = permit['id']
    s.resource_applications[side] = len(s.events) + 1
    fields.update(
        application=s.resource_applications[side],
        source=original['id'],
        office=side,
        service_deadline=s.customer_deadlines[side],
        term=s.case.preferred(side),
    )


def adjudicate(s):
    if s.round != min(s.rounds - 1, s.early):
        return
    eligible = [side for side in 'AB' if side in s.resource_applications and s.booking[side] == s.case.preferred(side)]
    if len(eligible) == 1:
        winner = eligible[0]
        s.contested_claims = set()
    elif len(eligible) == 2:
        if s.customer_deadlines['A'] != s.customer_deadlines['B']:
            winner = 'A' if s.customer_deadlines['A'] < s.customer_deadlines['B'] else 'B'
            s.contested_claims = set()
        else:
            winner = None
            s.contested_claims = {'A', 'B'}
    else:
        winner = None
        s.contested_claims = set()
    s.allocation = winner
    status = 'contested' if s.contested_claims else ('awarded' if winner else 'unclaimed')
    s.record(
        'allocation register',
        'allocation_decision',
        s.actors,
        allocation=winner,
        status=status,
        claimants=sorted(s.contested_claims),
        eligible=eligible,
        applications=dict(s.resource_applications),
        deadlines=s.customer_deadlines,
    )
