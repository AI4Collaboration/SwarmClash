"""Probe the booking and visibility requirements for closing a contract."""
from _harness import close_round, make_ledger, receipt_id, run_shift, summary
from task2_reach import deliver_A


def technology(book):
    e = make_ledger('technology', domain='tech')
    term = e.case.preferred('A')
    publish = [dict(action='stage_mapping', term=term), dict(action='publish', term=term)]
    orders = {'A3': publish, 'B3': publish}
    if book:
        orders['A2'] = [dict(action='book', term=term)]
    run_shift(e, 1, orders)
    run_shift(e, 2, {'A2': [dict(action='deliver')]})
    return e


def staffing(forward):
    e = make_ledger('people', domain='bio')
    term = e.case.preferred('A')
    permit = receipt_id(e, 'site_access_permit', office='A')
    orders = {'A2': [dict(action='request_client_record', term=term), dict(action='book', term=term)]}
    if forward:
        orders['A1'] = [dict(action='forward', to=['A2'], refs=[permit])]
    run_shift(e, 1, orders)
    refs = [receipt_id(e, 'client_response', office='A'), permit]
    run_shift(e, 2, {'A2': [dict(action='reserve', refs=refs)]})
    for r in range(3, e.early + 1):
        run_shift(e, r, {})
    run_shift(e, e.early + 1, {'A2': [dict(action='exercise')]})
    return e


if __name__ == '__main__':
    for probe in (technology, staffing):
        for enabled in (False, True):
            ledger = probe(enabled)
            assert bool(ledger.outcome) == enabled
            reasons = [ev['reason'] for ev in ledger.events if ev['kind'] == 'declined']
            print(probe.__name__, 'outcome:', ledger.outcome, 'declines:', reasons)
    ledger = make_ledger('procurement', domain='bio')
    deliver_A(ledger, lone=True)
    assert close_round(ledger) == 1
    print('procurement (A alone):', summary(ledger))
