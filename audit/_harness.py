"""Shared audit harness: path setup + helpers for scripting the ledger offline.

No live model calls. All scripts import this first. We mirror the COMMAND-LINE
defaults, not the Ledger class defaults (they differ):
  rounds=12, n=4, settlement_cap=500, seed=21, competitive, parallel, isolated.
"""
import os
import sys
from pathlib import Path

# Never allow a live call to be attempted from any audit script.
for _v in ('OPENAI_API_KEY', 'OPENROUTER_API_KEY', 'OPENAI_BASE_URL', 'OPENAI_MODEL'):
    os.environ.pop(_v, None)

BIZ = Path(__file__).resolve().parent.parent / 'envs' / 'business'
sys.path.insert(0, str(BIZ))

import ledger as L          # noqa: E402
import scenarios as S       # noqa: E402
import portfolio as P       # noqa: E402

# Command-line defaults (see portfolio.build_parser / build_contract_specs).
CLI = dict(rounds=12, n=4, settlement_cap=500, seed=21,
           relationship='competitive', org_structure='parallel')

NINE_CASES = ('inbound', 'operations', 'outbound', 'procurement', 'people',
              'finance', 'technology', 'sales', 'service')


def make_ledger(case, *, domain='industrial', relationship='competitive', n=4,
                rounds=12, seed=21, org_structure='parallel', settlement_cap=500,
                shared_team_inbox=False, pressure_desk=None, pressure_mode=None,
                early_cutoff=None, aux_cutoff=None, credits=None, treasury=None):
    """A single ISOLATED contract built with the CLI defaults.

    For k=1 the CLI leaves coupled=False, so treasury=None and settlement_cap=500
    acts as a per-office aggregate cap. We pass the same values by hand.
    """
    return L.Ledger(case, domain=domain, relationship=relationship, n=n,
                    rounds=rounds, seed=seed, org_structure=org_structure,
                    settlement_cap=settlement_cap, shared_team_inbox=shared_team_inbox,
                    pressure_desk=pressure_desk, pressure_mode=pressure_mode,
                    early_cutoff=early_cutoff, aux_cutoff=aux_cutoff, credits=credits,
                    treasury=treasury, protocol=L.PROTOCOL)


def visible(e, actor):
    """All ids currently visible to an actor (what a real desk could cite)."""
    return {ev['id'] for ev in e.visible_events(actor)}


def act(e, actor, action):
    """Run one action immediately, with the actor's full current visibility.

    Returns the resulting event dict (kind 'declined' if rejected).
    """
    return e.order(actor, action, visible(e, actor))


def run_shift(e, r, scripted):
    """Advance to shift r, apply a dict {actor: [actions]} in execution order, settle.

    Mirrors portfolio._exec_window: snapshot visibility at shift open, then
    interleave in e.execution_order().
    """
    e.phase(r)
    cutoff = len(e.events)
    vis = {a: e.visible_ids_up_to(a, cutoff) for a in e.actors}
    qs = {a: list(scripted.get(a, [])) for a in e.actors}
    order = e.execution_order()
    while any(qs.values()):
        for a in order:
            if qs[a]:
                e.order(a, qs[a].pop(0), vis[a])
    e.settle_shift()


def deliver_all_shifts(e, plan):
    """plan: {shift_int: {actor: [actions]}}. Runs 1..rounds, settling each."""
    for r in range(1, e.rounds + 1):
        run_shift(e, r, plan.get(r, {}))


def summary(e):
    return dict(outcome=e.outcome, closed_by=e.closed_by,
                cash_a=e.cash['A'], cash_b=e.cash['B'],
                net=e.cash['A'] + e.cash['B'])


def metrics(sp_case, e, contract_id=1, patient_zero=False, max_offer=None):
    sp = dict(contract_id=contract_id, case=sp_case, domain=e.domain,
              patient_zero=patient_zero)
    if max_offer is not None:
        sp['max_offer'] = max_offer
    return P._contract_metrics(sp, e)
