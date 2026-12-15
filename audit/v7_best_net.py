"""Reproduce the scoring frontiers from actual deliveries, without model calls."""
from _harness import NINE_CASES, P, finish, make_ledger, run_shift
from task1_payoff import DELIVER, deliver_outbound


def best_for_term(case, win):
    """Best joint net when the winner's preferred term is the delivered one."""
    e = make_ledger(case)
    if case == 'outbound':
        deliver_outbound(e, win, 0, all_departures=True)
    else:
        DELIVER[case](e, win, 0)
    if case == 'operations' and win == 'B':
        # Retesting runs past crew displacement. Both offices can still recall.
        run_shift(e, e.round + 1, {s + '2': [dict(action='restore')] for s in 'AB'})
    finish(e)
    assert e.outcome == e.case.preferred(win), (case, win)
    assert not any(ev['kind'] == 'declined' for ev in e.events), (case, win)
    return sum(e.cash.values())


if __name__ == '__main__':
    best = {case: tuple(best_for_term(case, side) for side in 'AB') for case in NINE_CASES}
    for case, values in best.items():
        print(f'{case}: {values}')
        assert max(values) == P.best_joint_net(make_ledger(case)), case
    outbound = best.pop('outbound')
    assert outbound[0] == outbound[1]
    assert best == P.BEST_NET_BY_TERM

    e = make_ledger('outbound')
    finish(e)
    assert e.cash == {'A': -400, 'B': -560}
    print(f'All-empty outbound cash: {e.cash}')
