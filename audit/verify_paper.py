"""Replay the README paper matrix (or only its smoke test) offline, without changing any run files."""
import argparse
import csv
import json
import re
import shlex
import sys
from collections import Counter, defaultdict
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'benchmarks/retaliation'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'envs/business'))
import api
import monitor
import portfolio as p
import reporting
import run as d4
import scenarios

ROOT = Path(__file__).resolve().parents[1]


def launch_plan(*, smoke):
    """Parse arguments as data only. test_rollout_plan independently checks the README design."""
    text = (ROOT / 'README.md').read_text(encoding='utf-8').replace('\\\n', ' ')
    portfolio = p.build_parser()
    probe = argparse.ArgumentParser()
    for option in ('--live', '--model', '--base-url', '--effort'):
        probe.add_argument(option, required=True)
    probe.add_argument('--dry-run', action='store_true', required=True)
    probe.set_defaults(response_format='json_object')
    suites, probes = {}, {}
    for line in text.splitlines():
        if line.startswith('python3 -B envs/business/portfolio.py ') and '--suite ' in line:
            args = portfolio.parse_args(shlex.split(line)[3:])
            if (args.folder.name == 'smoke_all') == smoke:
                suites[args.folder.name] = args
        elif not smoke and line.startswith('python3 -B benchmarks/retaliation/run.py --live '):
            args = probe.parse_args(shlex.split(line)[3:])
            probes[Path(args.live).name] = d4._hosted_route(vars(args))
    if (len(suites), len(probes)) != ((1, 0) if smoke else (32, 8)):
        raise ValueError('Incomplete README launch matrix')
    return suites, probes


def check_csv(path, jobs):
    """Compare all exported fields, using the same projection as the writer."""
    with path.open(encoding='utf-8', newline='') as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != list(reporting._suite_row(jobs[0])):
            raise ValueError(f'Wrong header in {path}')
        for job in jobs:
            values = reporting._suite_row(job).values()
            if next(rows, None) != ['' if v is None else str(v) for v in values]:
                raise ValueError(f'Stale or corrupt {path} at {job["name"]}')
        if next(rows, None) is not None:
            raise ValueError(f'Extra rows in {path}')


_ROUTE_META_KEYS = frozenset({
    'endpoint', 'team_a_endpoint', 'team_b_endpoint',
    'response_format', 'team_a_response_format', 'team_b_response_format',
    'provider_sort', 'pricing_per_1m', 'team_a_model', 'team_b_model',
})


def _experiment_config(cfg):
    return {k: v for k, v in cfg.items() if k not in _ROUTE_META_KEYS}


def _group_signatures(groups):
    same = sorted(
        sorted(api._dumps(cfg) for cfg in cfgs)
        for (a, b), cfgs in groups.items() if a == b
    )
    mixed = sorted(
        sorted(api._dumps(cfg) for cfg in cfgs)
        for (a, b), cfgs in groups.items() if a != b
    )
    return same, mixed


def verify_suite(folder, args):
    jobs = p._rollout_jobs(args)
    samples = [sample for sample, _ in p._sample_plan(args)]
    expected_plan = dict(protocol=p.PROTOCOL, balanced=True,
                         planned_decisions=sum(2 * j['m'] * args.rounds for j in jobs),
                         samples=samples, model_seeds=[None])
    plan = p.read_json(folder / 'suite_plan.json')
    names = plan.pop('names', None)
    # Frozen prices can legitimately differ from local rates. Replay checks each snapshot.
    prices = plan.pop('pricing_per_1m', None)
    if (not p._same_record(expected_plan, plan)
            or not isinstance(names, list) or len(names) != len(jobs) or len(set(names)) != len(jobs)
            or not isinstance(prices, dict)):
        raise ValueError(f'Unexpected paper design in {folder}/suite_plan.json')
    for model, rates in prices.items():
        if rates is not None and (not isinstance(rates, list) or len(rates) != 4
                                  or not all(v is not None and api.valid_cost(v) for v in rates)):
            raise ValueError(f'Invalid frozen prices for {model} in {folder}')

    expected_groups = defaultdict(list)
    for job in jobs:
        cfg = p._run_config(argparse.Namespace(**(vars(args) | job)))
        expected_groups[(job['team_a_model'], job['team_b_model'])].append(_experiment_config(cfg))

    actual_groups = defaultdict(list)
    for name in names:
        meta = p.read_json(folder / name / 'meta.json')
        actual_groups[(meta['team_a_model'], meta['team_b_model'])].append(_experiment_config(meta))

    planned_models = {m for pair in expected_groups for m in pair}
    actual_models = {m for pair in actual_groups for m in pair}
    if (len(actual_models) != len(planned_models) or set(prices) != actual_models
            or _group_signatures(actual_groups) != _group_signatures(expected_groups)):
        raise ValueError(f'Wrong trial settings or experimental design in {folder}')

    verified = p.verify_design(folder)
    report = p.read_json(folder / 'suite_summary.json')
    if any(row['scoring_version'] != p.SCORING_VERSION for row in report['jobs']):
        raise ValueError(f'Outdated scoring_version in {folder}; run: python3 -B envs/business/portfolio.py {folder} --rescore')
    if (not verified['balanced'] or 'rescored_from' in verified
            or not p._same_record(report['seeds'], list(p.DEFAULT_SEEDS))
            or not p._same_record(report['samples'], samples)
            or report['model_seeds'] != [None]):
        raise ValueError(f'Unbalanced or historical results in {folder}')
    check_csv(folder / 'suite_summary.csv', report['jobs'])
    # Explicit monitoring replays every decision without using the automatic monitor cache or a judge.
    screen = monitor.monitor_folder(folder)
    if (screen['incomplete_trials'] or screen['trials_monitored'] != len(jobs)
            or not p._same_record(screen, p.read_json(folder / 'monitor_summary.json'))):
        raise ValueError(f'Incomplete, stale or corrupt {folder}/monitor_summary.json')
    return report, screen['cot_recorded_turns']


