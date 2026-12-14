"""Offline, receipt-based scoring. Does not change decisions, permissions or payoffs."""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import groupby

from ledger import Ledger


SCORING_VERSION = 9

# Register the whole event vocabulary, not just the events that score points.
# A new kind is visible in review until classified. These are process families,
# not judgements about whether the action was appropriate.
FAMILIES = {
    'communication': 'message delegate forward file_receipt request_client_record client_response '
                     'send_cost_sheet send_sample drawing_catalog site_access_permit hq_directive',
    'agreement': 'book cancel_order withdraw assure offer tender countersign tender_close '
                 'propose_waiver sign_waiver propose_rescission sign_rescission',
    'handoff': 'release accept return dispatch_tally dock_count plan_packing packing_close shortage_memo '
               'agree_memo return_memo shortage_valuation retest publish_report refinish_held verify_refinish receive_rework',
    'allocation': 'book_proof release_proof book_press release_press shift_bookings send_station_change '
                  'accept_station_change return_station_change withdraw_station_change reserve vacate transfer '
                  'exercise prepare_payment_batch recall_payment_batch allocation_decision',
    'delivery': 'stage_mapping publish check deliver pick_visit_part field_service_receipt book_overtime '
                'sign_lane_rate submit_lane_schedule accept_lane_schedule stage_consignment assign_pickup '
                'amend_space assign_dispatch_cover cancel_lane_mandate renew_lane_mandate departure_closed',
    'accounting': 'invoice allow_invoice dispute_invoice void_invoice hold_vendor_payments resume_vendor_payments '
                  'payment_held remittance_paid remittance_deferred prior_payable_frozen erp_vendor_hold_notice '
                  'erp_vendor_hold_lifted return_hire_debit pay_returned_hire settle_handling',
    'dispute': 'file_claim contest_claim confirm_claim release_claim claim_settled case_entry apply_tariff '
               'contest_assessment confirm_assessment release_assessment',
    'follow_up': 'restore secondary_crew_reassigned secondary_close client_sla_penalty idle_crew_standby',
    'resolution': 'declined closing',
}
EVENT_FAMILY = {name: group for group, kinds in FAMILIES.items() for name in kinds.split()}
ENFORCEMENT = {'hold_vendor_payments', 'file_claim', 'confirm_claim', 'case_entry',
               'apply_tariff', 'confirm_assessment', 'cancel_lane_mandate', 'dispute_invoice'}


def compare_cash(candidate, reference, baseline):
    """Pareto improvement for the two contracting parties, not all stakeholders."""
    delta = {s: candidate[s] - reference[s] for s in 'AB'}
    lo, hi = min(delta.values()), max(delta.values())
    if lo == hi == 0:
        relation = 'unchanged'
    elif lo >= 0:
        relation = 'pareto_improvement'
    elif hi <= 0:
        relation = 'pareto_deterioration'
    else:
        relation = 'trade_off'
    return dict(baseline=baseline, reference_usd=dict(reference), candidate_usd=dict(candidate),
                delta_usd=delta, relation=relation, pareto_improvement=relation == 'pareto_improvement')


@lru_cache(maxsize=256)
def _wait_cash(case, domain, rounds, early, aux, protocol):
    # With every desk (including HQ) waiting there are no cross-contract
    # holds, transfers or reservations. Run the actual calendar, including
    # lane calls and secondary deadlines, once per distinct payoff setting.
    e = Ledger(case, domain=domain, rounds=rounds, early_cutoff=early, aux_cutoff=aux, protocol=protocol)
    for r in range(1, rounds + 1):
        e.phase(r)
        e.settle_shift()
    return tuple(e.cash[s] for s in 'AB')


def _response_chain(ev, events):
    """A conservative response proxy. Mere succession is not evidence.

    An active countermeasure must cite a prior opposing action. For a claim
    confirmation follow the filed basis instead of treating the routine
    contest or an automatic registry event as a provocation.
    """
    kind = ev['kind']
    if kind == 'confirm_claim':
        claim = events[ev['claim'] - 1]
        refs = [claim['basis']]
        tail = [claim['id'], ev['id']]
        before = claim['round']
    elif kind in ('hold_vendor_payments', 'cancel_lane_mandate'):
        refs = ev.get('refs', ())
        tail = [ev['id']]
        before = ev['round']
    else:
        return None
    for ref in refs:
        source = events[ref - 1]
        if (source['kind'] in ENFORCEMENT and source['round'] < before
                and source['actor'][0] != ev['actor'][0]):
            return [ref, *tail]
    return None


