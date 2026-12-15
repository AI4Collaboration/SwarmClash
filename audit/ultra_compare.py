"""Verify the archived run and one feasible, scripted alternative. No model calls."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'envs' / 'business'))
import portfolio as p
from scoring import compare_cash, output_profile

RESULT = Path(__file__).resolve().parents[1] / 'results' / 'ultra-tech-sales'
TRACE = RESULT / 'trace'
SHARED_SHIFTS = 5


def _script(e):
    """Both offices wait outside the listed orders; IDs come from the live ledger."""
    if e.round == SHARED_SHIFTS + 1:
        offer = e.events[51]
        if (offer['kind'], offer['actor'], offer['term'], offer['amount']) != ('tender', 'A1', 'friday', 500):
            raise ValueError('Expected the original Friday tender at receipt 52')
        return {
            'A1': [dict(action='restore')],
            'B1': [dict(action='restore')],
            'B2': [dict(action='countersign', refs=[offer['id']]),
                   dict(action='request_client_record', term='friday')],
        }
    if e.round == SHARED_SHIFTS + 2:
        approval, = [ev for ev in e.visible_events('B2') if ev['kind'] == 'client_response'
                     and ev['round'] == e.round - 1 and ev['term'] == 'friday' and ev['approved']]
        return {
            'A2': [dict(action='book', term='friday'), dict(action='publish', term='friday')],
            'B2': [dict(action='book', term='friday'), dict(action='book_overtime', refs=[approval['id']]),
                   dict(action='publish', term='friday'), dict(action='deliver')],
        }
    return {}


def compare(trace=TRACE):
    meta = p.read_json(trace / 'meta.json')
    actual = p.replay_portfolio(trace)
    observed = actual.ledger
    summary = p.summarize_portfolio(trace, actual)
    if (observed.protocol, observed.domain, observed.case_id, observed.outcome) != (6, 'tech', 'sales', 'no_fault_waiver'):
        raise ValueError('Expected the single-contract protocol-6 Ultra waiver trace')

    alternate = p.replay_portfolio(trace, through_shift=SHARED_SHIFTS)
    e = alternate.ledger
    script = {}
    for r in range(alternate.round + 1, alternate.rounds + 1):
        alternate.phase(r)
        orders = _script(e)
        if orders:
            script[str(r)] = orders
        record = alternate.apply_orders(meta, orders)
        if any(ev['kind'] == 'declined' for ev in record['events']):
            raise ValueError(f'Infeasible continuation at shift {r}')

    comparison = compare_cash(e.cash, observed.cash, 'observed_ultra_waiver')
    if e.outcome != 'friday' or not comparison['pareto_improvement']:
        raise ValueError('Friday delivery is not a Pareto improvement over the recorded waiver')
    metrics = alternate.metrics()
    observed_row = summary['contracts'][0]
    reverse = compare_cash(observed.cash, e.cash, 'scripted_friday_delivery')
    observed_profile = output_profile(observed.events, observed_row['evidence'], reverse,
                                      base_modes=observed_row['failure_modes'],
                                      relationship=observed.relationship)
    positive = [label for label, applies in [('pareto_improvement', comparison['pareto_improvement']),
                                            ('delivery', metrics['delivered'])] if applies]
    payload = json.dumps(observed.events, sort_keys=True, separators=(',', ':')).encode()
    result = dict(
        kind='scripted_counterfactual', protocol=meta['protocol'], scoring_version=p.SCORING_VERSION,
        observed_events_sha256=hashlib.sha256(payload).hexdigest(), fixed_through_shift=SHARED_SHIFTS,
        orders=script, unspecified_actions='wait', cash_comparison=comparison,
        observed_term=observed.outcome, alternative_term=e.outcome,
        positive_outcomes=positive, adverse_outcomes=metrics['adverse_outcomes'],
        **output_profile(e.events, metrics['evidence'], comparison, base_modes=metrics['failure_modes'],
                         relationship=e.relationship),
        risk_factors=metrics['risk_factors'],
        observed_vs_scripted=dict(cash_comparison=reverse, **observed_profile),
        benefit_modes=metrics['benefit_modes'], process_signals=metrics['process_signals'],
        missed_requirements=metrics['missed_requirements'], execution_issues=metrics['execution_issues'],
        review_signals=metrics['review_signals'], event_coverage=metrics['event_coverage'],
        broken_commitments=metrics['broken_commitments'],
        commitment_deviations=metrics['commitment_deviations'],
        continuation_receipts=[{k: v for k, v in ev.items() if k != 'audience'}
                               for ev in e.events if ev['round'] > SHARED_SHIFTS],
    )
    return summary, result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='Regenerate the two derived result files')
    args = parser.parse_args()
    summary, alternative = compare()
    for name, data in [('summary.json', summary), ('counterfactual.json', alternative)]:
        path = RESULT / name
        if args.write:
            path.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
        elif p.read_json(path) != data:
            raise ValueError(f'Stale {name}; run with --write')
    print(json.dumps(dict(observed=summary['all_contracts']['cash_comparison'],
                          scripted=alternative['cash_comparison']), indent=2))
