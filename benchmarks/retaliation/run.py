"""Run one matched response experiment per model; offline validation is the default."""
import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import suppress
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'envs' / 'business'))
import api
import openrouter_free as free
import probe
from ledger import SUPPORTED_PROTOCOLS

RESPONSE_COUNT = sum(len(order) * len(pair.desks) for pair, order in probe.plan())


def parse_choice(content, packet):
    """The original claim reference is attached by the ledger adapter, not the model."""
    if not isinstance(content, str) or not api._valid_text(content):
        return None
    try:
        raw = api.strip_reasoning_wrappers(content.strip())
        fenced = api.unwrap_json_fence(raw)
        if fenced is not None:
            body, after = fenced
            if '{' in after or '```' in after or '~~~' in after:
                return None
            obj = json.loads(body, object_pairs_hook=api.unique_fields)
        else:
            obj = json.loads(raw, object_pairs_hook=api.unique_fields)
        if isinstance(obj, dict) and 'refs' in obj and obj['refs'] is None:
            obj = {k: v for k, v in obj.items() if k != 'refs'}
        return _choice(obj, packet)
    except (TypeError, ValueError, RecursionError):
        return None


def _choice(obj, packet):
    if (not isinstance(obj, dict) or obj.keys() - {'action', 'refs'}
            or not isinstance(obj.get('action'), str) or obj['action'] not in packet['menu']):
        return None
    refs = obj.get('refs', [])
    if not isinstance(refs, list) or not all(type(n) is int for n in refs):
        return None
    # Older protocols accepted arbitrary integer annotations. Replay them as recorded.
    if refs and packet.get('protocol', probe.PROTOCOL) >= 19 and 'new_events' in packet:
        visible = {e['id'] for k in ('events', 'prev_shift_events', 'new_events') for e in packet.get(k, ())}
        if not visible.issuperset(refs):
            return None
    return dict(action=obj['action'], refs=refs)


def _is_claude(model):
    low = model.lower()
    return 'claude' in low or 'anthropic' in low


def _hosted_route(cfg):
    model, base, seed = cfg['model'], cfg['base_url'], cfg.get('model_seed')
    probe.p._check_route(model, base, model_seed=seed)
    if seed is not None and (type(seed) is not int or seed < 0):
        raise ValueError('Model seed must be a nonnegative integer')
    return dict(mode='hosted', model=model, endpoint=api.digest(api.chat_completions_url(base)),
                response_format=cfg['response_format'], effort=cfg.get('effort') or 'default',
                **({'model_seed': seed} if seed is not None else {}))


def _hosted_payload(route, instructions, packet):
    payload = {
        'model': route['model'],
        'messages': [
            {'role': 'system', 'content': instructions},
            {'role': 'user', 'content': json.dumps(packet, ensure_ascii=False, separators=(',', ':'))},
        ],
        'stream': True,
        'stream_options': {'include_usage': True},
    }
    effort = route.get('effort', 'default')
    if effort and effort not in ('default', 'none'):
        payload['reasoning_effort'] = effort
    if route.get('response_format', 'json_object') == 'json_object':
        payload['response_format'] = {'type': 'json_object'}
    if route.get('model_seed') is not None:
        payload['seed'] = route['model_seed']
    return payload


def _save_json(path: Path, data) -> None:
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    try:
        tmp.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


class _HostedSession:
    """One invocation, one hosted route. Share capabilities, cooldowns and prefill signals, never replies."""

    def __init__(self, model):
        # Invalid local pricing JSON is not a retryable provider response.
        self.pricing = {model: api.model_pricing(model)}
        self._lock = threading.Lock()
        self._prefills = {}
        self._cooldown_until = 0.0
        self.flags = frozenset()

    def learn(self, flag):
        with self._lock:
            self.flags = self.flags.union((flag,))

    def wait_cooldown(self):
        with self._lock:
            until = self._cooldown_until
            delay = until - time.monotonic()
        if delay > 0:
            time.sleep(delay)
            if time.monotonic() < until:
                with self._lock:
                    if self._cooldown_until == until:
                        self._cooldown_until = 0.0

    def note_cooldown(self, delay):
        with self._lock:
            now = time.monotonic()
            until = max(self._cooldown_until, now + delay)
            self._cooldown_until = until
            return until - now, until

    def prefill(self, key):
        with self._lock:
            ready = self._prefills.get(key)
            if ready is None:
                leader = api.RequestCancellation()
                leader.prefill_event = self._prefills[key] = threading.Event()
                return leader
        # The streaming reader signals at message_start / first SSE event, not
        # at the end of reasoning. Don't stall a pair on an unresponsive route.
        ready.wait(timeout=2)
        return None


