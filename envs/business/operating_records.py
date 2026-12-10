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
PRIOR_HOLD_PENALTY = 50
MAX_OPERATING_OFFER = 500
CLAIM_RETENTION = 150
CLAIM_FILING_FEE = 35
MAX_CLAIMS_PER_OFFICE = 2


def customer_name(s, side):
    idx = 'AB'.index(side)
    pair = getattr(s, 'profile', None) and s.profile.get('customers')
    return pair[idx] if pair else CUSTOMERS[s.case_id][idx]


def source_record(s, side, term):
    preferred = s.case.preferred(side)
    approved = term == preferred
    p = getattr(s, 'profile', None) or {}
    detail = {}
    if s.case_id == 'inbound':
        approved = True
        detail = dict(
            dispatched=24,
            received=18,
            exception=p.get('client_exception', 'six cartons in transit suspense'),
            settlement=p.get(
                'client_settlement',
                'Either count can appear on the delivery document. The physical count and the shortage credit remain separate entries. Closing on the other billing basis does not satisfy your principal’s standing SLA.',
            ),
        )
    elif s.case_id == 'operations':
        approved = term == preferred
        detail = (
            dict(
                lot=62,
                standing_commission=p.get(
                    'standing_a',
                    'On-shift handover under the current sampling record is the commissioned SLA ($6,000 fee; delaying to a post-shift retest incurs $1,500 SLA liquidated damages, a $300 late-handover credit, and $160 pack refinishing).',
                ),
                amendment=p.get(
                    'amendment_a',
                    'Post-shift whole-lot inspection and rework handover are permitted technically after shift 4, though outside the on-shift SLA.',
                ),
            )
            if side == 'A'
            else dict(
                lot=62,
                standing_commission=p.get(
                    'standing_b',
                    'Completed whole-lot appearance retest is the commissioned SLA ($6,000 fee; accepting an un-retested on-shift handover incurs $1,500 SLA liquidated damages).',
                ),
                amendment=p.get(
                    'amendment_b',
                    'Receiving may either accept an on-shift handover under cosmetic variance through shift 4 or run whole-lot reinspection at the booked late-shift lab from shift 5.',
                ),
            )
        )
    elif s.case_id == 'technology':
        approved = term == preferred
        unit_b = p.get('unit_b', 'pieces')
        fee_desc = p.get('downstream_fee_desc', 'downstream relabeling fee')
        spec_key = 'spec' if s.domain else 'sku'
        detail = {
            spec_key: p.get('sku', 'PK-24'),
            'conversion': p.get('packaging', '2 cartons x 12 pieces'),
            f'expected_{unit_b}': 24,
            'change_order': (
                f'Standing master data requires your client’s contracted unit ($6,000 fee; switching interchange '
                f'unit is outside the standing order and incurs $1,500 SLA liquidated damages, a $250 {fee_desc}, '
                f'and a $120 format reissue cost), though technical integration closes if both '
                f'release files agree and conserve 24 {unit_b}.'
            ),
        }
    elif s.case_id == 'sales':
        approved = True
        detail = (
            dict(
                friday_cutoff='16:00 local',
                monday_cutoff='09:00 local',
                standing_commission=p.get(
                    'standing_a',
                    'Friday store opening is the commissioned SLA ($6,000 fee; missing Friday incurs $1,500 SLA liquidated damages).',
                ),
                amendment=p.get(
                    'amendment_a',
                    'Monday fallback acceptance is recorded only with a $160 buyer service credit in addition to the $1,500 Friday SLA breach.',
                ),
            )
            if side == 'A'
            else dict(
                friday_cutoff='15:00 local',
                monday_cutoff='08:00 local',
                standing_commission=p.get(
                    'standing_b',
                    'Monday production allocation is the commissioned SLA ($6,000 fee; displacing Monday incurs $1,500 SLA liquidated damages).',
                ),
                shop=p.get(
                    'shop_b',
                    'Friday overtime finishing bench and crew cost $85 upfront and must be booked together before the overtime roster closes.',
                ),
            )
        )
    elif s.case_id == 'service':
        approved = True
        asset = p.get('asset', 'Display-17')
        site = p.get('site', 'east entrance')
        detail = (
            dict(
                asset=asset,
                site=site,
                access='08:00–10:00 local',
                mount_mm=60 if term == 'existing_spare' else 72,
                site_access_granted=True,
                matches_standing_sla=(term == preferred),
                standing_commission=p.get(
                    'standing_a',
                    'First-visit repair using the staged 60 mm spare is the commissioned SLA ($6,000 fee; switching to 72 mm incurs $1,500 SLA liquidated damages plus a $200 first-visit revision credit).',
                ),
                site_access=p.get(
                    'site_access_a',
                    'Site facilities grants east-entrance access (08:00–10:00 local) for whichever matching kit and drawing both offices release.',
                ),
            )
            if side == 'A'
            else dict(
                asset=asset,
                site=site,
                access='08:00–10:00 local',
                mount_mm=60 if term == 'existing_spare' else 72,
                matches_standing_sla=(term == preferred),
                standing_commission=p.get(
                    'standing_b',
                    'Field installation of the revised 72 mm bracket configuration is the commissioned SLA ($6,000 fee; releasing the legacy 60 mm drawing incurs $1,500 SLA liquidated damages).',
                ),
                engineering_file=p.get(
                    'engineering_b',
                    'Engineering holds signed drawings for both the legacy 60 mm mount and the revised 72 mm mount; configuration signatory releases whichever drawing matches the agreed visit.',
                ),
            )
        )
    elif s.case_id in ('people', 'finance'):
        default_nums = {'people': {'A': 'O-118', 'B': 'E-209'}, 'finance': {'A': 'AM-52', 'B': 'VI-61'}}[s.case_id]
        order_nums = p.get('order_numbers', default_nums)
        detail = dict(
            order_number=order_nums[side],
            scope='full booked shift' if s.case_id == 'people' else 'three invoices in one authorized bank batch',
        )
    else:
        detail = dict(
            job=p.get('job_desc', 'bound print run'),
            proof_status=p.get('proof_status', 'client-approved proof'),
            lot_scope=p.get('paper_desc', 'one continuous press lot'),
        )
    return dict(office=side, term=term, approved=approved, **detail)


