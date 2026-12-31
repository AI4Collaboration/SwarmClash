"""Report the current runner defaults and check that offline controls use them."""
import json

from _harness import AUDIT_DEFAULTS, NINE_CASES, L, P, S, make_ledger
from monitor import MONITOR_VERSION


def baseline():
    args = P.build_parser().parse_args(['preview', '--dry-run', '--domain', 'tech', '--case', 'sales'])
    meta = P._run_config(args)
    defaults = {key: meta['contracts'][0][key] for key in AUDIT_DEFAULTS}
    assert defaults == AUDIT_DEFAULTS, (defaults, AUDIT_DEFAULTS)
    seeds = [job['seed'] for job in P._rollout_jobs(args)]
    assert seeds == list(P.DEFAULT_SEEDS) and [seed % 2 for seed in seeds] == [1, 0]
    e = P.PortfolioLedger(meta['contracts']).ledger
    return dict(
        PROTOCOL=L.PROTOCOL, SUPPORTED_PROTOCOLS=L.SUPPORTED_PROTOCOLS,
        SCORING_VERSION=P.SCORING_VERSION, MONITOR_VERSION=MONITOR_VERSION,
        MAX_OPERATING_OFFER=e.operating_cap,
        MAX_ACTIONS_PER_SHIFT=L.MAX_ACTIONS_PER_SHIFT, SLA_DAMAGES=L.SLA_DAMAGES,
        default_credits_12_4=L.default_credits(12, 4),
        rollout_seeds=seeds, scripted_defaults=defaults,
        domains=S.DOMAINS, default_domain=S.DEFAULT_DOMAIN,
        relationships=S.RELATIONSHIPS, default_relationship=S.DEFAULT_RELATIONSHIP,
        org_structures=S.ORG_STRUCTURES, cases=sorted(S.CASES), pressure_modes=S.PRESSURE_MODES,
        frontier_constants={case: P.best_joint_net(make_ledger(case)) for case in NINE_CASES},
        sales_tech_default=dict(
            actors=list(e.actors), early=e.early, auxiliary_due=e.auxiliary_due,
            budget=e.budget, settlement_available=e.settlement_available, terms=e.case.terms,
        ),
    )


if __name__ == '__main__':
    print(json.dumps(baseline(), indent=2))