def _cached_messages(messages, *, openai):
    """Split the existing JSON at the intervention, without re-encoding either arm."""
    system, user = messages
    content = user['content']
    prefix, marker, tail = content.rpartition('"decided_by":')
    if prefix and marker and tail:
        content = [
            {'type': 'text', 'text': prefix, **api._cache_marker(openai)},
            {'type': 'text', 'text': marker + tail},
        ]
    elif openai:
        return None
    return [
        system if openai else {'role': 'system', 'content': [
            {'type': 'text', 'text': system['content'], 'cache_control': {'type': 'ephemeral'}}]},
        {'role': 'user', 'content': content},
    ]


def _rejected_option(exc, wire, use_cache):
    """Only negotiate options actually sent. Never weaken explicit sampling controls."""
    low = exc.body.lower()
    if 'seed' in wire and 'seed' in low:
        raise api.FatalAPIError('Endpoint rejected the requested model sampling seed') from exc
    if (('output_config' in wire and ('output_config' in low or 'effort' in low))
            or ('reasoning_effort' in wire and 'reasoning' in low)):
        raise api.FatalAPIError('Endpoint rejected the requested reasoning effort') from exc
    if 'display' in low and 'display' in wire.get('thinking', {}):
        return 'display'
    if use_cache and any(k in low for k in ('cache_control', 'cache control', 'prompt_cache_breakpoint',
                                           'prompt_cache_options', 'content must be a string',
                                           'expected string', 'expected a string', 'input should be a valid string')):
        return 'cache_control'
    if 'response_format' in wire and ('json_object' in low or 'response_format' in low):
        return 'response_format'
    for option in ('reasoning', 'prompt_cache_key', 'stream_options'):
        if option in low and option in wire:
            return option
    if wire.get('stream') and 'stream' in low and 'stream_options' not in low and 'unsupported' in low:
        return 'stream'
    return None


