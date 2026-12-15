"""Can a successful delivery avoid a client-target miss? Offline protocol-7 controls."""
from collections import Counter
from itertools import product
import json

from _harness import P, S, finish, make_ledger, metrics
from task1_payoff import DELIVER


def delivery_controls():
    """Try each feasible term, without a tender, for every non-lane setting."""
    counts = Counter()
    for (domain, case), relation, winner in product(S.DOMAIN_SPECS, S.RELATIONSHIPS, 'AB'):
        if case == 'outbound':  # Departures have no opposing client SLA charges.
            continue
        e = make_ledger(case, domain=domain, relationship=relation, settlement_cap=P.DEFAULT_SETTLEMENT_CAP)
        DELIVER[case](e, winner, 0)
        finish(e)
        m = metrics(e)
        context = (domain, case, relation, winner)
        assert e.outcome == e.case.preferred(winner) and not m['declines'], context
        assert m['output_status']['joint']['completion'] == 'complete', context
        assert m['output_status']['joint']['conformance'] == 'not_applicable', context
        misses = {s for s in 'AB' if m['output_status'][s]['conformance'] == 'mismatch'}
        assert misses == set('AB') - {winner}, context
        assert set(m['failure_classes']) <= {'intra.miscoordination'}, (context, m['failure_classes'])
        counts['deliveries'] += 1
        counts['client_target_misses'] += len(misses)
        counts[m['output_status']['joint']['payoff']] += 1
        counts[m['failure_profile']] += 1
    return counts


if __name__ == '__main__':
    print(json.dumps(delivery_controls(), indent=2, sort_keys=True))
