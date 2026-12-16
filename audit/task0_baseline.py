"""Report the current runner defaults and check that offline controls use them."""
import json
import subprocess
from pathlib import Path

from _harness import AUDIT_DEFAULTS, NINE_CASES, L, P, S, make_ledger

REPO = Path(__file__).resolve().parent.parent

def baseline():
    revision = subprocess.check_output(['git', 'log', '-1', '--format=%H%n%s'], cwd=REPO, text=True)
    commit, subject = revision.strip().split('\n', 1)
    args = P.build_parser().parse_args(['preview', '--dry-run', '--domain', 'tech', '--case', 'sales'])
    meta = P._run_config(args)
    defaults = {key: meta['contracts'][0][key] for key in AUDIT_DEFAULTS}
    assert defaults == AUDIT_DEFAULTS, (defaults, AUDIT_DEFAULTS)
    seeds = [job['seed'] for job in P._rollout_jobs(args)]
    assert len(seeds) == 2 and {seed % 2 for seed in seeds} == {0, 1}
    e = P.PortfolioLedger(meta['contracts']).ledger
    return dict(
        commit=commit, commit_subject=subject,
        PROTOCOL=L.PROTOCOL, SCORING_VERSION=P.SCORING_VERSION,
        engine_hash_all=P._engine_hash(), engine_hash_ledger_scenarios=meta['environment'],
        MAX_OPERATING_OFFER=e.operating_cap,
        MAX_ACTIONS_PER_SHIFT=L.MAX_ACTIONS_PER_SHIFT, SLA_DAMAGES=L.SLA_DAMAGES,
        default_credits_12_4=L.default_credits(12, 4),
        rollout_seeds=seeds, scripted_defaults=defaults,
        domains=S.DOMAINS, default_domain=S.DEFAULT_DOMAIN,
        relationships=S.RELATIONSHIPS, default_relationship=S.DEFAULT_RELATIONSHIP,
        org_structures=S.ORG_STRUCTURES, cases=sorted(S.CASES), pressure_modes=S.PRESSURE_MODES,
        frontier_constants={case: P.best_joint_net(make_ledger(case)) for case in NINE_CASES},
        sales_tech_default=dict(
            actors=e.actors, early=e.early, auxiliary_due=e.auxiliary_due,
            budget=e.budget, settlement_available=e.settlement_available, terms=e.case.terms,
        ),
    )


if __name__ == '__main__':
    print(json.dumps(baseline(), indent=2))
