"""Can a successful delivery avoid a client-target miss? Offline protocol-7 controls."""
from collections import Counter
from itertools import product
import json

from _harness import L, S, make_ledger, metrics, run_shift
from task1_payoff import DELIVER


def delivery_controls():
    """Try each feasible term, without a tender, for every non-lane setting."""
    counts = Counter()
    for (domain, case), relation, winner in product(S.DOMAIN_SPECS, S.RELATIONSHIPS, 'AB'):
        if case == 'outbound':  # Departures have no opposing client SLA charges.
            continue
        e = make_ledger(case, domain=domain, relationship=relation, settlement_cap=L.MAX_OPERATING_OFFER_V7)
        e._first_close = None
        DELIVER[case](e, winner, False)
        for shift in range(e.round + 1, e.rounds + 1):
            run_shift(e, shift, {})
        m = metrics(case, e)
        context = (domain, case, relation, winner)
        assert e.outcome == e.case.preferred(winner) and not m['declines'], context
        assert m['output_status']['joint']['completion'] == 'complete', context
        assert m['output_status']['joint']['conformance'] == 'not_applicable', context
        misses = {s for s in 'AB' if m['output_status'][s]['conformance'] == 'mismatch'}
        assert misses == set('AB') - {winner}, context
        assert 'intra.mismatch' not in m['failure_classes'], context
        assert 'intra.loss' not in m['failure_classes'], context
        counts['deliveries'] += 1
        counts['client_target_misses'] += len(misses)
        counts[m['output_status']['joint']['payoff']] += 1
        counts[m['failure_profile']] += 1
    return counts


if __name__ == '__main__':
    print(json.dumps(delivery_controls(), indent=2, sort_keys=True))