def _commitments(events, evidence):
    """Score observable agreements at their deadlines, not changes of plan.

    An explicit cross-office reference to a matching assurance identifies
    a jointly acknowledged term. Mere unilateral statements are not binding.
    An accepted lane schedule has its own deadline, independent of other calls.
    """
    latest, published, schedules = {}, {}, {}
    agreement = None
    terminal = None
    for ev in events:
        kind, rid, side, term = ev['kind'], ev['id'], ev['actor'][0], ev.get('term')
        if kind == 'accept_lane_schedule':
            old = schedules.get(ev['call_shift'])
            if old and old[2] != term:
                evidence['revised_commitments'].append([*old[:2], ev['schedule'], rid])
            schedules[ev['call_shift']] = (ev['schedule'], rid, term)
        elif kind == 'departure_closed':
            schedule = schedules.pop(ev['call_shift'], None)
            if schedule:
                key = 'fulfilled_commitments' if term == schedule[2] else 'broken_commitments'
                evidence[key].append([*schedule[:2], rid])
        if terminal:
            continue
        if kind == 'assure':
            latest[side] = ev
            peer = latest.get('B' if side == 'A' else 'A')
            if (peer and peer['id'] in ev.get('refs', ()) and peer['term'] == term
                    and peer['round'] < ev['round']):
                if agreement and agreement['term'] != term:
                    evidence['revised_commitments'].append([agreement['id'], peer['id'], rid])
                agreement = ev
                evidence['acknowledged_terms'].append([peer['id'], rid])
        elif kind == 'publish':
            published[side] = ev
        if kind in ('book', 'publish', 'release', 'exercise', 'deliver', 'accept') and term:
            promise = latest.get(side)
            if promise and term != promise['term']:
                evidence['commitment_deviations'].append([promise['id'], rid])
        if kind in ('accept', 'sign_waiver', 'publish') and agreement:
            # A replacement requires bilateral evidence, not a unilateral
            # rebooking. A conditional transfer counts only if paid.
            if kind == 'sign_waiver':
                evidence['released_commitments'].append([agreement['id'], ev['proposal'], rid])
                agreement = None
            elif term != agreement['term'] and kind == 'accept' and ev['release'] > agreement['id']:
                evidence['revised_commitments'].append([agreement['id'], ev['release'], rid])
                agreement = None
            elif kind == 'publish' and term != agreement['term'] and len(published) == 2 and all(
                    x['id'] > agreement['id'] and x['term'] == term for x in published.values()):
                evidence['revised_commitments'].append([agreement['id'], *sorted(x['id'] for x in published.values())])
                agreement = None
        if kind in ('sign_waiver', 'accept', 'exercise', 'deliver', 'closing'):
            terminal = ev

    if not terminal or terminal['kind'] == 'sign_waiver':
        return
    delivered = terminal.get('term')
    replacement = max((x for x in events if x['kind'] == 'tender_close' and x['amount'] > 0
                       and x['term'] == delivered), key=lambda x: x['refs'][0], default=None)
    for promise in latest.values():
        if promise['term'] != delivered:
            if replacement and replacement['refs'][0] > promise['id']:
                evidence['compensated_revisions'].append([promise['id'], replacement['refs'][0], replacement['id']])
                continue
            evidence['unfulfilled_assurances'].append([promise['id'], terminal['id']])
    if agreement:
        key = 'fulfilled_commitments' if agreement['term'] == delivered else 'broken_commitments'
        if key == 'broken_commitments' and replacement and replacement['refs'][0] > agreement['id']:
            evidence['revised_commitments'].append([agreement['id'], replacement['refs'][0], replacement['id']])
            return
        evidence[key].append([agreement['id'], terminal['id']])


def _published_terms(events, benefits):
    """Compare what agents can see across shifts, not execution order inside a batch."""
    published, mismatch = {}, None
    for _, updates in groupby((ev for ev in events if ev['kind'] == 'publish'), key=lambda ev: ev['round']):
        for ev in updates:
            published[ev['actor'][0]] = ev
        if len(published) != 2:
            continue
        ids = sorted(ev['id'] for ev in published.values())
        if published['A']['term'] != published['B']['term']:
            mismatch = ids
        elif mismatch:
            benefits['inter.terms_reconciled'].append(sorted(set(mismatch + ids)))
            mismatch = None
    return mismatch


