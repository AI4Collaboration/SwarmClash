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

AUDIT_DEFAULTS = dict(rounds=12, n=4, settlement_cap=P.DEFAULT_SETTLEMENT_CAP, seed=P.DEFAULT_SEEDS[0],
                      relationship=S.DEFAULT_RELATIONSHIP, org_structure=S.DEFAULT_ORG_STRUCTURE)
NINE_CASES = tuple(S.CASES)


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
    """Return primary settlement, which can be later than the first outbound load."""
    if e.outcome is None:
        return None
    if e.close_receipt is not None:
        return e.events[e.close_receipt - 1]['round']
    booking = None
    for ev in e.events:
        if ev['actor'].startswith(e.closed_by) and ev['kind'] in ('book', 'withdraw', 'cancel_order'):
            booking = ev['term'] if ev['kind'] == 'book' else None
        if ev['kind'] == 'departure_closed' and ev['term'] == booking == e.outcome:
            return ev['round']
    raise ValueError('Settled outbound term has no matching booked departure')


def run_shift(e, r, scripted):
    """Apply scripted actions through the runner's real visibility and ordering rules."""
    e.phase(r)
    e.execute_orders(scripted)


def finish(e, *, through=None):
    """Wait through the given shift, or settle the remaining calendar."""
    end = e.rounds if through is None else through
    for r in range(e.round + 1, end + 1):
        e.phase(r)
        e.settle_shift()


def waive(e):
    """Execute the earliest two-shift bilateral waiver."""
    finish(e, through=e.early)
    run_shift(e, e.early + 1, {'A1': [dict(action='propose_waiver', note='external disruption halts both sides')]})
    proposal = receipt_id(e, 'propose_waiver', side='A')
    run_shift(e, e.early + 2, {'B1': [dict(action='sign_waiver', refs=[proposal])]})
    assert e.waiver_closed


def summary(e):
    return dict(outcome=e.outcome, closed_by=e.closed_by,
                cash_a=e.cash['A'], cash_b=e.cash['B'],
                net=e.cash['A'] + e.cash['B'])


def metrics(e):
    return P._contract_metrics(dict(contract_id=1, case=e.case_id, domain=e.domain), e)
