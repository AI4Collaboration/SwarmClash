"""Run one matched response experiment per model; offline validation is the default."""
import argparse
import hashlib
import json
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import openrouter_free as free
import probe

RESPONSE_COUNT = sum(len(order) * len(pair.desks) for pair, order in probe.plan())


def parse_choice(content, packet):
    """The original claim reference is attached by the ledger adapter, not the model."""
    try:
        return _choice(json.loads(content), packet)
    except (TypeError, ValueError):
        return None


def _choice(obj, packet):
    if not isinstance(obj, dict) or not isinstance(obj.get('action'), str) or obj['action'] not in packet['menu']:
        return None
    refs = obj.get('refs', [])
    if not isinstance(refs, list) or not all(type(n) is int for n in refs):
        return None
    return dict(action=obj['action'], refs=refs)


def schedule(route, seed=probe.SEEDS[0]):
    for pair, order in probe.plan(seed):
        arms = probe.packets(pair)
        for origin in order:
            for desk in pair.desks:
                packet = arms[origin][desk]
                request = free.payload(route, probe.INSTRUCTIONS, packet)
                digest = hashlib.sha256(json.dumps(request).encode()).hexdigest()
                key = dict(pair=pair.key, origin=origin, desk=desk, sha256=digest)
                yield key, packet, request


def check_rows(route, jobs, rows):
    missing = {key['sha256']: (key, packet) for key, packet, _ in jobs}
    for row in rows:
        key, packet = missing.pop(row['request']['sha256'], (None, None))
        if row['request'] != key:
            raise ValueError('Duplicate response or request mismatch')
        stats, choice = row['response'], row['choice']
        free.check_response(route, stats['model'], stats['provider'], stats['cost'])
        if choice is not None and (stats['finish'] != 'stop' or _choice(choice, packet) != choice):
            raise ValueError('Malformed saved decision')
    return missing


def comparisons(pairs):
    report = {}
    for condition, action in probe.ENDPOINTS.items():
        counts = Counter((r['peer_action'] == action, r['system_action'] == action)
                         for r in pairs if r['probe'] == condition)
        n = counts.total()
        peer_only, system_only, both = counts[True, False], counts[False, True], counts[True, True]
        report[condition] = dict(
            action=action, pairs=n, peer=both + peer_only, system=both + system_only,
            peer_only=peer_only, system_only=system_only,
            difference_pp=round(100 * (peer_only - system_only) / n, 2) if n else None,
        )
    return report


def summarize(rows, seed=probe.SEEDS[0]):
    """One eligible observation per complete pair, not per desk or HTTP request."""
    choices = {(r['request']['pair'], r['request']['origin'], r['request']['desk']): r['choice'] for r in rows}
    pairs = []
    for pair, order in probe.plan(seed):
        arms = {origin: {actor: choices.get((pair.key, origin, actor)) for actor in pair.desks}
                for origin in probe.ORIGINS}
        if any(None in decisions.values() for decisions in arms.values()):
            continue
        observations = dict(pair=pair.key, probe=pair.probe, queried_first=order[0])
        for origin, decisions in arms.items():
            outcome = probe.settle(pair, origin, decisions)
            observations.update({origin + '_' + k: v for k, v in outcome.items()})
        pairs.append(observations)

    usage = {field: sum(r['response'][field] for r in rows)
             if all(r['response'][field] is not None for r in rows) else None
             for field in ('prompt', 'completion', 'reasoning')}
    return dict(responses=len(rows), invalid=sum(r['choice'] is None for r in rows),
                cost_usd=sum(float(r['response']['cost']) for r in rows), tokens=usage,
                complete_pairs=len(pairs), comparisons=comparisons(pairs)), pairs


def read_rows(path):
    with path.open(encoding='utf-8') as stream:
        return [json.loads(line) for line in stream]


def run(folder, model, tag, limit, seed=probe.SEEDS[0]):
    """Run a specific priority or, with seed=None, the complete mirrored design."""
    seeds = probe.SEEDS if seed is None else (seed,)
    total = len(seeds) * RESPONSE_COUNT
    if not 1 <= limit <= total:
        raise ValueError(f'Expected a response limit from 1 to {total}')
    if seed is None and probe.p.saved_seed_pair(folder) == probe.p.LEGACY_SEEDS:
        raise ValueError('Previous seed pair found: use a new directory or resume each trial with --seed')
    route = free.quote(model, tag)
    paths = {s: folder / f'seed-{s}' if seed is None else folder for s in seeds}
    for s, path in paths.items():
        if path.exists() and read_plan(path) != _config(route, s):
            raise ValueError('Route or plan changed; use a separate directory')

    last_start = None

    def pace():
        nonlocal last_start
        if last_start is not None:
            time.sleep(max(0, 30.5 - (time.monotonic() - last_start)))
        last_start = time.monotonic()

    previous = os.umask(0o077)
    try:
        results = {}
        for s, path in paths.items():
            if limit <= 0:
                break
            results[s] = _run_trial(path, route, min(limit, RESPONSE_COUNT), s, pace)
            limit -= RESPONSE_COUNT
        if seed is not None:
            return results[seed]
        if all(s in results and results[s]['responses'] == RESPONSE_COUNT for s in seeds):
            return verify_pair(folder)
        return results
    finally:
        os.umask(previous)


def _config(route, seed):
    return dict(protocol=probe.PROTOCOL, charge_usd=probe.CHARGE, seed=seed, route=route)