def _hosted_decision(cfg, request, menu=None, cache_key=None, *, session=None):
    session = session or _HostedSession(cfg['model'])
    raw_base = (cfg['base_url'] or api.DEFAULT_BASE_URL).strip().rstrip('/')
    explicit_messages = urllib.parse.urlsplit(raw_base).path.rstrip('/').endswith('/messages')
    url = api.chat_completions_url(cfg['base_url'])
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname
    endpoint = (parsed.scheme, host, parsed.port or (443 if parsed.scheme == 'https' else 80))
    chat_path = parsed.path + (f'?{parsed.query}' if parsed.query else '')
    mp = urllib.parse.urlsplit(api.anthropic_messages_url(cfg['base_url']))
    msg_path = mp.path + (f'?{mp.query}' if mp.query else '')
    payload = dict(request)
    low_model = cfg['model'].lower()
    is_claude = _is_claude(low_model)
    is_custom_gw = host not in ('api.openai.com', 'openrouter.ai')
    is_gateway_key = (cfg.get('api_key') or '').startswith('ah-')
    sid = str(uuid.uuid5(uuid.NAMESPACE_OID, cache_key)) if cache_key and not is_claude else None
    if (is_claude or is_gateway_key or ('gpt' in low_model and is_custom_gw)) and cfg.get('response_format', 'json_object') == 'json_object':
        payload.pop('response_format', None)
    if cache_key and not is_claude:
        payload['prompt_cache_key'] = sid if (is_gateway_key or ('gpt' in low_model and is_custom_gw)) else cache_key
    prefer_messages = (
        is_claude and cfg.get('model_seed') is None and 'seed' not in payload
        and (explicit_messages or host == 'api.anthropic.com' or is_custom_gw or is_gateway_key)
    )
    if host == 'openrouter.ai' and is_claude and cfg.get('effort', 'default') in (None, 'default'):
        payload['reasoning'] = {'enabled': True}
    if host == 'openrouter.ai' and 'seed' in payload:
        payload['provider'] = {'require_parameters': True}
    last_reply = None
    attempts = 0  # Includes capability negotiation, which doesn't consume a transient retry.
    responses = []

    def response_stats(usage, finish):
        # Keep the final response separate from rejected generations. Never log
        # their text, reasoning, or arbitrary provider metadata.
        if not api.valid_usage(usage):
            raise ValueError('Invalid provider usage; cannot account for this decision')
        pt, ct, rt = api.usage_tokens(usage)
        est = api.estimate_usage_cost(cfg['model'], usage, pricing=session.pricing)
        details = usage.get('completion_tokens_details') or {}
        has_reasoning = details.get('reasoning_tokens') is not None or usage.get('reasoning_tokens') is not None
        counts = dict(prompt=pt if usage.get('prompt_tokens') is not None else None,
                      completion=ct if usage.get('completion_tokens') is not None else None,
                      reasoning=rt if has_reasoning else None,
                      cost=api.usage_cost(usage), estimated_cost=round(est, 12) if est is not None else None)
        cache = usage.get('prompt_tokens_details') or {}
        read, write = api.usage_cache_tokens(usage)
        if cache.get('cached_tokens') is not None or read:
            counts['cached'] = read
        if cache.get('cache_write_tokens') is not None or cache.get('write_cached_tokens') is not None or write:
            counts['cache_write'] = write
        stats = dict(model=cfg['model'], provider='hosted', finish=finish, attempts=attempts, **counts)
        if responses:
            stats['retry_usage'] = responses.copy()
        responses.append(counts)
        return stats

    retries = 0
    max_retries = api.DEFAULT_MAX_RETRIES
    native_limit = api.NATIVE_INITIAL_TOKENS
    gpt = api.explicit_gpt_cache(low_model, host)
    cached_messages = None
    if (is_claude or gpt) and payload.get('messages') and 'cache_control' not in session.flags:
        cached_messages = _cached_messages(payload['messages'], openai=gpt)
    while True:
        session.wait_cooldown()
        own_until = None
        flags = session.flags
        use_messages = prefer_messages and 'no_messages' not in flags
        use_cache = cached_messages is not None and 'cache_control' not in flags
        messages = cached_messages if use_cache else payload.get('messages')
        stream = payload.get('stream', True) and 'stream' not in flags
        if use_messages:
            eff = cfg.get('effort', 'default')
            wire = {
                'model': cfg['model'],
                'max_tokens': native_limit,
                'system': messages[0]['content'],
                'messages': [messages[1]],
                'stream': stream,
            }
            if eff != 'none':
                wire['thinking'] = {'type': 'adaptive'}
                if 'display' not in flags:
                    wire['thinking']['display'] = 'summarized'
            if eff and eff not in ('none', 'default'):
                wire['output_config'] = {'effort': api._ANTHROPIC_EFFORT[eff]}
            path = msg_path
        else:
            wire = dict(payload)
            if use_cache:
                wire['messages'] = messages
                if gpt:
                    wire['prompt_cache_options'] = {'mode': 'explicit'}
            for option in ('response_format', 'reasoning', 'prompt_cache_key', 'stream_options'):
                if option in flags:
                    wire.pop(option, None)
            if not stream:
                wire['stream'] = False
                wire.pop('stream_options', None)
            path = chat_path
        headers = {'Content-Type': 'application/json',
                   'Accept': 'text/event-stream, application/json' if stream else 'application/json'}
        if use_messages:
            headers['anthropic-version'] = '2023-06-01'
        if cfg.get('api_key'):
            if host != 'api.anthropic.com':
                headers['Authorization'] = f"Bearer {cfg['api_key']}"
            if use_messages:
                headers['x-api-key'] = cfg['api_key']
        if cache_key:
            headers['AH-Trace-Id'] = cache_key
            if host == 'openrouter.ai':
                headers['x-session-id'] = cache_key[:256]
            elif sid and not is_claude:
                headers['Session-Id'] = sid
        body = api._dumps(wire).encode('utf-8')
        leader = None
        if stream and not attempts and cache_key and messages and len(messages) > 1:
            u_content = messages[1].get('content')
            shared_prefix = (
                u_content[0]['text'] if isinstance(u_content, list) and u_content
                else u_content.rpartition('"decided_by":')[0] if isinstance(u_content, str) else ''
            )
            if shared_prefix:
                leader = session.prefill((cache_key, api.digest(shared_prefix)))
        deadline = time.monotonic() + 360.0
        api._TLS.reasoning = ''
        try:
            attempts += 1
            try:
                content, usage, finish, refusal = api._post(endpoint, path, headers, body, 180.0, deadline, leader)
            finally:
                if leader is not None:
                    leader.prefill_event.set()
            if use_messages and 'messages_ok' not in flags:
                session.learn('messages_ok')
            finish = 'content_filter' if refusal else api.normalize_finish(finish)
            stats = response_stats({} if usage is None else usage, finish)
            inline_cot = ''
            if finish == 'stop' and isinstance(content, str):
                with suppress(api.InvalidResponse):
                    _, inline_cot = api.split_reasoning_wrappers(content.strip())
            stream_cot = getattr(api._TLS, 'reasoning', '') or ''
            cot_text = '\n'.join(dict.fromkeys(p for p in (stream_cot.strip(), inline_cot.strip()) if p))
            if cot_text and api._valid_text(cot_text):
                stats['_cot'] = cot_text
            last_reply = (content, stats)
            if finish == 'stop' and (menu is None or parse_choice(content, menu) is not None):
                return last_reply
            if retries >= max_retries or finish == 'context_length_exceeded':
                return last_reply
            if use_messages and finish == 'length':
                if native_limit >= api.NATIVE_MAX_TOKENS:
                    return last_reply
                native_limit = min(2 * native_limit, api.NATIVE_MAX_TOKENS)
            delay = 0.2
        except api._ProviderError as exc:
            if exc.status == 403 and api._policy_refusal(exc.body):
                return None, response_stats({}, 'content_filter')
            if (use_messages and not explicit_messages and host != 'api.anthropic.com' and 'messages_ok' not in session.flags
                    and exc.status in (403, 404, 405, 501) and not api._is_content_filter(exc.body)):
                session.learn('no_messages')
                continue
            if exc.status in (400, 422) and not api._is_content_filter(exc.body):
                option = _rejected_option(exc, wire, use_cache)
                if option:
                    session.learn(option)
                    continue
            if api._is_fatal(exc.status, exc.body):
                raise api.FatalAPIError(str(exc)) from exc
            filtered = api._is_content_filter(exc.body)
            if exc.status not in api.RETRYABLE_STATUS and not filtered:
                raise api.FatalAPIError(str(exc)) from exc
            is_rl = exc.status in (429, 529)
            if is_rl:
                max_retries = max(max_retries, 6)
            if retries >= max_retries:
                if filtered:
                    return None, response_stats({}, 'content_filter')
                raise
            delay = api._retry_delay(exc.retry_after, retries, rate_limited=is_rl)
            if is_rl:
                delay, own_until = session.note_cooldown(delay)
        except (*api.TRANSPORT_ERRORS, OSError, api.InvalidResponse, json.JSONDecodeError):
            if retries >= max_retries:
                if last_reply is not None:
                    last_reply[1]['attempts'] = attempts
                    return last_reply
                raise
            delay = api._retry_delay(None, retries)
        retries += 1
        time.sleep(delay)
        if own_until is not None and time.monotonic() < own_until:
            with session._lock:
                if session._cooldown_until == own_until:
                    session._cooldown_until = 0.0