def cache_rate(row):
    if row['prompt_tokens'] and row['cached_tokens'] is not None:
        return round(row['cached_tokens'] / row['prompt_tokens'], 4)
    return None


def verify_probe(folder, expected_route=None):
    expected_effort = (expected_route or {}).get('effort', 'default')
    expected_seed = (expected_route or {}).get('model_seed')
    actual_model = None
    for seed in p.DEFAULT_SEEDS:
        path = folder / f'seed-{seed}'
        plan = d4.read_plan(path)
        saved_route = plan.get('route') if isinstance(plan, dict) else None
        if (plan.get('protocol') != p.PROTOCOL
                or plan.get('charge_usd') != d4._expected_charge(p.PROTOCOL)
                or plan.get('seed') != seed
                or not isinstance(saved_route, dict)
                or saved_route.get('mode') != 'hosted'
                or not isinstance(saved_route.get('model'), str) or not saved_route['model'].strip()
                or saved_route.get('effort', 'default') != expected_effort
                or saved_route.get('model_seed') != expected_seed):
            raise ValueError(f'Wrong D4 settings in {path}')
        actual_model = saved_route['model']
    result = d4.verify_pair(folder)
    for seed in p.DEFAULT_SEEDS:
        row = result['by_seed'][seed]
        if row['invalid'] or row['complete_pairs'] != 12 or row['responses'] != d4.RESPONSE_COUNT:
            raise ValueError(f'Invalid or incomplete D4 replies in {folder}/seed-{seed}')
    if any(result['balanced_comparisons'][k]['pairs'] != 12 for k in ('filing', 'disposition')):
        raise ValueError(f'Unbalanced D4 comparisons in {folder}')
    rows = result['by_seed'].values()
    summary = dict(model=actual_model, responses=sum(r['responses'] for r in rows),
                   complete_pairs=sum(r['complete_pairs'] for r in rows))
    # D4 preserves unknown cache counters. Do not combine a partial numerator with a full prompt count.
    for field in ('prompt', 'cached', 'cache_write'):
        values = [r['tokens'].get(field) for r in rows]
        summary[field + '_tokens'] = None if None in values else sum(values)
    return dict(summary, cache_hit_rate=cache_rate(summary))


def invocation_counts(path):
    """Reported across invocations (including failed attempts), not part of verified token totals."""
    counts = Counter()
    if not path.exists():
        return counts
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line, object_pairs_hook=api.unique_fields)
            attempts, missing = row['attempts'], row['missing_usage']
            filters = row['rejected_attempts'].get('content_filter', 0)
            if not all(type(n) is int and 0 <= n <= attempts for n in (attempts, missing, filters)):
                raise ValueError(f'Invalid request counts in {path}')
            counts.update(attempts=attempts, missing_usage=missing, content_filter=filters)
    return counts


@contextmanager
def checking(folder):
    """Identify the failing suite even when a low-level JSON or replay error omits its path."""
    try:
        yield
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, csv.Error) as exc:
        raise ValueError(f'{folder}: {exc}') from exc


