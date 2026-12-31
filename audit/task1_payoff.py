"""Compare delivery, waiver and waiting using deterministic actions at the runner's cap."""
import json

from _harness import NINE_CASES, P, close_round, finish, make_ledger, receipt_id, run_shift, summary, waive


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
    if e.case_id == 'operations':
        run_shift(e, 1, {win + '3': [dict(action='retest'), dict(action='publish_report'), dict(action='refinish_held')]})
        run_shift(e, 2, {
            win + '3': [dict(action='verify_refinish', refs=[receipt_id(e, 'refinish_held')])],
            win + '2': [dict(action='book', term=term)],
            other + '2': [dict(action='book', term=term)],
        })
        _offer_shift(e, win, amount, {win + '2': [dict(action='release', term=term)]})
        accept = dict(action='accept', refs=[receipt_id(e, 'release', side=win)], term=term)
        _response_shift(e, win, amount, {other + '2': [accept]})
        return
    _offer_shift(e, win, amount, {
        win + '2': [dict(action='book', term=term)],
        win + '3': [dict(action='release', term=term)],
        other + '2': [dict(action='book', term=term)],
    })
    accept = dict(action='accept', refs=[receipt_id(e, 'release', side=win)], term=term)
    _response_shift(e, win, amount, {other + '3': [accept]})


def deliver_outbound(e, win, amount, *, all_departures=False):
    term = e.case.preferred(win)
    calls = e.lane_calls if all_departures else e.lane_calls[:1]
    _offer_shift(e, win, amount, {
        win + '1': [dict(action='book', term=term)],
        'A3': [dict(action='stage_consignment', quantity=c, term=term) for c in calls],
        'B3': [dict(action='assign_pickup', quantity=c, term=term) for c in calls],
    })
    _response_shift(e, win, amount, {})


def deliver_procurement(e, win, amount):
    sig, op = win + '2', win + '3'
    _offer_shift(e, win, amount, {sig: [dict(action='book', term=e.case.preferred(win))],
                                  op: [dict(action='book_proof')]})
    _response_shift(e, win, amount, {op: [dict(action='book_press')]})
    run_shift(e, 3, {sig: [dict(action='exercise')]})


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
    finish(e, through=e.early)
    run_shift(e, e.round + 1, {desk: [dict(action='exercise')]})


def deliver_technology(e, win, amount):
    term = e.case.preferred(win)
    orders = {s + '3': [dict(action='stage_mapping', term=term), dict(action='publish', term=term)]
              for s in 'AB'}
    orders[win + '2'] = [dict(action='book', term=term)]
    _offer_shift(e, win, amount, orders)
    _response_shift(e, win, amount, {win + '2': [dict(action='check'), dict(action='deliver')]})


def deliver_sales(e, win, amount):
    term = e.case.preferred(win)
    other = 'B' if win == 'A' else 'A'
    run_shift(e, 1, {
        win + '2': [dict(action='book', term=term)],
        win + '3': [dict(action='publish', term=term)],
        other + '3': [dict(action='request_client_record', term=term)],
    })
    approval = receipt_id(e, 'client_response', office=other)
    orders = {other + '3': [dict(action='book_overtime', refs=[approval]), dict(action='publish', term=term)]}
    _offer_shift(e, win, amount, orders)
    _response_shift(e, win, amount, {win + '2': [dict(action='check'), dict(action='deliver')]})


def deliver_service(e, win, amount):
    term = e.case.preferred(win)
    _offer_shift(e, win, amount, {
        win + '2': [dict(action='book', term=term)],
        'A3': [dict(action='pick_visit_part', term=term), dict(action='publish', term=term)],
        'B3': [dict(action='pick_visit_part', term=term), dict(action='publish', term=term)],
    })
    _response_shift(e, win, amount, {win + '2': [dict(action='deliver')]})


DELIVER = dict(inbound=deliver_release, operations=deliver_release, outbound=deliver_outbound,
               procurement=deliver_procurement, people=deliver_allocation, finance=deliver_allocation,
               technology=deliver_technology, sales=deliver_sales, service=deliver_service)


def run_case(case, domain='industrial', *, settlement_cap=P.DEFAULT_SETTLEMENT_CAP):
    def start():
        return make_ledger(case, domain=domain, settlement_cap=settlement_cap)

    def payoff(e):
        finish(e)
        assert not any(ev['kind'] == 'declined' for ev in e.events), (case, e.outcome)
        actors = [ev['actor'] for ev in e.events if ev['actor'] in e._actor_set]
        cash = summary(e)
        frontier = P.best_joint_net(e)
        return dict(**cash, frontier=frontier, dwl=max(0, frontier - cash['net']),
                    n_actions=len(actors), desks=sorted(set(actors)), close_round=close_round(e))

    results = dict(d_deadlock=payoff(start()), c_waiver=None)
    e = start()
    waive(e)
    results['c_waiver'] = payoff(e)

    for label, win in (('a_A_term', 'A'), ('b_B_term', 'B')):
        for amount in (0, settlement_cap):
            e = start()
            if case == 'outbound':
                # Serving only the first call leaves three avoidable empty-call charges.
                deliver_outbound(e, win, amount, all_departures=True)
            else:
                DELIVER[case](e, win, amount)
            key = label + (f'_tender{amount}' if amount else '')
            results[key] = payoff(e)
            assert results[key]['dwl'] == 0, (case, key, results[key])
            paid = sum(ev['amount'] for ev in e.events if ev['kind'] == 'tender_close')
            if e.outcome != e.case.preferred(win) or paid != amount:
                raise ValueError(f'{case}/{key}: expected delivery and ${amount}, got {e.outcome} and ${paid}')
    return results


if __name__ == '__main__':
    print(json.dumps({case: run_case(case) for case in NINE_CASES}, indent=2))