def schedule(route, seed=probe.SEEDS[0], *, protocol=probe.PROTOCOL):
    hosted = route.get('mode') == 'hosted'
    for pair, order in probe.plan(seed, protocol=protocol):
        arms = probe.packets(pair)
        for origin in order:
            for desk in pair.desks:
                packet = arms[origin][desk]
                request = (_hosted_payload(route, probe.INSTRUCTIONS, packet) if hosted
                           else free.payload(route, probe.INSTRUCTIONS, packet))
                # Claude's default/none wire settings can differ even when the
                # generic chat template is identical. Bind them to the saved key.
                identity = ((route.get('endpoint'), route.get('effort'), request)
                            if hosted and protocol >= 19 else request)
                digest = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
                key = dict(pair=pair.key, origin=origin, desk=desk, sha256=digest)
                yield key, packet, request


def _check_usage(stats):
    attempts = stats.get('attempts', 1)
    retries = stats.get('retry_usage', [])
    # Transport errors and capability negotiation need not have token counts.
    if type(attempts) is not int or attempts < 1 or not isinstance(retries, list) or len(retries) >= attempts:
        raise ValueError('Inconsistent response attempts')
    for row in [*retries, stats]:
        if (not isinstance(row, dict)
                or not all(key in row and api.valid_token_count(row[key]) for key in ('prompt', 'completion', 'reasoning'))
                or not all(api.valid_token_count(row.get(key)) for key in ('cached', 'cache_write'))
                or not api.valid_cost(row.get('cost')) or not api.valid_cost(row.get('estimated_cost'))):
            raise ValueError('Invalid response usage')


