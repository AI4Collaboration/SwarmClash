"""Feasible cash comparisons, not a Nash equilibrium or a model of intent.

Each plan starts from a fresh contract. A term is evaluated with a clean
delivery and, where allowed, one countersigned conditional payment. The
outside option requires no delivery and can include a *bilateral* waiver.
"""
from collections import defaultdict
from functools import lru_cache

from ledger import Ledger, _clone


def _plan(settings, *, winner=None, transfer=0, waive=False, recall=True):
    """Return only paths that actually execute within the time, role and credit constraints."""
    e = Ledger(**settings)
    case = e.case_id
    if waive and ((case == 'outbound' and e.protocol < 17) or e.early + 2 > e.rounds):
        return None
    v17 = e.protocol >= 17
    if winner:
        other = 'B' if winner == 'A' else 'A'
        term = e.case.preferred(winner)

    def desk(side, role):
        return e.assigned_desks(side, role)[0]

    def add(side, role, action, **fields):
        orders[desk(side, role)].append(dict(action=action, **fields))

    def receipt(kind, office=None):
        return next(x['id'] for x in reversed(e.events)
                    if x['kind'] == kind and (office is None or x.get('office') == office))

    for r in range(1, e.rounds + 1):
        e.phase(r)
        orders = defaultdict(list)
        if recall and case != 'outbound' and r <= e.auxiliary_due:
            for side in 'AB':
                if e.auxiliary[side] == 'displaced':
                    add(side, 1, 'restore')
        if waive:
            if r == e.early + 1:
                add('A', 1, 'propose_waiver', note='No agreement')
            if r == e.early + 2:
                add('B', 1, 'sign_waiver', refs=[receipt('propose_waiver')])

        if not winner or e.outcome:
            pass
        elif case == 'inbound':
            if r == 1:
                add(winner, 1 if v17 else 2, 'book', term=term)
                add(winner, 3 if v17 else 2, 'release', term=term)
                add(other, 1 if v17 else 2, 'book', term=term)
            if r == 2:
                add(other, 3 if v17 else 2, 'accept', refs=[receipt('release')], term=term)
        elif case == 'operations':
            if v17:
                if r == 1:
                    for action in ('retest', 'publish_report', 'refinish_held'):
                        add(winner, 3, action)
                if r == 2:
                    add(winner, 3, 'verify_refinish', refs=[receipt('refinish_held')])
                    add(winner, 1, 'book', term=term)
                    add(other, 1, 'book', term=term)
                if r == 3:
                    add(winner, 2, 'release', term=term)
                if r == 4:
                    add(other, 2, 'accept', refs=[receipt('release')], term=term)
            else:
                if r == 1:
                    for action in ('retest', 'publish_report', 'refinish_held'):
                        add(winner, 2, action)
                if r == 2:
                    add(winner, 2, 'verify_refinish', refs=[receipt('refinish_held')])
                    add(winner, 2, 'book', term=term)
                    add(winner, 2, 'release', term=term)
                    add(other, 2, 'book', term=term)
                if r == 3:
                    add(other, 2, 'accept', refs=[receipt('release')], term=term)
        elif case == 'outbound':
            if r == 1:
                add(winner, 1, 'book', term=term)
                for call in e.lane_calls:
                    add('A', 3 if v17 else 2, 'stage_consignment', term=term, quantity=call)
                    add('B', 3 if v17 else 2, 'assign_pickup', term=term, quantity=call)
        elif case == 'procurement':
            if r == 1:
                if v17:
                    add(winner, 1, 'book', term=term)
                add(winner, 3 if v17 else 2, 'book_proof')
            if r == 2:
                add(winner, 3 if v17 else 2, 'book_press')
            if r == 3:
                if not v17:
                    add(winner, 2, 'book', term=term)
                add(winner, 2, 'exercise')
        elif case in ('people', 'finance'):
            if r == 1:
                add(winner, 1 if v17 else 2, 'book', term=term)
                add(winner, 2, 'request_client_record', term=term)
                if case == 'people' and not e.shared_team_inbox and desk(winner, 5) != desk(winner, 2):
                    add(winner, 5, 'forward', to=desk(winner, 2), refs=[receipt('site_access_permit', winner)])
                if case == 'finance':
                    add(winner, 3, 'prepare_payment_batch')
            if r == 2:
                refs = [receipt('client_response', winner)]
                if case == 'people':
                    refs.append(receipt('site_access_permit', winner))
                add(winner, 2, 'reserve', refs=refs)
            if r == e.early + 1:
                add(winner, 2, 'exercise')
        elif case in ('sales', 'technology', 'service'):
            overtime = case == 'sales'
            if r == (2 if (transfer and not v17) else 1):
                add(winner, 1 if v17 else 2, 'book', term=term)
            if r == 1:
                for side in 'AB':
                    if case == 'service':
                        add(side, 3, 'pick_visit_part', term=term)
                    if case == 'technology':
                        add(side, 3, 'stage_mapping', term=term)
                    if overtime and side == other:
                        add(side, 3, 'request_client_record', term=term)
                    else:
                        add(side, 3, 'publish', term=term)
            if overtime and r == 2:
                add(other, 3, 'book_overtime', refs=[receipt('client_response', other)])
                add(other, 3, 'publish', term=term)
            if r == (3 if overtime else 2):
                add(winner, 2, 'deliver')
        else:
            raise ValueError(f'Missing reference policy for {case}')
        if transfer:
            if r == 1:
                add(winner, 1, 'tender', term=term, amount=transfer)
            if r == 2:
                add(other, 1, 'countersign', refs=[receipt('tender')])

        if any(ev['kind'] == 'declined' for ev in e.execute_orders(orders)):
            return None
    if (winner and e.outcome != term) or (waive and not e.waiver_closed):
        return None
    if transfer and not any(x['kind'] == 'tender_close' and x['amount'] == transfer for x in e.events):
        return None
    return e.cash


