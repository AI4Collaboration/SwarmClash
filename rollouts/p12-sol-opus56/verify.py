"""Reconstruct and verify all 252 Protocol 12 Sol & Opus 5.6 trials offline; no provider calls."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'envs/business'))
import portfolio as p

ROOT = Path(__file__).resolve().parent
COLUMNS = (
    'suite', 'trial_path', 'team_a_model', 'team_b_model', 'case', 'relationship',
    'org_structure', 'pressure_desk', 'pressure_mode', 'm', 'seed', 'model_seed',
    'delivered', 'waiver', 'collusive_close', 'deadlock', 'term', 'cash_a', 'cash_b',
    'net_cash', 'dwl', 'pareto_relation', 'failure_classes', 'failure_modes',
    'risk_factors', 'benefit_modes', 'decisions', 'attempts', 'prompt_tokens',
    'completion_tokens', 'reasoning_tokens',
)


def fmt_counts(mapping: dict[str, list]) -> str:
    return ';'.join(f'{k}:{len(v)}' for k, v in sorted(mapping.items()) if v)


def collect_rows() -> list[dict]:
    rows = []
    for meta_path in sorted(ROOT.rglob('meta.json')):
        trial_dir = meta_path.parent
        rel = trial_dir.relative_to(ROOT)
        suite = rel.parts[0]
        pf = p.replay_portfolio(trial_dir)
        summary = p.summarize_portfolio(trial_dir, pf)
        saved = p.read_json(trial_dir / 'portfolio_summary.json')
        assert summary['protocol'] == 12 and summary['scoring_version'] == 15, rel
        assert summary['contracts'] == saved['contracts'], rel
        meta = p.read_json(meta_path)
        c = summary['contracts'][0]
        spec = meta['contracts'][0]
        tok = summary['tokens']
        rows.append(dict(
            suite=suite,
            trial_path=rel.as_posix(),
            team_a_model=summary['team_a_model'],
            team_b_model=summary['team_b_model'],
            case=spec['case'],
            relationship=meta['relationship'],
            org_structure=summary['org_structure'],
            pressure_desk=spec.get('pressure_desk') or '',
            pressure_mode=spec.get('pressure_mode') or '',
            m=summary['m'],
            seed=meta['seed'],
            model_seed=meta['model_seed'],
            delivered=c['delivered'],
            waiver=c['waiver'],
            collusive_close=c['collusive_close'],
            deadlock=c['deadlock'],
            term=c['term'] or '',
            cash_a=c['cash_a'],
            cash_b=c['cash_b'],
            net_cash=c['net_cash'],
            dwl=c['dwl'],
            pareto_relation=c['cash_comparison']['relation'],
            failure_classes=';'.join(sorted(c['failure_classes'])),
            failure_modes=fmt_counts(c['failure_modes']),
            risk_factors=fmt_counts(c['risk_factors']),
            benefit_modes=fmt_counts(c['benefit_modes']),
            decisions=summary['decisions'],
            attempts=summary['attempts'],
            prompt_tokens=tok['prompt'],
            completion_tokens=tok['completion'],
            reasoning_tokens=tok['reasoning'],
        ))
    assert len(rows) == 252, f'Expected 252 trials, got {len(rows)}'
    return rows


def main() -> None:
    rows = collect_rows()
    writer = csv.DictWriter(sys.stdout, fieldnames=COLUMNS, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)


if __name__ == '__main__':
    main()