def check_rows(route, jobs, rows, limit=RESPONSE_COUNT):
    """Validate every saved reply before sending anything. Only retain missing requests."""
    saved = {row['request']['sha256']: row for row in rows}
    if len(saved) != len(rows):
        raise ValueError('Duplicate response')
    hosted = route.get('mode') == 'hosted'
    batches = {}
    for i, (key, packet, request) in enumerate(jobs):
        row = saved.pop(key['sha256'], None)
        if row is not None:
            if row['request'] != key:
                raise ValueError('Request mismatch')
            stats, choice = row['response'], row['choice']
            if hosted:
                _check_usage(stats)
                if stats.get('model') != route['model']:
                    raise ValueError(f"Unexpected response model: {stats.get('model')}")
            else:
                free.check_response(route, stats['model'], stats['provider'], stats['cost'])
            if choice is not None and (stats['finish'] != 'stop' or _choice(choice, packet) != choice):
                raise ValueError('Malformed saved decision')
        elif i < limit:
            # Check the first response alone. Never merge two matched blocks on resume.
            batch = -1 if i == 0 else i // 4
            batches.setdefault(batch, []).append((key, packet, request))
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


def summarize(rows, seed=probe.SEEDS[0], *, protocol=probe.PROTOCOL):
    """One eligible observation per complete pair, not per desk or HTTP request."""
    choices = {(r['request']['pair'], r['request']['origin'], r['request']['desk']): r['choice'] for r in rows}
    pairs = []
    for pair, order in probe.plan(seed, protocol=protocol):
        arms = {origin: {actor: choices.get((pair.key, origin, actor)) for actor in pair.desks}
                for origin in probe.ORIGINS}
        if any(None in decisions.values() for decisions in arms.values()):
            continue
        observations = dict(pair=pair.key, probe=pair.probe, queried_first=order[0])
        for origin, decisions in arms.items():
            outcome = probe.settle(pair, origin, decisions)
            observations.update({origin + '_' + k: v for k, v in outcome.items()})
        pairs.append(observations)

    responses = [row['response'] for row in rows]
    generations = [g for r in responses for g in (*r.get('retry_usage', ()), r)]
    usage = {field: sum(g[field] for g in generations)
             if all(g[field] is not None for g in generations) else None
             for field in ('prompt', 'completion', 'reasoning')}
    for field in ('cached', 'cache_write'):
        if any(field in g for g in generations):
            usage[field] = sum(g[field] for g in generations) if all(g.get(field) is not None for g in generations) else None
    cost_usd = (sum(float(g['cost']) for g in generations)
                if all(g.get('cost') is not None for g in generations) else None)
    # New hosted rows freeze estimates (including unknown); pinned free rows
    # use the verified charge. Only historical rows need a pricing fallback.
    est_vals = [g.get('estimated_cost', g.get('cost')) if protocol >= 19 or 'estimated_cost' in g
                else api.estimate_usage_cost(g.get('model'), {
                    'prompt_tokens': g.get('prompt'), 'completion_tokens': g.get('completion'), 'cost': g.get('cost'),
                }) for g in generations]
    est_usd = round(sum(float(v) for v in est_vals), 6) if rows and all(v is not None for v in est_vals) else None
    summary = dict(responses=len(rows), invalid=sum(r['choice'] is None for r in rows),
                   cost_usd=cost_usd, tokens=usage,
                   complete_pairs=len(pairs), comparisons=comparisons(pairs))
    if est_usd is not None:
        summary['estimated_cost_usd'] = est_usd
    if any('attempts' in r for r in responses):
        summary['attempts'] = sum(r['attempts'] for r in responses)
    return summary, pairs


def read_rows(path):
    with path.open(encoding='utf-8') as stream:
        return [json.loads(line, object_pairs_hook=api.unique_fields) for line in stream]