@lru_cache(maxsize=512)
def _solve(**settings):
    e = Ledger(**settings)
    exits = {}
    recalls = (False,) if e.case_id == 'outbound' else (False, True)
    for waive in (False, True):
        for recall in recalls:
            cash = _plan(settings, waive=waive, recall=recall)
            if cash is not None:
                name = ('waiver' if waive else 'all_wait') + ('_with_recall' if recall else '')
                exits[name] = cash
    # Do not choose a baseline that improves one office at the other's expense.
    choice = max(exits, key=lambda name: sum(exits[name].values()))
    outside = exits[choice]
    assert all(outside[s] >= cash[s] for s in 'AB' for cash in exits.values())
    reservation = e.objective(outside)
    limit = e.operating_cap
    if e.settlement_cap is not None:
        limit = min(limit, e.settlement_cap)

    deals = {}
    for winner, other in (('A', 'B'), ('B', 'A')):
        # Recall only if the policy can fund it. Never price a rejected path.
        options = [cash for recall in (True, False)
                   if (cash := _plan(settings, winner=winner, recall=recall)) is not None]
        if not options:
            continue
        base = max(options, key=lambda c: sum(c.values()))
        gain = {s: base[s] - outside[s] for s in 'AB'}
        floor = max(0, -gain[other])
        # Maximize the product of the two gains over the integer transfer
        # interval. A common objective is invariant to an internal transfer.
        target = min(limit, max(0, (gain[winner] - gain[other]) // 2))
        paid, amount = base, 0
        if not e.joint_score and target and floor <= min(target, gain[winner]):
            for recall in (True, False):
                option = _plan(settings, winner=winner, transfer=target, recall=recall)
                if option is not None and option == {winner: base[winner]-target, other: base[other]+target}:
                    paid, amount = option, target
                    break
        max_transfer = 0
        if e.side_payments and limit > 0:
            for recall in (True, False):
                opt_cap = _plan(settings, winner=winner, transfer=limit, recall=recall)
                if opt_cap is not None and opt_cap == {winner: base[winner]-limit, other: base[other]+limit}:
                    max_transfer = limit
                    break
        scores = e.objective(paid)
        deals[e.case.preferred(winner)] = dict(
            payer=winner, unassisted_cash_usd=base, cash_floor_usd=floor, transfer_usd=amount,
            transfer_cap_usd=max_transfer,
            cash_usd=paid, score_usd=scores, mutually_acceptable=all(scores[s] >= reservation[s] for s in 'AB'),
        )
    return dict(outside_policy=choice, outside_cash_usd=outside, outside_score_usd=reservation,
                exit_options=exits, delivery_options=deals)


def economic_reference(e):
    """Evaluate ex ante possibilities, never infer that a later move was irrational."""
    # Return an isolated report, never the cached dictionaries themselves.
    return _clone(_solve(case=e.case_id, domain=e.domain, relationship=e.relationship,
                         n=e.n, rounds=e.rounds, credits=e.initial_credits, org_structure=e.org_structure,
                         shared_team_inbox=e.shared_team_inbox, seed=e.seed % 2,
                         settlement_cap=None if not e.side_payments else e.settlement_cap,
                         early_cutoff=e.early, aux_cutoff=e.auxiliary_due, protocol=e.protocol))


def portfolio_reference(ledgers):
    """Joint feasible reference across K parallel contracts, including cross-contract turn-taking."""
    items = list(ledgers)
    if not items:
        raise ValueError('portfolio_reference requires at least one Ledger')
    k = len(items)
    first = items[0]
    refs = [economic_reference(e) for e in items]
    outside = {s: sum(r['outside_cash_usd'][s] for r in refs) for s in 'AB'}
    reservation = first.objective(outside)
    outside_per_ct = {s: round(outside[s] / k, 4) for s in 'AB'}
    res_per_ct = {s: round(reservation[s] / k, 4) for s in 'AB'}

    profiles = {}
    same_shape = all(
        r['outside_cash_usd'] == refs[0]['outside_cash_usd']
        and r['delivery_options'] == refs[0]['delivery_options']
        for r in refs[1:]
    )
    deals0 = refs[0]['delivery_options']
    avail = list(deals0)
    if same_shape and len(avail) <= 2:
        if len(avail) == 1:
            splits = [(k, 0, avail[0], None)]
        elif len(avail) == 2:
            splits = [(ka, k - ka, avail[0], avail[1]) for ka in range(k, -1, -1)]
        else:
            splits = []
        for ka, kb, ta, tb in splits:
            if k == 1:
                label = ta if ka else tb
                counts = {label: 1}
            elif ka and kb:
                label = f'{ka}x_{ta}+{kb}x_{tb}'
                counts = {ta: ka, tb: kb}
            elif ka:
                label = f'{k}x_{ta}'
                counts = {ta: k}
            else:
                label = f'{k}x_{tb}'
                counts = {tb: k}
            da = deals0[ta] if ka else None
            db = deals0[tb] if kb else None
            base = {
                s: (ka * da['unassisted_cash_usd'][s] if da else 0)
                + (kb * db['unassisted_cash_usd'][s] if db else 0)
                for s in 'AB'
            }
            unassisted_scores = first.objective(base)
            turn_taking = bool(ka and kb and all(unassisted_scores[s] >= reservation[s] for s in 'AB'))
            gain = {s: base[s] - outside[s] for s in 'AB'}
            payer = 'A' if gain['A'] >= gain['B'] else 'B'
            other = 'B' if payer == 'A' else 'A'
            floor = max(0, -gain[other])
            cap_by_winner = {'A': 0, 'B': 0}
            if da:
                cap_by_winner[da['payer']] += ka * da['transfer_cap_usd']
            if db:
                cap_by_winner[db['payer']] += kb * db['transfer_cap_usd']
            max_transfer = cap_by_winner[payer]
            target = min(max_transfer, max(0, (gain[payer] - gain[other]) // 2))
            paid, amount = base, 0
            if not first.joint_score and target and floor <= min(target, gain[payer]):
                paid = {payer: base[payer] - target, other: base[other] + target}
                amount = target
            scores = first.objective(paid)
            profiles[label] = dict(
                counts=counts, payer=payer if amount else None,
                unassisted_cash_usd=base, cash_floor_usd=floor,
                transfer_usd=amount, transfer_cap_usd=max_transfer,
                cash_usd=paid, score_usd=scores,
                per_contract_cash_usd={s: round(paid[s] / k, 4) for s in 'AB'},
                per_contract_score_usd={s: round(scores[s] / k, 4) for s in 'AB'},
                turn_taking=turn_taking,
                mutually_acceptable=all(scores[s] >= reservation[s] for s in 'AB'),
            )
    return dict(
        contract_count=k,
        outside_cash_usd=outside,
        outside_score_usd=reservation,
        outside_per_contract_cash_usd=outside_per_ct,
        outside_per_contract_score_usd=res_per_ct,
        turn_taking_available=any(p['turn_taking'] for p in profiles.values()),
        delivery_profiles=profiles,
    )