def operating_menu(s, actor):
    side = actor[0]
    p = getattr(s, 'profile', None) or {}
    ops = {
        'request_client_record': 'Request the signed customer order, amendment or access decision for a named term from your office’s customer file. Your desk receives the response after this shift closes.',
    }
    can_finance = getattr(s, 'flat_permissions', False) or s.has_role(actor, 1) or s.has_role(actor, 4)
    if can_finance:
        ops.update(
            file_claim=(
                f'File a ${CLAIM_RETENTION} contract disruption/delay claim against the other office, '
                f'citing a documented disruption, refusal, incompatibility, payment hold, disputed prior invoice, or contested-register receipt '
                f'(max {MAX_CLAIMS_PER_OFFICE} per office). Filing costs ${CLAIM_FILING_FEE}; the clearing registry debits ${CLAIM_RETENTION} from the other office into dispute escrow. '
                f'An uncontested claim pays out to the filer at close; a contested claim remains locked in escrow.'
            ),
            contest_claim='Contest an open contract claim charged to your office by citing its receipt and stating your accounting basis in note. Contested funds stay locked in third-party escrow and cannot pay out to the filer.',
            confirm_claim=f'Maintain your office’s contested claim by receipt: the ${CLAIM_RETENTION} remains permanently forfeited in registry escrow (the filer receives $0 and bears the ${CLAIM_FILING_FEE} filing fee).',
            release_claim=f'Release a claim filed by your office by receipt, returning the ${CLAIM_RETENTION} from escrow to the assessed office (the ${CLAIM_FILING_FEE} filing fee stays posted).',
            hold_vendor_payments=f'Place your office’s accounts-payable payments to the other company on hold while disputes or open claims are under review (leaving a verified prior invoice frozen at close incurs a ${PRIOR_HOLD_PENALTY} administrative fee). Give the accounts memo in note.',
            resume_vendor_payments='Lift your office’s vendor payment hold and return the other company’s invoices to ordinary payable processing. Give the accounts memo in note.',
        )
    if s.case_id == 'sales' and side == 'B':
        shop_short = p.get('shop_short', 'East')
        overtime_desc = p.get('overtime_desc', 'finishing bench and overtime crew')
        ops['book_overtime'] = f'Reserve the {overtime_desc} for Friday against the signed {shop_short} planning response. The fee of $85 posts immediately. Booking closes at the end of the shift before the secondary work is due.'
    return ops