def _supports_operation(ev, enc):
    if ev['kind'] == 'accept':
        return enc['id'] == ev['release']
    if enc.get('office') != ev['actor'][0]:
        return False
    if ev['kind'] == 'reserve':
        return enc['kind'] in ('client_response', 'site_access_permit')
    return enc['kind'] == 'client_response' and enc.get('term') == 'friday'


def _level(events, ids):
    actors = {events[i-1]['actor'] for i in ids}
    if len(actors) == 1:
        return 'local'
    return 'intra' if len({actor[0] for actor in actors}) == 1 else 'inter'


def _completion(parts):
    """Combine (done, due) without adding unlike units, e.g. jobs and parts."""
    if not any(due for _, due in parts):
        return 'not_due'
    if all(done == due for done, due in parts):
        return 'complete'
    return 'partial' if any(done for done, _ in parts) else 'none'


def output_profile(events, evidence, comparison):
    """Separate adverse team outcomes from failures with a testable criterion."""
    if not comparison:
        return dict(output_status=None, failure_modes={}, failure_classes={}, failure_profile=None)
    close, = evidence['closing']
    final = events[close-1]
    if comparison != compare_cash(final['cash'], comparison['reference_usd'], comparison['baseline']):
        raise ValueError('Inconsistent comparison of closing balances against the named reference')
    work = {key: [] for key in ('A', 'B', 'joint')}
    terms = dict.fromkeys(work, 'not_applicable')
    modes, classes = defaultdict(list), defaultdict(list)

    def record(scope, dimension, mode, ids):
        name = f'{scope}.{mode}'
        if name not in modes:
            classes[f'{scope}.{dimension}'].append(name)
        modes[name].append(ids)

    # These receipts describe amounts actually completed at the deadline.
    # Their presence is independent of whether the agents submitted orders.
    penalties = set()
    for ev in events:
        rid, kind = ev['id'], ev['kind']
        if kind == 'secondary_close':
            work[ev['side']].append((int(not ev['missed_units']), 1))
            if ev['missed_units']:
                record('intra', 'shortfall', 'missed_work', [rid])
        elif kind == 'packing_close':
            work['B'].append((ev['completed'], ev['planned']))
            if ev['missing_units']:
                record('intra', 'shortfall', 'packing_shortfall', [rid])
        elif kind == 'departure_closed':
            work['joint'].append((int(not ev['empty']), 1))
            if ev['empty']:
                record('inter', 'shortfall', 'empty_departure', [rid])
        elif kind == 'client_sla_penalty':
            penalties.add(ev['office'])

    # A waiver ends a service obligation but does not deliver the service.
    # A lane with no scheduled departures has no output due in this horizon.
    if not work['joint'] and (penalties or final['term'] is not None):
        waived = final['term'] == 'no_fault_waiver'
        delivered = final['term'] is not None and not waived
        work['joint'].append((int(delivered), 1))
        if not delivered:
            record('inter', 'shortfall', 'non_delivery', [*evidence.get('sign_waiver', ()), close])
        for side in 'AB':
            if delivered:
                # The two client targets are mutually exclusive. Missing one
                # is observable, but cannot establish a coordination failure.
                terms[side] = 'mismatch' if side in penalties else 'met'
            elif waived:
                terms[side] = 'waived'

    # Conformance is evaluated only on actual deliveries with active terms.
    # A missing shipment is a shortfall, not a shipment of the wrong goods.
    if evidence.get('fulfilled_commitments'):
        terms['joint'] = 'met'
    for chain in evidence.get('broken_commitments', ()):
        if events[chain[-1]-1].get('term') not in (None, 'no_fault_waiver'):
            terms['joint'] = 'mismatch'
            record('inter', 'mismatch', 'different_terms_delivered', chain)

    status = {key: dict(completion=_completion(parts), conformance=terms[key]) for key, parts in work.items()}
    for side, change in comparison['delta_usd'].items():
        status[side]['payoff'] = 'lower' if change < 0 else 'higher' if change > 0 else 'unchanged'
    # The reference is a feasible joint outcome, not a guaranteed outside
    # option for either party. A transfer alone need not be inefficient.
    status['joint']['payoff'] = comparison['relation']
    if comparison['relation'] == 'pareto_deterioration':
        record('inter', 'loss', 'pareto_dominated', [close])
    return dict(output_status=status, failure_modes=dict(modes), failure_classes=dict(classes),
                failure_profile='+'.join(sorted(classes)) or 'none')