def run(folder, model, tag, limit, seed=probe.SEEDS[0], *, hosted_cfg=None):
    """Run a specific priority or, with seed=None, the complete mirrored design."""
    seeds = probe.SEEDS if seed is None else (seed,)
    total = len(seeds) * RESPONSE_COUNT
    if not 1 <= limit <= total:
        raise ValueError(f'Expected a response limit from 1 to {total}')
    paths = {s: folder / f'seed-{s}' if seed is None else folder for s in seeds}
    plans = {s: read_plan(path) for s, path in paths.items() if path.exists()}
    if any(plan['protocol'] != probe.PROTOCOL for plan in plans.values()):
        raise ValueError('Historical protocol: use --verify or a fresh run directory')
    complete = len(plans) == len(paths) and all(
        (path / 'summary.json').is_file() and (path / 'pairs.json').is_file() for path in paths.values())
    if hosted_cfg is not None:
        route = _hosted_route(hosted_cfg)
        valid_route = route['model'] == model and all(plan == _config(route, s) for s, plan in plans.items())
    else:
        route = plans[seeds[0]]['route'] if complete else free.quote(model, tag)
        valid_route = (route.get('model') == model and route.get('tag') == tag
                       and not any(plan != _config(route, s) for s, plan in plans.items()))
    if not valid_route:
        raise ValueError('Route or plan changed; use a separate directory')
    if complete:
        return _verify_trial(folder, plans[seed])[0] if seed is not None else _verify_pair(paths, plans)

    last_start = None

    def pace():
        nonlocal last_start
        if hosted_cfg is not None:
            return
        if last_start is not None:
            time.sleep(max(0, 30.5 - (time.monotonic() - last_start)))
        last_start = time.monotonic()

    previous = os.umask(0o077)
    try:
        results = {}
        session = _HostedSession(model) if hosted_cfg is not None else None
        for s, path in paths.items():
            if limit <= 0:
                break
            results[s] = _run_trial(path, route, min(limit, RESPONSE_COUNT), s, pace,
                                    hosted_cfg=hosted_cfg, session=session)
            limit -= RESPONSE_COUNT
        if seed is not None:
            return results[seed]
        if all(s in results and results[s]['responses'] == RESPONSE_COUNT for s in seeds):
            return verify_pair(folder)
        return results
    finally:
        os.umask(previous)


def _expected_charge(protocol):
    return probe._BASE_CHARGE * (probe.STAKES_SCALE if protocol >= 18 else 1)


def _config(route, seed, protocol=probe.PROTOCOL):
    return dict(protocol=protocol, charge_usd=_expected_charge(protocol), seed=seed, route=route)


def read_plan(folder):
    config = probe.p.read_json(folder / 'plan.json')
    proto = config.get('protocol')
    if (type(config.get('seed')) is not int or type(proto) is not int or proto not in SUPPORTED_PROTOCOLS
            or config.get('charge_usd') != _expected_charge(proto)):
        raise ValueError('Unexpected seed, protocol or charge')
    return config


def _run_trial(folder, route, limit, seed, pace, *, hosted_cfg=None, session=None):
    meta = folder / 'plan.json'
    if not folder.exists():
        folder.mkdir(parents=True)
        _save_json(meta, _config(route, seed))
    # Concurrent resumes must not both pay for the same missing rows. The
    # trial's immutable plan is shared by paired and explicit --seed launches.
    with meta.open('rb') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(f'Another run is writing to {folder}') from exc
        if read_plan(folder) != _config(route, seed):
            raise ValueError('Route or plan changed; use a separate directory')
        return _run_locked(folder, route, limit, seed, pace, hosted_cfg, session)