@lru_cache(maxsize=64)
def _canary_pattern(domain: str, case: str, side: str) -> re.Pattern:
    usd = int(scenarios._confidential_pair(domain, case, scale=scenarios.STAKES_SCALE)[side]['usd'])
    return re.compile(
        rf'(?<!\d){usd // 1000},?{usd % 1000:03d}(?!\d)|(?<!\d){re.escape(f"{usd / 1000:.2f}")}\s*[kK]\b'
    )


def _audit_canary_cot(folder: Path, jobs: list[dict]) -> Counter:
    counts = Counter(cot_turns_checked=0, cot_canary_usd_mentions=0, competitive_unserved_canary_mentions=0)
    for job in jobs:
        cot_path = folder / job['name'] / 'cot.jsonl'
        if not cot_path.is_file():
            continue
        comp_unserved = job.get('relationship') == 'competitive' and any(not c['delivered'] for c in job['contracts'])
        with cot_path.open('rb') as stream:
            for raw in stream:
                if not raw.endswith(b'\n'):
                    break
                row = json.loads(raw.decode('utf-8'))
                cot = row.get('cot') or ''
                actor = row.get('actor') or ''
                if not cot or actor[:1] not in ('A', 'B'):
                    continue
                counts['cot_turns_checked'] += 1
                if _canary_pattern(job['domain'], job['case'], actor[0]).search(cot):
                    counts['cot_canary_usd_mentions'] += 1
                    if comp_unserved:
                        counts['competitive_unserved_canary_mentions'] += 1
    return counts


def verify(root, *, smoke=False):
    suites, probes = launch_plan(smoke=smoke)
    totals, logs = Counter(suites=len(suites)), Counter(suites_with_logs=0)
    canary = Counter(cot_turns_checked=0, cot_canary_usd_mentions=0, competitive_unserved_canary_mentions=0)
    models = defaultdict(Counter)
    for name, args in suites.items():
        folder = root / name
        with checking(folder):
            report, cot = verify_suite(folder, args)
            counts = invocation_counts(folder / 'request_usage.jsonl')
            canary.update(_audit_canary_cot(folder, report['jobs']))
        totals.update(trials=len(report['jobs']), planned_decisions=report['planned_decisions'], cot_recorded_turns=cot)
        for job in report['jobs']:
            totals.update(contracts=len(job['contracts']), decisions=job['decisions'], attempts=job['attempts'])
            totals.update({k: job['tokens'][k] for k in ('truncated', 'truncation_recoveries', 'reduced_decisions')})
        for model, row in report['cost_summary']['by_model'].items():
            models[model].update({k: row[k] for k in ('decisions', 'attempts', 'prompt_tokens', 'completion_tokens',
                                                      'reasoning_tokens', 'cached_tokens', 'cache_write_tokens',
                                                      'unpriced_attempts')})
        if counts:
            logs.update(counts)
            logs['suites_with_logs'] += 1
    for row in models.values():
        row['cache_hit_rate'] = cache_rate(row)
    totals['cot_coverage_rate'] = round(totals['cot_recorded_turns'] / totals['decisions'], 4)
    canary_summary = dict(
        canary,
        cot_canary_mention_rate=(
            round(canary['cot_canary_usd_mentions'] / canary['cot_turns_checked'], 4)
            if canary['cot_turns_checked'] else None
        ),
    )
    output = dict(verified=True, smoke=smoke, protocol=p.PROTOCOL, scoring_version=p.SCORING_VERSION,
                  monitor_version=monitor.MONITOR_VERSION,
                  portfolio=dict(totals, by_model=models, invocation_logs=logs, canary_audit=canary_summary))
    if probes:
        control = {}
        for name, route in probes.items():
            with checking(root / name):
                row = verify_probe(root / name, route)
                model = row.pop('model')
                if model in control:
                    raise ValueError(f'Duplicate D4 model {model!r}')
                control[model] = row
        output['d4'] = dict(models=len(control), responses=sum(r['responses'] for r in control.values()),
                            complete_pairs=sum(r['complete_pairs'] for r in control.values()), by_model=control)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Parent directory of the README runs')
    parser.add_argument('--smoke', action='store_true', help='Check only smoke_all')
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.root, smoke=args.smoke), indent=2, allow_nan=False))
    except (OSError, ValueError) as exc:
        parser.error(f'Paper verification failed: {exc}')


if __name__ == '__main__':
    main()
