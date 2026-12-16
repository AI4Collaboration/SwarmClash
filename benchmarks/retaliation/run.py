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


def check_rows(route, jobs, rows, limit=RESPONSE_COUNT):
    """Validate every saved reply before sending anything. Only retain missing requests."""
    saved = {row['request']['sha256']: row for row in rows}
    if len(saved) != len(rows):
        raise ValueError('Duplicate response')
    batches = {}
    for i, (key, packet, request) in enumerate(jobs):
        row = saved.pop(key['sha256'], None)
        if row is not None:
            if row['request'] != key:
                raise ValueError('Request mismatch')
            stats, choice = row['response'], row['choice']
            free.check_response(route, stats['model'], stats['provider'], stats['cost'])
            if choice is not None and (stats['finish'] != 'stop' or _choice(choice, packet) != choice):
                raise ValueError('Malformed saved decision')
        elif i < limit:
            # Check the first response alone. Never merge two matched blocks on resume.
            batch = -1 if i == 0 else i // 4
            batches.setdefault(batch, []).append((key, {'menu': packet['menu']}, request))
        if i + 1 >= limit and not saved:
            break
    if saved:
        raise ValueError('Request mismatch')
    return batches.values()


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
    paths = {s: folder / f'seed-{s}' if seed is None else folder for s in seeds}
    plans = {s: read_plan(path) for s, path in paths.items() if path.exists()}
    complete = limit == total and len(plans) == len(paths) and all(
        (path / 'summary.json').is_file() and (path / 'pairs.json').is_file() for path in paths.values())
    route = plans[seeds[0]]['route'] if complete else free.quote(model, tag)
    if (route['model'] != model or route['tag'] != tag
            or any(plan != _config(route, s) for s, plan in plans.items())):
        raise ValueError('Route or plan changed; use a separate directory')
    if complete:
        return _verify_trial(folder, plans[seed])[0] if seed is not None else _verify_pair(paths, plans)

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
    meta, log = folder / 'plan.json', folder / 'decisions.jsonl'
    if not folder.exists():
        folder.mkdir(parents=True)
        meta.write_text(json.dumps(_config(route, seed), indent=2) + '\n')
    rows = read_rows(log) if log.exists() else []
    batches = check_rows(route, schedule(route, seed), rows, limit)
    print('Verified zero-price route:', route['model'], route['tag'], route['pricing'], flush=True)
    with log.open('a', encoding='utf-8') as stream, ThreadPoolExecutor(max_workers=4) as pool:
        for batch in batches:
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
    if len(rows) == RESPONSE_COUNT:
        (folder / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')
        (folder / 'pairs.json').write_text(json.dumps(pairs, indent=2) + '\n')
    return report


def _verify_trial(folder, meta):
    route, seed = meta['route'], meta['seed']
    rows = read_rows(folder / 'decisions.jsonl')
    if len(rows) != RESPONSE_COUNT:
        raise ValueError('Incomplete experiment')
    check_rows(route, schedule(route, seed), rows)
    report, pairs = summarize(rows, seed)
    if (report != json.loads((folder / 'summary.json').read_text())
            or pairs != json.loads((folder / 'pairs.json').read_text())):
        raise ValueError('Ledger replay differs from saved results')
    return report, pairs


def verify(folder):
    return _verify_trial(folder, read_plan(folder))[0]


def verify_pair(folder):
    seeds = probe.p.saved_seed_pair(folder) or probe.SEEDS
    paths = {s: folder / f'seed-{s}' for s in seeds}
    return _verify_pair(paths, {s: read_plan(path) for s, path in paths.items()})


def _verify_pair(paths, plans):
    reference = next(iter(plans.values()))
    if any(plan != dict(reference, seed=s) for s, plan in plans.items()):
        raise ValueError('Expected matching routes and opposite seed priorities')
    reports, by_seed = {}, []
    for seed, path in paths.items():
        reports[seed], pairs = _verify_trial(path, plans[seed])
        by_seed.append(pairs)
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