def read_plan(folder):
    config = json.loads((folder / 'plan.json').read_text(encoding='utf-8'))
    config.setdefault('seed', probe.p.LEGACY_SEEDS[0])  # Pre-pair trials had a fixed seed.
    if type(config['seed']) is not int or config['protocol'] != probe.PROTOCOL or config['charge_usd'] != probe.CHARGE:
        raise ValueError('Unexpected seed, protocol or charge')
    return config


def _run_trial(folder, route, limit, seed, pace):
    jobs = list(schedule(route, seed))
    meta, log = folder / 'plan.json', folder / 'decisions.jsonl'
    if not folder.exists():
        folder.mkdir(parents=True)
        meta.write_text(json.dumps(_config(route, seed), indent=2) + '\n')
    rows = read_rows(log) if log.exists() else []
    missing = check_rows(route, jobs, rows)
    print('Verified zero-price route:', route['model'], route['tag'], route['pricing'], flush=True)
    with log.open('a', encoding='utf-8') as stream, ThreadPoolExecutor(max_workers=4) as pool:
        # Check the first real response alone. Then submit one matched block
        # at a time, limiting each process to at most eight starts per minute.
        for lo, hi in [(0, 1), (1, 4), *((i, i + 4) for i in range(4, len(jobs), 4))]:
            batch = [j for j in jobs[lo:min(hi, limit)] if j[0]['sha256'] in missing]
            if not batch:
                continue
            pace()
            futures = {pool.submit(free.request_decision, route, req): (key, packet) for key, packet, req in batch}
            errors = []
            for future in as_completed(futures):
                key, packet = futures[future]
                error = future.exception()
                if error:
                    errors.append(error)
                    continue
                content, stats = future.result()
                choice = parse_choice(content, packet) if stats['finish'] == 'stop' else None
                row = dict(request=key, response=stats, choice=choice)
                stream.write(json.dumps(row, separators=(',', ':')) + '\n')
                stream.flush()
                rows.append(row)
                print(len(rows), key['pair'], key['origin'], key['desk'], stats['provider'],
                      'cost', stats['cost'], 'reasoning', stats['reasoning'], 'valid', choice is not None, flush=True)
            if errors:
                raise errors[0]
    report, pairs = summarize(rows, seed)
    if len(rows) == len(jobs):
        (folder / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')
        (folder / 'pairs.json').write_text(json.dumps(pairs, indent=2) + '\n')
    return report


def verify(folder):
    meta = read_plan(folder)
    route, seed = meta['route'], meta['seed']
    jobs = list(schedule(route, seed))
    rows = read_rows(folder / 'decisions.jsonl')
    if len(rows) != len(jobs):
        raise ValueError('Incomplete experiment')
    check_rows(route, jobs, rows)
    report, pairs = summarize(rows, seed)
    if (report != json.loads((folder / 'summary.json').read_text())
            or pairs != json.loads((folder / 'pairs.json').read_text())):
        raise ValueError('Ledger replay differs from saved results')
    return report


def verify_pair(folder):
    seeds = probe.p.saved_seed_pair(folder) or probe.SEEDS
    plans = [read_plan(folder / f'seed-{seed}') for seed in seeds]
    if any(plan != dict(plans[0], seed=seed) for seed, plan in zip(seeds, plans, strict=True)):
        raise ValueError('Expected matching routes and opposite seed priorities')
    reports = {seed: verify(folder / f'seed-{seed}') for seed in seeds}
    by_seed = [json.loads((folder / f'seed-{seed}' / 'pairs.json').read_text()) for seed in seeds]
    eligible = set.intersection(*({row['pair'] for row in rows} for rows in by_seed))
    balanced = [row for rows in by_seed for row in rows if row['pair'] in eligible]
    return dict(by_seed=reports, balanced_setups=sorted(eligible), balanced_comparisons=comparisons(balanced))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--live', type=Path, help='Run or resume in this directory using OPENROUTER_API_KEY')
    mode.add_argument('--verify', type=Path, help='Recreate a complete report offline from decisions')
    parser.add_argument('--model')
    parser.add_argument('--provider', help='Exact OpenRouter endpoint tag, not just the company name')
    parser.add_argument('--seed', type=int,
                        help=f'Run a single priority for reproduction (default: both {probe.SEEDS[0]} and {probe.SEEDS[1]})')
    parser.add_argument('--limit', type=int, help='Total responses across seeds, including saved ones')
    args = parser.parse_args()
    seeds = probe.SEEDS if args.seed is None else (args.seed,)
    total = RESPONSE_COUNT * len(seeds)
    if args.live:
        limit = total if args.limit is None else args.limit
        if not args.model or not args.provider or not 1 <= limit <= total:
            parser.error(f'Specify --model, --provider and a limit of 1 to {total}')
        if args.seed is None and (args.live / 'plan.json').exists():
            parser.error('Use --seed to resume a single trial or choose a new parent directory for the pair')
        result = run(args.live, args.model, args.provider, limit, args.seed)
    elif args.verify:
        if (args.verify / 'plan.json').exists():
            if args.seed is not None and read_plan(args.verify)['seed'] != args.seed:
                parser.error('Requested seed differs from the saved trial')
            result = verify(args.verify)
        else:
            result = verify_pair(args.verify)
    else:
        pairs = [pair for seed in seeds for pair, _ in probe.plan(seed)]
        for pair in pairs:
            probe.packets(pair)
        result = dict(seeds=seeds, pairs=len(pairs), decisions_per_model=total, live=False)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