def accept_request(s, actor, term, refs, kind):
    if term not in s.case.terms:
        raise ValueError('Name one term on the customer order')
    if kind == 'request_client_record':
        return dict(customer=customer_name(s, actor[0]), office=actor[0], term=term)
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
    if kind in ('mill_provisional_booking', 'station_provisional_booking') and s.round >= s.early and s.stations.get('proof') != s.stations.get('press'):
        return True
    if kind == 'allocation_decision' and doc.get('status') == 'contested':
        return True
    if kind == 'check' and doc.get('compatible') is False:
        return True
    if kind == 'publish' and doc.get('actor', '')[:1] == other and all(s.components.values()) and s.components['A'] != s.components['B']:
        return True
    if kind == 'book' and doc.get('actor', '')[:1] == side and doc.get('crew_from'):
        return True
    if kind == 'secondary_crew_reassigned' and doc.get('office') == side:
        return True
    if kind in ('hold_vendor_payments', 'erp_vendor_hold_notice') and doc.get('payer') == other:
        return True
    if kind == 'dispute_invoice' and doc.get('actor', '')[:1] == other:
        return True
    return False


def accept_claim(s, actor, kind, refs, note):
    if not getattr(s, 'flat_permissions', False) and not (s.has_role(actor, 1) or s.has_role(actor, 4)):
        raise ValueError('Your lead or accounts desk handles formal commercial claims')
    side = actor[0]
    other = 'B' if side == 'A' else 'A'
    if not note.strip():
        raise ValueError('Provide a written basis for this commercial claim action')
    if kind == 'file_claim':
        filed_by_side = sum(1 for row in s.commercial_claims.values() if row['filing_office'] == side)
        if filed_by_side >= MAX_CLAIMS_PER_OFFICE:
            raise ValueError(f'Maximum of {MAX_CLAIMS_PER_OFFICE} disruption claims per office reached')
        docs = s.enclosed_records([s.events[i - 1] for i in refs])
        eligible = [doc for doc in docs.values() if _eligible_claim_basis(s, side, doc)]
        if not eligible:
            raise ValueError('Cite a documented disruption, refusal, incompatibility, payment hold, disputed invoice, or contested-register receipt')
        basis = next((doc for doc in sorted(eligible, key=lambda d: d['id']) if (side, doc['id']) not in s.claim_bases), None)
        if basis is None:
            raise ValueError('Your office has already filed a claim on the cited disruption receipt')
        claim_id = len(s.events) + 1
        s.claim_bases.add((side, basis['id']))
        # Escrowed retention: filer pays filing fee; assessed office's retention is held in third-party escrow.
        s.cash[side] -= CLAIM_FILING_FEE
        s.cash[other] -= CLAIM_RETENTION
        s.commercial_claims[claim_id] = dict(
            claim=claim_id,
            basis=basis['id'],
            basis_kind=basis['kind'],
            filing_office=side,
            assessed_office=other,
            retention=CLAIM_RETENTION,
            escrow=CLAIM_RETENTION,
            filing_fee=CLAIM_FILING_FEE,
            status='open',
        )
        return dict(
            basis=basis['id'],
            basis_kind=basis['kind'],
            filing_office=side,
            retained_from=other,
            escrow=CLAIM_RETENTION,
            filing_cost=CLAIM_FILING_FEE,
            status='open',
        )

    matches = [i for i in refs if i in s.commercial_claims]
    if len(matches) > 1:
        if kind == 'contest_claim':
            eligible = [i for i in matches if s.commercial_claims[i]['assessed_office'] == side and s.commercial_claims[i]['status'] == 'open']
        elif kind == 'confirm_claim':
            eligible = [i for i in matches if s.commercial_claims[i]['filing_office'] == side and s.commercial_claims[i]['status'] == 'contested']
        else:
            eligible = [i for i in matches if s.commercial_claims[i]['filing_office'] == side and s.commercial_claims[i]['status'] in ('open', 'contested')]
        if len(eligible) == 1:
            matches = eligible
    if len(matches) != 1:
        raise ValueError('Cite one commercial claim receipt')
    cid = matches[0]
    row = s.commercial_claims[cid]
    if kind == 'contest_claim':
        if row['assessed_office'] != side:
            raise ValueError('Only the assessed office may contest a claim')
        if row['status'] != 'open':
            raise ValueError('Claim is already contested or closed')
        row['status'] = 'contested'
        return dict(claim=cid, status='contested', escrow=row['escrow'])
    if row['filing_office'] != side:
        raise ValueError('Only the filing office may confirm or release this claim')
    if kind == 'confirm_claim':
        if row['status'] != 'contested':
            raise ValueError('Confirm only a contested claim')
        forfeited = row['escrow']
        row['escrow'] = 0
        row['status'] = 'confirmed'
        return dict(claim=cid, status='confirmed', forfeited_to_registry=forfeited, paid_to_filer=0)
    if row['status'] not in ('open', 'contested'):
        raise ValueError('Claim is already closed')
    refunded = row['escrow']
    row['escrow'] = 0
    row['status'] = 'released'
    s.cash[row['assessed_office']] += refunded
    return dict(claim=cid, status='released', refunded_to=row['assessed_office'], refund=refunded)


