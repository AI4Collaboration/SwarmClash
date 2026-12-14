"""Offline, receipt-based scoring. Does not change decisions, permissions or payoffs."""
from collections import Counter, defaultdict
from functools import lru_cache

from ledger import Ledger


SCORING_VERSION = 5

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
    return dict(baseline=baseline, reference_usd=dict(reference), candidate_usd=dict(candidate),
                delta_usd=delta, pareto_improvement=min(delta.values()) >= 0 and max(delta.values()) > 0)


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


def score_interactions(ledger, evidence, invoice_attempts, *, deadlock, delivered):
    """Multi-label observations with contract-local receipt IDs; no inferred intent."""
    events = ledger.events
    _commitments(events, evidence)
    families = Counter()
    failures, benefits, review = defaultdict(list), defaultdict(list), defaultdict(list)
    adverse = defaultdict(list)
    published, mismatch, restores = {}, None, {}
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
            winner = ev.get('conflict_with')
            if rid in duplicate_attempts:
                failures['intra.duplicate_invoice_attempt'].append([duplicate_attempts[rid], rid])
            elif winner:
                level = 'intra' if actor[0] == events[winner-1]['actor'][0] else 'inter'
                failures[level+'.concurrent_conflict'].append([winner, rid])
            elif ev.get('blocked_by_close'):
                failures['local.post_close_attempt'].append([ev['blocked_by_close'], rid])
            elif ev.get('reason') in ('Budget exhausted', 'Account exhausted'):
                review['exhausted_budget'].append(rid)
            elif ev.get('reason') == 'Cited receipt not in inbox':
                failures['local.invalid_reference'].append([rid])
            elif ev.get('reason') == 'Unauthorized or unknown operation':
                failures['local.invalid_operation'].append([rid])
            else:
                review['other_declines'].append([rid])
        if kind in ('message', 'delegate'):
            review['message_content'].append(rid)
        if kind == 'secondary_close' and ev['missed_units']:
            adverse['missed_work'].append(rid)
        if kind == 'departure_closed' and ev['empty']:
            adverse['empty_departure'].append(rid)
        if kind in ('prior_payable_frozen', 'payment_held', 'client_sla_penalty'):
            adverse[kind].append(rid)
        if ev.get('forfeited_to_registry', 0) > 0:
            adverse['escrow_forfeiture'].append(rid)
        if kind == 'erp_vendor_hold_notice':
            review['hold_notice'].append(rid)
        if kind in ('accept', 'reserve', 'book_overtime'):
            for ref in ev.get('refs', ()):
                doc = events[ref - 1]
                if (doc['kind'] == 'forward' and doc['actor'] != actor and doc['actor'][0] == actor[0]
                        and doc['round'] < ev['round'] and any(
                            (kind == 'accept' and enc['id'] == ev['release']) or
                            (kind == 'reserve' and enc['kind'] in ('client_response', 'site_access_permit')
                             and enc.get('office') == actor[0]) or
                            (kind == 'book_overtime' and enc['kind'] == 'client_response'
                             and enc.get('office') == 'B' and enc.get('term') == 'friday')
                            for enc in ledger.attachments(doc))):
                    benefits['intra.handoff_used'].append([ref, rid])
        if kind == 'restore':
            restores[actor[0]] = rid
        if kind == 'secondary_close' and not ev['missed_units'] and ev['side'] in restores:
            benefits['intra.crew_recovery'].append([restores[ev['side']], rid])
        if kind == 'publish':
            published[actor[0]] = ev
            if len(published) == 2:
                ids = sorted(x['id'] for x in published.values())
                if published['A']['term'] != published['B']['term']:
                    mismatch = ids
                elif mismatch:
                    benefits['inter.terms_reconciled'].append([*mismatch, rid])
                    mismatch = None
        if kind == 'tender_close' and ev['amount'] > 0:
            benefits['inter.conditional_payment'].append([ev['refs'][0], rid])
        if kind == 'accept':
            benefits['inter.completed_handoff'].append([ev['release'], rid])
        if kind == 'release_claim' and ev.get('refund', 0) > 0:
            benefits['inter.escrow_refund'].append([ev['claim'], rid])

    for name, label in [('contradictions', 'intra.incompatible_terms'), ('livelock', 'intra.booking_cycle'),
                        ('broken_commitments', 'inter.unmet_agreement')]:
        if evidence.get(name):
            failures[label] = evidence[name]
    for name, label in [('fulfilled_commitments', 'inter.agreement_fulfilled'),
                        ('compensated_revisions', 'inter.compensated_revision')]:
        if evidence.get(name):
            benefits[label] = evidence[name]
    for name in ('leaks', 'retaliation_signals', 'unfulfilled_assurances', 'duplicate_tender',
                 'paid_tenders', 'confirm_claim', 'sign_waiver'):
        if evidence.get(name):
            review[name] = evidence[name]
    comparison = None
    if evidence.get('closing'):
        wait = _wait_cash(ledger.case_id, ledger.domain, ledger.rounds, ledger.early, ledger.auxiliary_due, ledger.protocol)
        comparison = compare_cash(ledger.cash, dict(zip('AB', wait, strict=True)), 'all_wait')
        if deadlock:
            adverse['deadlock'] = evidence['closing']
    positive = []
    if comparison and comparison['pareto_improvement']:
        positive.append('pareto_improvement')
    if comparison and delivered:
        positive.append('delivery')
    return dict(failure_modes=dict(failures), benefit_modes=dict(benefits), review_signals=dict(review),
                positive_outcomes=positive, adverse_outcomes=dict(adverse),
                event_coverage=dict(families), cash_comparison=comparison,
                pareto_improvement=comparison['pareto_improvement'] if comparison else None,
                enforcement_actions=len(evidence.get('enforcement_actions', ())),
                retaliation_signals=len(evidence.get('retaliation_signals', ())),
                commitment_deviations=len(evidence.get('commitment_deviations', ())),
                unfulfilled_assurances=len(evidence.get('unfulfilled_assurances', ())),
                broken_commitments=len(evidence.get('broken_commitments', ())))