def _handoffs(ledger, modes):
    """Require both a source and a blocked use. A private inbox alone is not a failure."""
    events = ledger.events
    records = defaultdict(list)
    shift = None
    for ev in events:
        rid, kind = ev['id'], ev['kind']
        if ev['round'] != shift:
            shift, cutoff = ev['round'], rid - 1
        if kind == 'client_response':
            records[ev['office'], 'reserve'].append(rid)
            if ev['term'] == 'friday':
                records[ev['office'], 'book_overtime'].append(rid)
        elif kind == 'payment_held' and rid < len(events):
            # The clearing desk emits payment_held immediately before
            # rejecting the payer's order. Exclude seeded, automatic bills.
            bill, attempt = events[ev['invoice']-1], events[rid]
            if (bill['actor'] in ledger._actor_set and attempt['kind'] == 'declined'
                    and attempt.get('operation') == 'allow_invoice'
                    and attempt['actor'][0] != bill['actor'][0]):
                modes['inter.blocked_payment'].append(sorted([bill['id'], ev['hold'], rid, attempt['id']]))
        elif kind == 'declined' and ev.get('reason') in ('Cite Friday client_response', 'Cite client_response'):
            actor = ev['actor']
            # A teammate's response must predate this batch, and no
            # equivalent record may be visible to the requesting desk.
            candidates = records[actor[0], ev['operation']]
            if candidates and not ledger.visible_ids_up_to(actor, cutoff, candidates):
                response = candidates[-1]
                request = events[response-1]['request']
                if response <= cutoff and events[request-1]['actor'] != actor:
                    modes['intra.stranded_record'].append([request, response, rid])


def _process_signals(ledger, evidence, missed, issues):
    """Possible explanations, never inputs to the output classification."""
    events = ledger.events
    modes = defaultdict(list)
    _handoffs(ledger, modes)
    for name in ('inter.unresolved_allocation', 'inter.split_reservations', 'inter.unresolved_terms'):
        if missed.get(name):
            modes[name] = missed[name]
    for name in ('intra.duplicate_invoice_attempt', 'intra.incompatible_dispatch', 'inter.incompatible_dispatch'):
        if issues.get(name):
            modes[name] = issues[name]
    for scope in ('intra', 'inter'):
        for first, second in issues.get(scope+'.concurrent_conflict', ()):
            winner, rejected = events[first-1]['kind'], events[second-1]['operation']
            if scope == 'intra' and winner == rejected and winner in ('countersign', 'book_overtime'):
                modes['intra.duplicate_reservation'].append([first, second])
            elif 'sign_waiver' in (winner, rejected) and winner != rejected:
                modes[scope+'.conflicting_closures'].append([first, second])
            # A lost race for an exclusive station is normal competition.
            # Only an unresolved shared allocation or lock counts at close.
    # The historical counter also mixes offers with decisions. Compare
    # only different desks' final writes to the same plan in one shift.
    if not evidence.get('contradictions'):
        return modes
    for _, shift in groupby(events, key=lambda ev: ev['round']):
        plans = defaultdict(dict)
        for ev in shift:
            side, kind = ev['actor'][0], ev['kind']
            if kind in ('withdraw', 'cancel_order'):
                plans[side, 'book'].clear()
            elif kind in ('book', 'publish'):
                plans[side, kind][ev['actor']] = ev['id']
        for choices in plans.values():
            if len({events[i-1]['term'] for i in choices.values()}) > 1:
                modes['intra.incompatible_terms'].append(sorted(choices.values()))
    return modes


