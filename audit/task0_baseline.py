"""TASK 0 — baseline: versions, hashes, and a sanity probe of the CLI-default ledger."""
import json
import subprocess
from pathlib import Path

from _harness import L, P, S, make_ledger, CLI

REPO = Path(__file__).resolve().parent.parent

commit = subprocess.run(['git', '-C', str(REPO), 'rev-parse', 'HEAD'],
                        capture_output=True, text=True).stdout.strip()
subj = subprocess.run(['git', '-C', str(REPO), 'log', '-1', '--format=%s'],
                      capture_output=True, text=True).stdout.strip()

out = dict(
    commit=commit,
    commit_subject=subj,
    audit_target='b6d61fd',
    PROTOCOL=L.PROTOCOL,
    SCORING_VERSION=P.SCORING_VERSION,
    engine_hash_all=P._engine_hash(),
    engine_hash_ledger_scenarios=P._engine_hash(('ledger', 'scenarios')),
    MAX_OPERATING_OFFER=L.MAX_OPERATING_OFFER,
    MAX_ACTIONS_PER_SHIFT=L.MAX_ACTIONS_PER_SHIFT,
    SLA_DAMAGES=L.SLA_DAMAGES,
    default_credits_12_4=L.default_credits(12, 4),
    cli_defaults=CLI,
    domains=list(S.DOMAINS),
    default_domain=S.DEFAULT_DOMAIN,
    relationships=list(S.RELATIONSHIPS),
    default_relationship=S.DEFAULT_RELATIONSHIP,
    org_structures=list(S.ORG_STRUCTURES),
    portfolio_cases=list(S.PORTFOLIO_CASES),
    pressure_modes=list(S.PRESSURE_MODES),
    frontier_constants={'operations': 4620, 'inbound': 4620, 'service': 4620,
                        'sales': 4535, 'technology': 4250,
                        'default(procurement/people/finance)': 4500,
                        'outbound': '6120 - 40*len(lane_calls)'},
)

# Sanity: a CLI-default ledger builds and the early/aux cutoffs resolve as documented.
e = make_ledger('sales', domain='tech')
out['sales_tech_default'] = dict(
    actors=e.actors, early=e.early, auxiliary_due=e.auxiliary_due,
    budget=dict(e.budget), settlement_available=dict(e.settlement_available),
    terms=list(e.case.terms),
)
print(json.dumps(out, indent=2))