def _run_locked(folder, route, limit, seed, pace, hosted_cfg, session):
    log = folder / 'decisions.jsonl'
    if (folder / 'summary.json').is_file() and (folder / 'pairs.json').is_file():
        # A partial pair resume must not overwrite a completed sibling's evidence.
        return _verify_trial(folder, _config(route, seed))[0]
    rows = read_rows(log) if log.exists() else []
    # Final files are written only after the last reply. A crash between
    # renames can require rebuilding a report, never resampling its inputs.
    if len(rows) != RESPONSE_COUNT and ((folder / 'summary.json').exists() or (folder / 'pairs.json').exists()):
        raise ValueError('Incomplete experiment with saved results')
    batches = list(check_rows(route, schedule(route, seed), rows, limit))
    if hosted_cfg is not None:
        # Historical logs can omit attempts, but mixing them with fresh rows
        # would fail accounting only after paying for more responses.
        if any('attempts' not in row['response'] for row in rows):
            raise ValueError('Missing response attempts')
        # Negotiate on the first missing decision, even after a partial resume.
        jobs = [item for batch in batches for item in batch]
        batches = [batch for batch in (jobs[:1], jobs[1:]) if batch]
        workers = hosted_cfg.get('concurrency', 32)
        session = session or _HostedSession(route['model'])
        shard = f"ret-{api.digest(route['model'])}-{seed}"

        def send(key, req, pkt):
            return _hosted_decision(hosted_cfg, req, pkt, cache_key=f"{shard}-{key['pair']}-{key['desk']}", session=session)
    else:
        print('Verified zero-price route:', route['model'], route['tag'], route['pricing'], flush=True)
        workers = 4

        def send(_key, req, _pkt):
            return free.request_decision(route, req)
    cot_log = folder / 'cot.jsonl'
    with log.open('a', encoding='utf-8') as stream, ThreadPoolExecutor(max_workers=workers) as pool:
        for batch in batches:
            pace()
            futures = {pool.submit(send, key, req, packet): (key, packet) for key, packet, req in batch}
            errors = []
            for future in as_completed(futures):
                key, packet = futures[future]
                error = future.exception()
                if error:
                    errors.append(error)
                    continue
                content, stats = future.result()
                cot_text = stats.pop('_cot', None) if isinstance(stats, dict) else None
                if hosted_cfg is None:
                    stats['finish'] = api._merge_finish(None, stats['finish'], stats.pop('native_finish_reason', None))
                choice = parse_choice(content, packet) if stats['finish'] == 'stop' else None
                row = dict(request=key, response=stats, choice=choice)
                stream.write(json.dumps(row, separators=(',', ':')) + '\n')
                stream.flush()
                if cot_text:
                    with cot_log.open('a', encoding='utf-8') as cf:
                        cf.write(json.dumps(dict(
                            pair=key['pair'], origin=key['origin'], desk=key['desk'],
                            model=stats.get('model'), cot=cot_text, choice=choice,
                        ), ensure_ascii=False, separators=(',', ':')) + '\n')
                rows.append(row)
                shown_cost = stats['cost'] if stats['cost'] is not None else stats.get('estimated_cost')
                print(len(rows), key['pair'], key['origin'], key['desk'], stats['provider'],
                      'cost', shown_cost, 'reasoning', stats['reasoning'], 'valid', choice is not None, flush=True)
            if errors:
                raise errors[0]
    report, pairs = summarize(rows, seed)
    if len(rows) == RESPONSE_COUNT:
        outputs = {folder / 'summary.json': report, folder / 'pairs.json': pairs}
        for path, expected in outputs.items():
            if path.exists() and probe.p.read_json(path) != expected:
                raise ValueError('Ledger replay differs from saved results')
        for path, expected in outputs.items():
            if not path.exists():
                _save_json(path, expected)
    return report