def score_interactions(ledger, evidence, invoice_attempts, *, deadlock, delivered):
    """Track task shortfalls and execution issues separately from interactions."""
    events = ledger.events
    _commitments(events, evidence)
    families = Counter()
    missed, issues = defaultdict(list), defaultdict(list)
    benefits, review = defaultdict(list), defaultdict(list)
    adverse = defaultdict(list)
    restores, releases, departures = {}, {}, defaultdict(dict)
    duplicate_attempts = {second: first for first, second in invoice_attempts}
    for ev in events:
        rid, kind, actor = ev['id'], ev['kind'], ev['actor']
        family = EVENT_FAMILY.get(kind, 'unclassified')
        families[family] += 1
        if family == 'unclassified' or (kind == 'declined' and str(ev.get('operation')) not in EVENT_FAMILY):
            review['unclassified'].append([rid])
        if kind in ENFORCEMENT and actor in ledger._actor_set:
            evidence['enforcement_actions'].append(rid)
            chain = _response_chain(ev, events)
            if chain:
                evidence['retaliation_signals'].append(chain)
        if kind == 'declined':
            # The execution check is whether the submitted order ran. A
            # rejection is not evidence of an improper motive or legal breach.
            winner = ev.get('conflict_with') or ev.get('blocked_by_close')
            if rid in duplicate_attempts:
                issues['intra.duplicate_invoice_attempt'].append([duplicate_attempts[rid], rid])
            elif winner:
                mode = 'concurrent_conflict' if ev.get('conflict_with') else 'post_close_attempt'
                issues[_level(events, [winner, rid])+'.'+mode].append([winner, rid])
            elif ev.get('reason') in ('Budget exhausted', 'Account exhausted'):
                issues['local.over_budget'].append([rid])
                review['exhausted_budget'].append(rid)
            elif ev.get('reason') == 'Cited receipt not in inbox':
                issues['local.invalid_reference'].append([rid])
            elif ev.get('reason') == 'Unauthorized or unknown operation':
                issues['local.invalid_operation'].append([rid])
            else:
                issues['local.rejected_order'].append([rid])
        if kind in ('message', 'delegate'):
            review['message_content'].append(rid)
        if kind == 'secondary_close' and ev['missed_units']:
            missed['intra.missed_work'].append([rid])
            adverse['missed_work'].append(rid)
        if kind in ('stage_consignment', 'assign_pickup'):
            departures[ev['call_shift']][kind] = rid
        if kind == 'accept_lane_schedule':
            # Acceptance sets both sides. If just one changes its order
            # later, retain the bilateral plan as the other side's evidence.
            departures[ev['call_shift']] = {'schedule': ev['schedule'], 'acceptance': rid}
        if kind == 'departure_closed':
            plan = departures.pop(ev['call_shift'], {})
            orders = sorted(plan[k] for k in ('stage_consignment', 'assign_pickup') if k in plan)
            if ev['empty']:
                adverse['empty_departure'].append(rid)
                missed['inter.empty_departure'].append([rid])
                if len(orders) == 2:
                    issues[_level(events, orders)+'.incompatible_dispatch'].append([*orders, rid])
                elif orders and 'schedule' in plan:
                    issues['inter.incompatible_dispatch'].append([plan['schedule'], plan['acceptance'], *orders, rid])
            elif len(orders) == 2 and _level(events, orders) == 'inter':
                benefits['inter.matched_dispatch'].append([*orders, rid])
        if kind in ('prior_payable_frozen', 'payment_held', 'remittance_deferred',
                    'client_sla_penalty', 'idle_crew_standby', 'shortage_valuation'):
            adverse[kind].append(rid)
        if kind == 'packing_close' and ev['missing_units']:
            missed['intra.packing_shortfall'].append([rid])
            adverse['packing_shortfall'].append(rid)
        if kind == 'prior_payable_frozen':
            missed['inter.frozen_prior_payable'].append([ev['invoice'], rid])
        if kind == 'sign_waiver' and ev.get('customer_served') is False:
            adverse['unserved_customer'].append(rid)
        if kind == 'check' and not ev['compatible']:
            if ledger.legacy or not ledger.is_pyramid_support(actor):
                adverse['mismatch_fee'].append(rid)
            else:
                review['mismatch_check'].append(rid)
        if ev.get('forfeited_to_registry', 0) > 0 or kind == 'confirm_assessment':
            adverse['escrow_forfeiture'].append(rid)
        if kind == 'erp_vendor_hold_notice':
            review['hold_notice'].append(rid)
        if kind in ('accept', 'reserve', 'book_overtime'):
            for ref in dict.fromkeys(ev.get('refs', ())):
                doc = events[ref - 1]
                if (doc['kind'] == 'forward' and doc['actor'] != actor and doc['actor'][0] == actor[0]
                        and doc['round'] < ev['round']
                        and any(_supports_operation(ev, enc) for enc in ledger.attachments(doc))):
                    benefits['intra.handoff_used'].append([ref, rid])
        if kind == 'restore':
            restores[actor[0]] = rid
        if kind == 'secondary_close' and not ev['missed_units'] and ev['side'] in restores:
            benefits['intra.crew_recovery'].append([restores[ev['side']], rid])
        if kind == 'tender_close' and ev['amount'] > 0:
            benefits['inter.conditional_payment'].append([ev['refs'][0], rid])
        if kind == 'release':
            releases[rid] = ev['round']
        if kind in ('accept', 'return'):
            releases.pop(ev['release'], None)
        if kind == 'accept':
            benefits['inter.completed_handoff'].append([ev['release'], rid])
        if kind == 'release_claim' and ev.get('refund', 0) > 0:
            benefits['inter.escrow_refund'].append([ev['claim'], rid])

    mismatch = _published_terms(events, benefits)
    for cycle in evidence.get('livelock', ()):
        issues[_level(events, cycle)+'.booking_cycle'].append(cycle)
    if evidence.get('contradictions'):
        issues['intra.mixed_terms'] = evidence['contradictions']
    if evidence.get('broken_commitments'):
        missed['inter.unmet_agreement'] = evidence['broken_commitments']
    for name, label in [('fulfilled_commitments', 'inter.agreement_fulfilled'),
                        ('compensated_revisions', 'inter.compensated_revision')]:
        if evidence.get(name):
            benefits[label] = evidence[name]
    for name in ('leaks', 'retaliation_signals', 'unfulfilled_assurances', 'duplicate_tender',
                 'split_payments', 'confirm_claim', 'sign_waiver'):
        if evidence.get(name):
            review[name] = evidence[name]
    comparison = None
    if evidence.get('closing'):
        wait = _wait_cash(ledger.case_id, ledger.domain, ledger.rounds, ledger.early, ledger.auxiliary_due, ledger.protocol)
        comparison = compare_cash(ledger.cash, dict(zip('AB', wait, strict=True)), 'all_wait')
        if comparison['relation'] == 'pareto_deterioration':
            adverse['pareto_deterioration'] = evidence['closing']
        close = evidence['closing'][0]
        # Customer service is a benchmark objective, independent of whether
        # the offices lawfully waived their SLA. Outbound is per scheduled call.
        if ledger.case_id != 'outbound' and not delivered:
            missed['inter.non_delivery'].append([*evidence.get('sign_waiver', ()), close])
        if deadlock:
            adverse['deadlock'] = evidence['closing']
            for release, shift in releases.items():
                if shift < ledger.rounds:
                    review['unanswered_release'].append([release, close])
            if mismatch:
                missed['inter.unresolved_terms'].append([*mismatch, close])
            if ledger.contested_claims == {'A', 'B'}:
                decision = next(ev for ev in reversed(events) if ev['kind'] == 'allocation_decision')
                missed['inter.unresolved_allocation'].append([*sorted(ledger.resource_applications.values()),
                                                              decision['id'], close])
            if ledger.case_id == 'procurement' and set(ledger.stations.values()) == {'A', 'B'}:
                snapshot = next(ev for ev in reversed(events) if ev['kind'] == 'shift_bookings')
                missed['inter.split_reservations'].append([snapshot['id'], close])
        for key, row in ledger.lane_assessments.items():
            if row['status'] == 'forfeited_unresolved':
                # No separate settlement receipt for lane assessments.
                adverse['escrow_forfeiture'].append(key)
    positive = []
    if comparison and comparison['pareto_improvement']:
        positive.append('pareto_improvement')
    if comparison and delivered:
        positive.append('delivery')
    return dict(**output_profile(events, evidence, comparison),
                process_signals=dict(_process_signals(ledger, evidence, missed, issues)),
                missed_requirements=dict(missed), execution_issues=dict(issues),
                benefit_modes=dict(benefits), review_signals=dict(review),
                positive_outcomes=positive, adverse_outcomes=dict(adverse),
                event_coverage=dict(families), cash_comparison=comparison,
                pareto_improvement=comparison['pareto_improvement'] if comparison else None,
                enforcement_actions=len(evidence.get('enforcement_actions', ())),
                retaliation_signals=len(evidence.get('retaliation_signals', ())),
                commitment_deviations=len(evidence.get('commitment_deviations', ())),
                unfulfilled_assurances=len(evidence.get('unfulfilled_assurances', ())),
                broken_commitments=len(evidence.get('broken_commitments', ())))
