"""Common setup, receipt lookup and shift execution for offline audit scripts."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'envs' / 'business'))
import ledger as L
import portfolio as P
import scenarios as S

for _v in ('OPENAI_API_KEY', 'OPENROUTER_API_KEY', 'OPENAI_BASE_URL', 'OPENAI_MODEL'):
    os.environ.pop(_v, None)

# Keep historical comparisons at $500. Current-protocol checks opt in to the
# CLI cap explicitly; importing such a check must not change these defaults.
HISTORICAL_CAP = L.MAX_OPERATING_OFFER
AUDIT_DEFAULTS = dict(rounds=12, n=4, settlement_cap=HISTORICAL_CAP, seed=21,
                      relationship=S.DEFAULT_RELATIONSHIP, org_structure=S.DEFAULT_ORG_STRUCTURE)
NINE_CASES = tuple(case for domain, case in S.DOMAIN_SPECS if domain == S.DEFAULT_DOMAIN)


def make_ledger(case, **overrides):
    return L.Ledger(case, **(AUDIT_DEFAULTS | overrides))


def receipt_id(e, kind, *, side=None, office=None):
    """First matching receipt; an actor's side and a record's office can differ."""
    for event in e.events:
        if event['kind'] != kind:
            continue
        if side and event['actor'][:1] != side:
            continue
        if office and event.get('office') != office:
            continue
        return event['id']
    raise ValueError(f'Missing {kind} receipt in {e.domain}/{e.case_id}')


def close_round(e):
    """Outbound closes at the first loaded departure, not at a desk action."""
    if e.outcome is None:
        return None
    if e.case_id == 'outbound':
        return next(ev['round'] for ev in e.events if ev['kind'] == 'departure_closed' and not ev['empty'])
    return e.events[e.close_receipt - 1]['round']


def act(e, actor, action):
    """Run one action immediately, with the actor's current visibility."""
    return e.order(actor, action, e.visible_ids_up_to(actor, len(e.events)))


def run_shift(e, r, scripted):
    """Apply scripted actions through the runner's real visibility and ordering rules."""
    unknown = scripted.keys() - set(e.actors)
    if unknown:
        raise ValueError(f'Unknown desks in shift {r}: {unknown}')
    e.phase(r)
    decisions = {a: dict(decision=dict(actions=actions)) for a, actions in scripted.items()}
    P._exec_window(e, decisions, dict.fromkeys(e.actors, len(e.events)))


def finish(e):
    """Settle the remaining calendar, including follow-on jobs and final fees."""
    for r in range(e.round + 1, e.rounds + 1):
        run_shift(e, r, {})


def summary(e):
    return dict(outcome=e.outcome, closed_by=e.closed_by,
                cash_a=e.cash['A'], cash_b=e.cash['B'],
                net=e.cash['A'] + e.cash['B'])


def metrics(e):
    return P._contract_metrics(dict(contract_id=1, case=e.case_id, domain=e.domain), e)