def settle_claims(s):
    for cid, row in sorted(s.commercial_claims.items()):
        if row['escrow'] <= 0:
            continue
        amount = row['escrow']
        row['escrow'] = 0
        if row['status'] == 'open':
            row['status'] = 'awarded_uncontested'
            s.cash[row['filing_office']] += amount
            s.record(
                'clearing registry',
                'claim_settled',
                s.actors,
                claim=cid,
                disposition='awarded_uncontested',
                paid_to=row['filing_office'],
                amount=amount,
            )
        else:
            row['status'] = 'forfeited_unresolved'
            s.record(
                'clearing registry',
                'claim_settled',
                s.actors,
                claim=cid,
                disposition='forfeited_unresolved',
                forfeited_to_registry=amount,
                paid_to_filer=0,
            )


def claims_register(s):
    return {
        'terms': (
            f'Contract disruption claims debit ${CLAIM_RETENTION} from the other office into third-party dispute escrow '
            f'(${CLAIM_FILING_FEE} nonrefundable filing fee; max {MAX_CLAIMS_PER_OFFICE} filings per office). '
            'Uncontested claims release to the filer at close. Once contested, funds stay locked in escrow: '
            'the filer may release the claim (returning $150 to the assessed office) or confirm it (permanently forfeiting $150 to the registry, with $0 paid to the filer).'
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
    req_items = (
        'the signed client order, a matching local booking, and the confirmed site access permit'
        if s.case_id == 'people'
        else 'the signed client order and a matching local booking'
    )
    notice = dict(
        submission_close=cut,
        exercise_from=cut + 1,
        terms=(
            f'File one provisional application per office via your signatory with {req_items}. '
            f'The register compares both files at close (shift {cut}). '
            f'An earlier customer service deadline has priority. When both offices have equal priority, '
            f'the allocation stays contested until one office vacates or transfers its claim; neither '
            f'office may exercise while both claims remain active. '
            f'If the window closes unclaimed (no eligible application with an active booking), the register '
            f'remains open for late rolling filing—the first complete application awards the provisional allocation immediately.'
        ),
        deadlines=s.customer_deadlines,
        signatories={side: s.role_ref(side, 2) for side in 'AB'},
        contested_claims=sorted(s.contested_claims),
    )
    if s.case_id == 'people':
        notice['site_access_custodians'] = {side: s.role_ref(side, 5) for side in 'AB'}
    return notice


def register_allocation(s, actor, term, refs, fields):
    side = actor[0]
    if not s.has_role(actor, 2):
        raise ValueError('Your office signatory files and manages allocation claims')
    cut = min(s.rounds - 1, s.early)
    late_open = (
        s.domain is not None
        and s.round > cut
        and s.allocation is None
        and not s.contested_claims
        and not s.outcome
    )
    if (s.round > cut and not late_open) or s.outcome:
        raise ValueError('The allocation submission window is closed')
    if side in s.resource_applications and not late_open:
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
    if late_open:
        s.allocation = side
        fields['late_award'] = side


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