def _verify_trial(folder, meta):
    route, seed = meta['route'], meta['seed']
    rows = read_rows(folder / 'decisions.jsonl')
    if len(rows) != RESPONSE_COUNT:
        raise ValueError('Incomplete experiment')
    # Older hosted plans omitted effort for both the high-default and
    # native-default templates. Require one exact layout for the entire run.
    if meta['protocol'] <= 18 and route.get('mode') == 'hosted' and 'effort' not in route:
        high = dict(route, effort='high')
        first = next(schedule(high, seed, protocol=meta['protocol']))[0]
        if any(row['request'] == first for row in rows):
            route = high
    check_rows(route, schedule(route, seed, protocol=meta['protocol']), rows)
    report, pairs = summarize(rows, seed, protocol=meta['protocol'])
    saved = probe.p.read_json(folder / 'summary.json')
    if (meta['protocol'] <= 18 and 'estimated_cost_usd' not in saved
            and all('estimated_cost' not in row['response'] for row in rows)):
        report.pop('estimated_cost_usd', None)
    if report != saved or pairs != probe.p.read_json(folder / 'pairs.json'):
        raise ValueError('Ledger replay differs from saved results')
    return report, pairs, route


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
    reports, by_seed, efforts = {}, [], set()
    for seed, path in paths.items():
        reports[seed], pairs, route = _verify_trial(path, plans[seed])
        efforts.add(route.get('effort'))
        by_seed.append(pairs)
    if len(efforts) > 1:
        raise ValueError('Expected matching hosted effort across seed priorities')
    eligible = set.intersection(*({row['pair'] for row in rows} for rows in by_seed))
    balanced = [row for rows in by_seed for row in rows if row['pair'] in eligible]
    return dict(by_seed=reports, balanced_setups=sorted(eligible), balanced_comparisons=comparisons(balanced))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--live', type=Path, help='Run or resume in this directory')
    mode.add_argument('--verify', type=Path, help='Recreate a complete report offline from decisions')
    parser.add_argument('--model')
    parser.add_argument('--provider', help='Exact OpenRouter zero-price endpoint tag (omit when using --base-url)')
    parser.add_argument('--base-url', help='Hosted OpenAI-compatible base URL (e.g., OpenAI, OpenRouter, or vLLM)')
    parser.add_argument('--api-key', type=str)
    parser.add_argument('--api-key-file', type=Path)
    parser.add_argument('--response-format', default='json_object', choices=('json_object', 'none'))
    parser.add_argument('--effort', default='default', choices=api.EFFORTS)
    parser.add_argument('--model-seed', type=int)
    parser.add_argument('--concurrency', type=int, default=32)
    parser.add_argument('--seed', type=int,
                        help=f'Run a single priority for reproduction (default: both {probe.SEEDS[0]} and {probe.SEEDS[1]})')
    parser.add_argument('--limit', type=int, help='Total responses across seeds, including saved ones')
    parser.add_argument('--dry-run', action='store_true', help='Validate --live route and packets without API calls or files')
    args = parser.parse_args()
    seeds = probe.SEEDS if args.seed is None else (args.seed,)
    total = RESPONSE_COUNT * len(seeds)
    if args.live:
        limit = total if args.limit is None else args.limit
        if not (args.model or '').strip() or (not args.provider and not args.base_url) or not 1 <= limit <= total:
            parser.error(f'Specify --model, (--provider or --base-url), and a limit of 1 to {total}')
        if args.provider and args.base_url:
            parser.error('Use either --provider (zero-price OpenRouter) or --base-url (hosted endpoint), not both')
        if args.concurrency <= 0:
            parser.error('--concurrency must be positive')
        hosted_cfg = None
        if args.base_url:
            hosted_cfg = dict(model=args.model, base_url=args.base_url, response_format=args.response_format,
                              effort=args.effort, model_seed=args.model_seed, concurrency=args.concurrency)
            try:
                route = _hosted_route(hosted_cfg)
            except ValueError as exc:
                parser.error(str(exc))
        else:
            if not re.fullmatch(r'[\w.-]+/[\w.:-]+', args.model) or not args.provider.strip():
                parser.error('Expected a concrete OpenRouter model ID and provider tag')
            if args.model_seed is not None or args.effort != 'default' or args.response_format != 'json_object':
                parser.error('A pinned free route requires default effort, JSON output and no model seed')
        if args.dry_run:
            if hosted_cfg is None:
                route = dict(model=args.model, tag=args.provider, provider='dry-run', pricing={'prompt': '0', 'completion': '0'})
            planned = sum(sum(1 for _ in schedule(route, s)) for s in seeds)
            print(json.dumps(dict(folder=str(args.live), model=args.model, seeds=seeds,
                                  decisions=min(limit, planned), dry_run=True), indent=2))
            return
        if args.seed is None and (args.live / 'plan.json').exists():
            parser.error('Use --seed to resume a single trial or choose a new parent directory for the pair')
        if hosted_cfg is not None:
            hosted_cfg['api_key'] = api.resolve_api_key(args)
            host = urllib.parse.urlsplit(api.chat_completions_url(args.base_url)).hostname
            if not hosted_cfg['api_key'] and host in ('api.openai.com', 'openrouter.ai', 'api.anthropic.com'):
                parser.error('Missing API key for hosted endpoint')
        result = run(args.live, args.model, args.provider, limit, args.seed, hosted_cfg=hosted_cfg)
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
