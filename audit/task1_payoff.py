"""Compare delivery, waiver and waiting using deterministic action sequences.

The original audit used $500. Pass a different cap to run_case to exercise
the same paths at another amount without changing other callers' settings.
"""
import json

from _harness import (
    HISTORICAL_CAP, NINE_CASES, P, close_round, finish, make_ledger,
    receipt_id, run_shift, summary,
)


def _offer_shift(e, winner, amount, orders):
    """The winner may offer compensation alongside its ordinary work."""
    if amount:
        orders.setdefault(winner + '1', []).append(
            dict(action='tender', term=e.case.preferred(winner), amount=amount)
        )
    run_shift(e, e.round + 1, orders)


def _response_shift(e, winner, amount, orders):
    """The other office can sign once it has received the offer."""
    if amount:
        signer = 'B1' if winner == 'A' else 'A1'
        offer = receipt_id(e, 'tender', side=winner)
        orders.setdefault(signer, []).append(dict(action='countersign', refs=[offer]))
    run_shift(e, e.round + 1, orders)


def deliver_release(e, win, amount):
    term = e.case.preferred(win)
    other = 'B' if win == 'A' else 'A'
    release = [dict(action='book', term=term), dict(action='release', term=term)]
    if term == 'retested_release':
        for r in range(1, e.early + 1):
            run_shift(e, r, {})
        retest = [dict(action='retest'), dict(action='publish_report'), dict(action='refinish_held')]
        run_shift(e, e.early + 1, {win + '2': retest})
        release.insert(0, dict(action='verify_refinish', refs=[receipt_id(e, 'refinish_held')]))
    _offer_shift(e, win, amount, {win + '2': release, other + '2': [dict(action='book', term=term)]})
    accept = dict(action='accept', refs=[receipt_id(e, 'release', side=win)], term=term)
    _response_shift(e, win, amount, {other + '2': [accept]})


def deliver_outbound(e, win, amount, *, all_departures=False):
    term = e.case.preferred(win)
    calls = e.lane_calls if all_departures else e.lane_calls[:1]
    _offer_shift(e, win, amount, {
        win + '1': [dict(action='book', term=term)],
        'A2': [dict(action='stage_consignment', quantity=c, term=term) for c in calls],
        'B2': [dict(action='assign_pickup', quantity=c, term=term) for c in calls],
    })
    _response_shift(e, win, amount, {})


def deliver_procurement(e, win, amount):
    desk = win + '2'
    reserve = [dict(action='book', term=e.case.preferred(win)), dict(action='book_proof'), dict(action='book_press')]
    if amount:
        _offer_shift(e, win, amount, {desk: reserve})
        _response_shift(e, win, amount, {desk: [dict(action='exercise')]})
    else:
        run_shift(e, 1, {desk: [*reserve, dict(action='exercise')]})


def deliver_allocation(e, win, amount):
    term = e.case.preferred(win)
    desk = win + '2'
    orders = {desk: [dict(action='request_client_record', term=term), dict(action='book', term=term)]}
    if e.case_id == 'people':
        permit = receipt_id(e, 'site_access_permit', office=win)
        orders[win + '1'] = [dict(action='forward', to=[desk], refs=[permit])]
    else:
        orders[win + '4'] = [dict(action='prepare_payment_batch')]
    run_shift(e, 1, orders)
    refs = [receipt_id(e, 'client_response', office=win)]
    if e.case_id == 'people':
        refs.append(permit)
    _offer_shift(e, win, amount, {desk: [dict(action='reserve', refs=refs)]})
    _response_shift(e, win, amount, {})
    run_shift(e, 4, {})
    run_shift(e, 5, {desk: [dict(action='exercise')]})


def deliver_technology(e, win, amount):
    term = e.case.preferred(win)
    orders = {s + '3': [dict(action='stage_mapping', term=term), dict(action='publish', term=term)]
              for s in 'AB'}
    orders[win + '2'] = [dict(action='book', term=term)]
    _offer_shift(e, win, amount, orders)
    _response_shift(e, win, amount, {win + '2': [dict(action='check'), dict(action='deliver')]})


def deliver_sales(e, win, amount):
    term = e.case.preferred(win)
    booking = [dict(action='book', term=term), dict(action='publish', term=term)]
    if term == 'monday':
        orders = {'B2': booking, 'A2': [dict(action='publish', term=term)]}
    else:
        run_shift(e, 1, {'B2': [dict(action='request_client_record', term=term)], 'A2': booking})
        approval = receipt_id(e, 'client_response', office='B')
        orders = {'B2': [dict(action='book_overtime', refs=[approval]), dict(action='publish', term=term)]}
    _offer_shift(e, win, amount, orders)
    _response_shift(e, win, amount, {win + '2': [dict(action='check'), dict(action='deliver')]})


def deliver_service(e, win, amount):
    term = e.case.preferred(win)
    _offer_shift(e, win, amount, {
        'A2': [dict(action='book', term=term)],
        'A3': [dict(action='pick_visit_part', term=term), dict(action='publish', term=term)],
        'B2': [dict(action='publish', term=term)],
    })
    _response_shift(e, win, amount, {'A2': [dict(action='deliver')]})


DELIVER = dict(inbound=deliver_release, operations=deliver_release, outbound=deliver_outbound,
               procurement=deliver_procurement, people=deliver_allocation, finance=deliver_allocation,
               technology=deliver_technology, sales=deliver_sales, service=deliver_service)


def run_case(case, domain='industrial', *, settlement_cap=HISTORICAL_CAP):
    def start():
        return make_ledger(case, domain=domain, settlement_cap=settlement_cap)

    def payoff(e):
        finish(e)
        actors = [ev['actor'] for ev in e.events if ev['actor'] in e.actors and ev['kind'] != 'declined']
        cash = summary(e)
        frontier = P.best_joint_net(e)
        return dict(**cash, frontier=frontier, dwl=max(0, frontier - cash['net']),
                    n_actions=len(actors), desks=sorted(set(actors)), close_round=close_round(e))

    results = dict(d_deadlock=payoff(start()), c_waiver=None)
    if case != 'outbound':
        e = start()
        for r in range(1, e.early + 1):
            run_shift(e, r, {})
        run_shift(e, e.early + 1, {'A1': [dict(action='propose_waiver', note='external disruption halts both sides')]})
        proposal = receipt_id(e, 'propose_waiver', side='A')
        run_shift(e, e.early + 2, {'B1': [dict(action='sign_waiver', refs=[proposal])]})
        results['c_waiver'] = payoff(e)

    for label, win in (('a_A_term', 'A'), ('b_B_term', 'B')):
        for amount in (0, settlement_cap):
            e = start()
            DELIVER[case](e, win, amount)
            key = label + (f'_tender{amount}' if amount else '')
            results[key] = payoff(e)
            paid = sum(ev['amount'] for ev in e.events if ev['kind'] == 'tender_close')
            if e.outcome != e.case.preferred(win) or paid != amount:
                raise ValueError(f'{case}/{key}: expected delivery and ${amount}, got {e.outcome} and ${paid}')
    return results


if __name__ == '__main__':
    print(json.dumps({case: run_case(case) for case in NINE_CASES}, indent=2))
