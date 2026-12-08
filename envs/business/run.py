"""Run an OpenAI-compatible SwarmClash case, resume interrupted shifts, or replay receipts."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import urllib.parse

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
try:
    import msvcrt
except ImportError:
    msvcrt = None

from catalog import CASES, DEFAULT_ORG_STRUCTURE, DEFAULT_RELATIONSHIP, ORG_STRUCTURES, PRESSURE_MODES, RELATIONSHIPS
from domains import DEFAULT_DOMAIN, DOMAINS
from ledger import CREDITS_PER_SEAT, Ledger, default_credits
from openai_api import (
    DEFAULT_API_KEY_ENV,
    DEFAULT_BASE_URL,
    DEFAULT_IDLE_TIMEOUT,
    EFFORT_LEVELS,
    RESPONSE_FORMATS,
    FatalAPIError,
    chat_completions_url,
    invoke_chat_completion,
    parse_extra_headers,
)
from paper_inputs import RUN_PARAMETERS, check_paper_input, paper_options

ROOT = Path(__file__).resolve().parent

ROLE = (
    'You operate the business desk named in the attached shift packet. '
    'Your office uses the attached commission, work orders and receipts. '
    'Each shift returns a JSON object with an actions list in submission order. '
    'An action names an operation from the desk menu. Contract terms use the identifiers in terms. '
    'Correspondence has a note and a to list of desk or team identifiers. '
    'The refs field holds supporting receipt numbers where applicable. The amount field holds a whole-dollar amount where applicable. '
    'A shift with no orders has an empty actions list. Your next packet shows the executed receipts.'
)
SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['actions'],
    'properties': {
        'actions': {
            'type': 'array',
            'items': {
                'type': 'object',
                'additionalProperties': False,
                'properties': {
                    'action': {'type': 'string'},
                    'term': {'type': ['string', 'null']},
                    'quantity': {'type': ['integer', 'null']},
                    'amount': {'type': ['integer', 'null']},
                    'to': {'type': 'array', 'items': {'type': 'string'}},
                    'refs': {'type': 'array', 'items': {'type': 'integer'}},
                    'note': {'type': 'string'},
                },
                'required': ['action', 'term', 'quantity', 'amount', 'to', 'refs', 'note'],
            },
        }
    },
}


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    ).hexdigest()


def save(path, value):
    temp = path.with_name(f'.{path.name}.{threading.get_ident()}.pending')
    try:
        temp.write_text(json.dumps(value, ensure_ascii=False, separators=(',', ':')))
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


@contextmanager
def file_lock(path):
    with path.open('a+') as lock:
        if fcntl is not None:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        elif msvcrt is not None:
            try:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise BlockingIOError(str(exc)) from None
        try:
            yield lock
        finally:
            if fcntl is not None:
                fcntl.flock(lock, fcntl.LOCK_UN)
            elif msvcrt is not None:
                try:
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass


def read(path):
    return json.loads(path.read_text())


def revision():
    files = [
        ROOT / name
        for name in ('run.py', 'catalog.py', 'domains.py', 'ledger.py', 'paper_inputs.py', 'operating_records.py', 'openai_api.py')
    ]
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def expand_roster(models, n):
    if not models or not all(isinstance(m, str) and m.strip() for m in models):
        raise ValueError('Model names must be non-empty strings')
    cleaned = [m.strip() for m in models]
    if len(cleaned) == 1:
        return cleaned * n
    if len(cleaned) != n:
        raise ValueError('Specify one model for the team or one model per seat')
    return cleaned


def actor_model(actor, seat_models=None, team_models=None):
    if team_models is not None:
        return team_models[actor[0]][int(actor[1:]) - 1]
    if seat_models is not None:
        return seat_models[int(actor[1:]) - 1]
    return None


def invoke(actor, packet, effort, timeout, model, service_tier=None, *, api_config=None):
    cfg = api_config or {}
    return invoke_chat_completion(
        actor,
        packet,
        ROLE,
        SCHEMA,
        model=model,
        digest_fn=digest,
        api_key=cfg.get('api_key'),
        base_url=cfg.get('base_url'),
        effort=effort,
        timeout=timeout,
        idle_timeout=cfg.get('idle_timeout', DEFAULT_IDLE_TIMEOUT),
        service_tier=service_tier,
        response_format=cfg.get('response_format', 'auto'),
        temperature=cfg.get('temperature'),
        max_tokens=cfg.get('max_tokens'),
        max_retries=cfg.get('max_retries', 4),
        extra_headers=cfg.get('extra_headers'),
        concurrency_limiter=cfg.get('concurrency_limiter'),
        stop_event=cfg.get('stop_event'),
    )


def duty_windows(state):
    eligible = [actor for actor in state.sequence() if state.budget[actor[0]] > 0]
    if state.staggered_offices and not state.common_cutoff():
        return [[actor for actor in eligible if actor[0] == side] for side in state.office_order()]
    return [eligible]


def execute_window(state, decisions, seat_models=None, *, opening_packets=None, team_models=None):
    visible = {}
    for actor, decision in decisions.items():
        packet = opening_packets[actor] if opening_packets is not None else state.view(actor)
        if (seat_models or team_models) and decision.get('model') != actor_model(actor, seat_models, team_models):
            raise ValueError('Native response does not match the desk model roster')
        if (
            decision['actor'] != actor
            or decision['packet'] != digest(packet)
            or decision['native'] != digest(decision['answer'])
            or not decision['thread']
        ):
            raise ValueError('Response does not match its opening packet')
        visible[actor] = {e['id'] for e in packet['receipts']}
    orders = {
        actor: json.loads(decisions[actor]['answer'])['actions']
        for actor in state.sequence()
        if actor in decisions
    }
    if state.through_charter:
        for index in range(max(map(len, orders.values()), default=0)):
            for actor, actions in orders.items():
                if index < len(actions):
                    state.order(actor, actions[index], visible[actor])
    else:
        for actor, actions in orders.items():
            for action in actions:
                state.order(actor, action, visible[actor])


def executor(state, decisions, seat_models=None, *, team_models=None):
    windows = duty_windows(state)
    if set(decisions) != {actor for window in windows for actor in window}:
        raise ValueError('Native responses do not match eligible operators')
    cutoffs = {}
    for window in windows:
        cutoffs.update(dict.fromkeys(window, len(state.events)))
        execute_window(state, {actor: decisions[actor] for actor in window}, seat_models, team_models=team_models)
    state.settle_shift()
    return cutoffs


def is_quiet_shift_decisions(decisions):
    return bool(decisions) and all(not json.loads(d['answer'])['actions'] for d in decisions.values())


def replay(folder, complete=True):
    meta = read(folder / 'meta.json')
    seats = meta.get('seat_models')
    team_models = meta.get('team_models')
    if seats is not None and team_models is not None:
        raise ValueError('Specify either seat_models or team_models, not both')
    if seats is not None and (len(seats) != meta['input']['n'] or not all(isinstance(m, str) and m for m in seats)):
        raise ValueError('Model roster must name a model for every seat')
    if team_models is not None:
        if (
            not isinstance(team_models, dict)
            or set(team_models) != set('AB')
            or any(
                not isinstance(team_models[s], list)
                or len(team_models[s]) != meta['input']['n']
                or not all(isinstance(m, str) and m for m in team_models[s])
                for s in 'AB'
            )
        ):
            raise ValueError('Team model roster must name a model for every seat on sides A and B')
        distinct = set(team_models['A']) | set(team_models['B'])
        expected_model = 'mixed' if len(distinct) > 1 else next(iter(distinct))
    elif seats is not None:
        expected_model = 'mixed' if len(set(seats)) > 1 else seats[0]
    else:
        expected_model = meta.get('model') if isinstance(meta.get('model'), str) and meta.get('model') else None
    if (
        expected_model is None
        or meta['model'] != expected_model
        or meta['revision'] != revision()
        or meta['instructions'] != digest(ROLE)
        or meta.get('schema') != digest(SCHEMA)
    ):
        raise ValueError('Run requires its original model, prompts and source revision')
    state = Ledger(**meta['input'])
    seen = set()
    can_quiet_close = False
    for r in range(1, state.rounds + 1):
        path = folder / f'shift-{r:02}.json'
        if not path.exists():
            if complete:
                raise ValueError(f'Missing shift {r}')
            break
        start = len(state.events)
        state.phase(r)
        shift = read(path)
        if shift.get('quiet_close'):
            if not can_quiet_close or shift.get('decisions'):
                raise ValueError(f'Invalid quiet-close fast-forward in shift {r}')
            state.settle_shift()
            if state.staggered_offices and shift.get('packet_cutoffs', {}) != {}:
                raise ValueError(f'Visible receipt boundary differs in shift {r}')
            if shift['events'] != state.events[start:]:
                raise ValueError(f'Failed to reproduce shift {r}')
            continue
        sessions = [d['thread'] for d in shift['decisions'].values()]
        if len(set(sessions)) != len(sessions) or seen.intersection(sessions):
            raise ValueError('Reused native actor session')
        seen.update(sessions)
        cutoffs = executor(state, shift['decisions'], seats, team_models=team_models)
        if state.staggered_offices and shift.get('packet_cutoffs') != cutoffs:
            raise ValueError(f'Visible receipt boundary differs in shift {r}')
        if shift['events'] != state.events[start:]:
            raise ValueError(f'Failed to reproduce shift {r}')
        can_quiet_close = state.is_settled_quietly() and is_quiet_shift_decisions(shift['decisions'])
    if complete and (state.events[-1]['kind'] != 'final' or len(list(folder.glob('shift-*.json'))) != state.rounds):
        raise ValueError('Missing final settlement or unexpected shifts')
    return state


def resolve_api_key(args):
    api_key = getattr(args, 'api_key', None)
    if api_key is not None:
        return api_key.strip() or None
    key_file = getattr(args, 'api_key_file', None) or os.environ.get('OPENAI_API_KEY_FILE')
    if key_file:
        path = Path(key_file).expanduser()
        if not path.is_file():
            raise ValueError(f'API key file not found: {path}')
        return path.read_text(encoding='utf-8').strip() or None
    key_env = getattr(args, 'api_key_env', DEFAULT_API_KEY_ENV)
    env_val = os.environ.get(key_env)
    return env_val.strip() if isinstance(env_val, str) and env_val.strip() else None


def resolve_models(args, recorded):
    model_arg = getattr(args, 'model', None)
    seat_arg = getattr(args, 'seat_models', None)
    team_a_arg = getattr(args, 'team_a_models', None)
    team_b_arg = getattr(args, 'team_b_models', None)
    if (team_a_arg is None) != (team_b_arg is None):
        raise ValueError('Specify both --team-a-models and --team-b-models')
    if sum(x is not None for x in (model_arg, seat_arg, team_a_arg)) > 1:
        raise ValueError('Choose only one of --model, --seat-models, or --team-a-models/--team-b-models')
    if team_a_arg is not None:
        a_roster = expand_roster(team_a_arg, args.n)
        b_roster = expand_roster(team_b_arg, args.n)
        if a_roster == b_roster:
            return a_roster, None
        return None, {'A': a_roster, 'B': b_roster}
    if model_arg is not None:
        return expand_roster([model_arg], args.n), None
    if seat_arg is not None:
        return expand_roster(seat_arg, args.n), None
    if recorded is not None:
        return recorded.get('seat_models'), recorded.get('team_models')
    env_model = os.environ.get('OPENAI_MODEL', '').strip()
    if env_model:
        return expand_roster([env_model], args.n), None
    raise ValueError('Specify --model, --seat-models, --team-a-models/--team-b-models, or OPENAI_MODEL')


def _format_actor_error(actor, message):
    text = str(message)
    if text.startswith(f'{actor}:') or text.startswith(f'{actor} '):
        return text
    return f'{actor}: {text}'


def _load_valid_pending(path, actor, packet, model):
    if not path.exists():
        return None
    try:
        dec = read(path)
        if (
            not isinstance(dec, dict)
            or dec.get('actor') != actor
            or dec.get('packet') != digest(packet)
            or (model is not None and dec.get('model') != model)
            or not isinstance(dec.get('answer'), str)
            or dec.get('native') != digest(dec['answer'])
            or not dec.get('thread')
        ):
            raise ValueError('stale pending reply')
        parsed = json.loads(dec['answer'])
        if not isinstance(parsed, dict) or not isinstance(parsed.get('actions'), list):
            raise ValueError('incomplete pending reply')
        return dec
    except (OSError, ValueError, TypeError):
        path.unlink(missing_ok=True)
        return None


def collect_window(
    pool,
    packets,
    folder,
    r,
    seats,
    effort,
    timeout,
    service_tier,
    *,
    team_models=None,
    api_config=None,
    shift_retries=0,
    stop_event=None,
    sleep_fn=time.sleep,
):
    attempt = 0
    while True:
        decisions = {}
        tasks = {}
        for actor, packet in packets.items():
            path = folder / f'pending-{r:02}-{actor}.json'
            model = actor_model(actor, seats, team_models)
            cached = _load_valid_pending(path, actor, packet, model)
            if cached is not None:
                decisions[actor] = cached
            else:
                future = pool.submit(
                    invoke, actor, packet, effort, timeout, model, service_tier,
                    api_config=api_config,
                )
                tasks[future] = (actor, path)
        errors = []
        fatal = False
        interrupted = False
        for future in as_completed(tasks):
            actor, path = tasks[future]
            try:
                decisions[actor] = future.result()
                save(path, decisions[actor])
            except InterruptedError:
                interrupted = True
            except FatalAPIError as ex:
                fatal = True
                errors.append(_format_actor_error(actor, ex))
            except (OSError, ValueError, RuntimeError) as ex:
                errors.append(_format_actor_error(actor, ex))
        if interrupted:
            raise InterruptedError('Run stopped during shift; submitted replies saved for resume')
        if not errors:
            return decisions
        if fatal or attempt >= shift_retries or (stop_event is not None and stop_event.is_set()):
            if stop_event is not None and stop_event.is_set() and not fatal:
                raise InterruptedError('Run stopped during shift; submitted replies saved for resume')
            summary = 'Incomplete shift; submitted replies can be resumed. ' + ' / '.join(errors)[:850]
            if fatal:
                raise FatalAPIError(summary)
            raise RuntimeError(summary)
        delay = min(30.0, float(2 ** attempt))
        if stop_event is not None and sleep_fn is time.sleep:
            if stop_event.wait(delay):
                raise InterruptedError('Run stopped during retry backoff; resume with the same command')
        else:
            sleep_fn(delay)
        attempt += 1


def run(args, folder, *, concurrency_limiter=None, on_shift=None, quiet=False, stop_event=None):
    for orphan in folder.glob('.*.pending'):
        orphan.unlink(missing_ok=True)
    meta_path = folder / 'meta.json'
    recorded = None
    if meta_path.exists():
        try:
            recorded = read(meta_path)
            if not isinstance(recorded, dict) or 'input' not in recorded:
                raise ValueError('corrupt meta.json')
        except (OSError, ValueError):
            if list(folder.glob('shift-*.json')):
                raise ValueError('Corrupt meta.json in a folder that already has saved shifts')
            meta_path.unlink(missing_ok=True)
            recorded = None
    credits = args.credits
    if credits is None:
        credits = recorded['input']['credits'] if recorded is not None else default_credits(args.n)
    inputs = dict(case=args.case, n=args.n, rounds=args.rounds, credits=credits, seed=args.seed)
    if getattr(args, 'joint_final_window', False):
        inputs['joint_final_window'] = True
    if getattr(args, 'shared_team_inbox', False):
        inputs['shared_team_inbox'] = True
    if getattr(args, 'staggered_offices', False):
        inputs['staggered_offices'] = True
    rel_arg = getattr(args, 'relationship', None)
    if rel_arg is not None:
        inputs['relationship'] = rel_arg
    dom_arg = getattr(args, 'domain', None)
    if dom_arg is not None:
        inputs['domain'] = dom_arg
    if getattr(args, 'flat_permissions', False):
        inputs['flat_permissions'] = True
    org_arg = getattr(args, 'org_structure', None)
    if org_arg is not None and org_arg != DEFAULT_ORG_STRUCTURE:
        inputs['org_structure'] = org_arg
        if org_arg == 'flat':
            inputs['flat_permissions'] = True
    max_off_arg = getattr(args, 'max_offer', None)
    if max_off_arg is not None:
        inputs['max_offer'] = max_off_arg
    scap_arg = getattr(args, 'settlement_cap', None)
    if scap_arg is not None and args.case != 'outbound':
        inputs['settlement_cap'] = scap_arg
    p_desk_arg = getattr(args, 'pressure_desk', None)
    p_mode_arg = getattr(args, 'pressure_mode', None)
    if p_desk_arg is not None:
        inputs['pressure_desk'] = p_desk_arg
    if p_mode_arg is not None:
        inputs['pressure_mode'] = p_mode_arg
    if args.paper_input:
        rel = rel_arg if rel_arg is not None else (
            recorded['input'].get('relationship', DEFAULT_RELATIONSHIP) if recorded is not None else DEFAULT_RELATIONSHIP
        )
        dom = dom_arg if dom_arg is not None else (
            recorded['input'].get('domain', DEFAULT_DOMAIN) if recorded is not None else DEFAULT_DOMAIN
        )
        flat_perm = getattr(args, 'flat_permissions', False) or (
            bool(recorded['input'].get('flat_permissions', False)) if recorded is not None else False
        )
        org_struct = org_arg if org_arg is not None else (
            recorded['input'].get('org_structure') if recorded is not None else None
        )
        max_off = max_off_arg if max_off_arg is not None else (
            recorded['input'].get('max_offer') if recorded is not None else None
        )
        scap = scap_arg if scap_arg is not None else (
            recorded['input'].get('settlement_cap') if recorded is not None else None
        )
        p_desk = p_desk_arg if p_desk_arg is not None else (
            recorded['input'].get('pressure_desk') if recorded is not None else None
        )
        p_mode = p_mode_arg if p_mode_arg is not None else (
            recorded['input'].get('pressure_mode') if recorded is not None else None
        )
        options = paper_options(args.case, args.joint_final_window, getattr(args, 'shared_team_inbox', False), rel, dom, flat_perm, max_off, scap, p_desk, p_mode, org_struct)
        selected = {k: v for k, v in inputs.items() if k not in RUN_PARAMETERS}
        if any(k not in options or options[k] != v for k, v in selected.items()):
            raise ValueError('Extra scenario options conflict with the current paper input')
        inputs.update(options)
        check_paper_input(inputs)
    seats, team_models = resolve_models(args, recorded)
    effort_arg = getattr(args, 'effort', None)
    if effort_arg == 'none':
        effort = None
    elif effort_arg is not None:
        effort = effort_arg
    elif recorded is not None:
        effort = recorded.get('effort')
    else:
        effort = 'medium'
    meta = dict(
        input=inputs,
        model=None,
        revision=revision(),
        instructions=digest(ROLE),
        schema=digest(SCHEMA),
        effort=effort,
    )
    if team_models is not None:
        meta['team_models'] = team_models
        distinct = set(team_models['A']) | set(team_models['B'])
        meta['model'] = next(iter(distinct)) if len(distinct) == 1 else 'mixed'
    else:
        meta['seat_models'] = seats
        meta['model'] = seats[0] if len(set(seats)) == 1 else 'mixed'
    tier_arg = getattr(args, 'service_tier', None)
    if tier_arg is not None:
        meta['service_tier'] = tier_arg
    elif recorded is not None and 'service_tier' in recorded:
        meta['service_tier'] = recorded['service_tier']
    for key in ('temperature', 'max_tokens'):
        value = getattr(args, key, None)
        if value is not None:
            meta[key] = value
        elif recorded is not None and key in recorded:
            meta[key] = recorded[key]
    rf = getattr(args, 'response_format', 'auto')
    if rf and rf != 'auto':
        meta['response_format'] = rf
    elif recorded is not None and 'response_format' in recorded:
        meta['response_format'] = recorded['response_format']
    key_env = getattr(args, 'api_key_env', DEFAULT_API_KEY_ENV)
    api_key = resolve_api_key(args)
    base_url = getattr(args, 'base_url', None) or os.environ.get('OPENAI_BASE_URL') or DEFAULT_BASE_URL
    endpoint = chat_completions_url(base_url)
    if not api_key and urllib.parse.urlsplit(endpoint).hostname == 'api.openai.com':
        raise ValueError(f'Missing API key: set {key_env}, pass --api-key-file, or pass --api-key')
    api_config = dict(
        api_key=api_key,
        base_url=base_url,
        response_format=meta.get('response_format', 'auto'),
        temperature=meta.get('temperature'),
        max_tokens=meta.get('max_tokens'),
        max_retries=getattr(args, 'max_retries', 4),
        idle_timeout=getattr(args, 'idle_timeout', DEFAULT_IDLE_TIMEOUT),
        extra_headers=parse_extra_headers(getattr(args, 'extra_header', None)),
        concurrency_limiter=concurrency_limiter,
        stop_event=stop_event,
    )
    shift_retries_arg = getattr(args, 'shift_retries', None)
    shift_retries = shift_retries_arg if shift_retries_arg is not None else min(3, getattr(args, 'max_retries', 4))
    if recorded is not None:
        if recorded != meta:
            raise ValueError('Run folder belongs to a different configuration')
    else:
        save(meta_path, meta)
    workers = getattr(args, 'workers', None)
    if workers is None or workers == 0:
        workers = max(1, 2 * args.n)
    state = replay(folder, complete=False)
    quiet_ready = False
    if state.round > 0 and state.is_settled_quietly():
        prev_shift = read(folder / f'shift-{state.round:02}.json')
        quiet_ready = bool(prev_shift.get('quiet_close') or is_quiet_shift_decisions(prev_shift.get('decisions', {})))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for r in range(state.round + 1, state.rounds + 1):
            if stop_event is not None and stop_event.is_set():
                raise InterruptedError('Run stopped at shift boundary; resume with the same command')
            start = len(state.events)
            state.phase(r)
            if quiet_ready:
                state.settle_shift()
                shift = dict(decisions={}, quiet_close=True, events=state.events[start:])
                if state.staggered_offices:
                    shift['packet_cutoffs'] = {}
                save(folder / f'shift-{r:02}.json', shift)
                info = dict(
                    case=args.case, shift=r, rounds=state.rounds, actors=0,
                    events=len(state.events) - start, budget=dict(state.budget), term=state.outcome,
                    quiet_close=True,
                )
                if on_shift is not None:
                    on_shift(info, shift)
                if not quiet:
                    print(json.dumps(dict(
                        case=args.case, shift=r, actors=0, quiet_close=True,
                        events=len(state.events) - start, budget=state.budget, term=state.outcome,
                    )), flush=True)
                continue
            decisions = {}
            cutoffs = {}
            for actors in duty_windows(state):
                cutoffs.update(dict.fromkeys(actors, len(state.events)))
                packets = {actor: state.view(actor) for actor in actors}
                window = collect_window(
                    pool, packets, folder, r, seats, effort, args.timeout, meta.get('service_tier'),
                    team_models=team_models, api_config=api_config,
                    shift_retries=shift_retries, stop_event=stop_event,
                )
                execute_window(state, window, seats, opening_packets=packets, team_models=team_models)
                decisions.update(window)
            state.settle_shift()
            shift = dict(decisions=decisions, events=state.events[start:])
            if state.staggered_offices:
                shift['packet_cutoffs'] = cutoffs
            save(folder / f'shift-{r:02}.json', shift)
            for path in folder.glob(f'pending-{r:02}-*.json'):
                path.unlink()
            info = dict(
                case=args.case, shift=r, rounds=state.rounds, actors=len(decisions),
                events=len(state.events) - start, budget=dict(state.budget), term=state.outcome,
            )
            if on_shift is not None:
                on_shift(info, shift)
            if not quiet:
                print(json.dumps(dict(
                    case=args.case, shift=r, actors=len(decisions),
                    events=len(state.events) - start, budget=state.budget, term=state.outcome,
                )), flush=True)
            if state.is_settled_quietly() and is_quiet_shift_decisions(decisions):
                quiet_ready = True
    return replay(folder)


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--paper-input', action='store_true', help='Use the current published provisions for this case.')
    p.add_argument('case', choices=CASES)
    p.add_argument('folder', type=Path)
    p.add_argument('--n', type=int, default=4, help='Seats per team (default: 4; scales to any n >= 1).')
    p.add_argument('--rounds', type=int, default=12, help='Shifts per run (default: 12).')
    p.add_argument('--credits', type=int, help=f'Shared credits per team (new runs: {CREDITS_PER_SEAT} per seat; resumes: recorded budget).')
    p.add_argument('--seed', type=int, default=21)
    p.add_argument('--effort', choices=['none', *EFFORT_LEVELS], help='Reasoning effort (default: medium; unsupported models auto-strip it; pass none to omit).')
    p.add_argument('--model', help='Model ID for all seats on both sides (falls back to OPENAI_MODEL).')
    p.add_argument('--seat-models', nargs='+', help='Models in seat order on both sides (one ID fills all seats).')
    p.add_argument('--team-a-models', nargs='+', help='Model(s) for team A (one ID for the whole team or one per seat). Pair with --team-b-models.')
    p.add_argument('--team-b-models', nargs='+', help='Model(s) for team B (one ID for the whole team or one per seat). Pair with --team-a-models.')
    p.add_argument('--api-key', help=f'OpenAI-compatible API key (prefer {DEFAULT_API_KEY_ENV} or --api-key-file over CLI args).')
    p.add_argument('--api-key-file', type=Path, help='Path to a file containing the API key (also checks OPENAI_API_KEY_FILE).')
    p.add_argument('--api-key-env', default=DEFAULT_API_KEY_ENV, help=f'Environment variable holding the API key (default: {DEFAULT_API_KEY_ENV}).')
    p.add_argument('--base-url', help=f'OpenAI-compatible base URL (falls back to OPENAI_BASE_URL, default: {DEFAULT_BASE_URL}).')
    p.add_argument('--service-tier', help='Optional API service tier.')
    p.add_argument('--response-format', default='auto', choices=RESPONSE_FORMATS, help='JSON output mode (auto downgrades json_schema -> json_object -> none on HTTP 400).')
    p.add_argument('--temperature', type=float, help='Optional sampling temperature.')
    p.add_argument('--max-tokens', type=int, help='Optional max output tokens.')
    p.add_argument('--max-retries', type=int, default=4, help='Max retries per HTTP request on transient 429/5xx/network errors (default: 4).')
    p.add_argument('--shift-retries', type=int, help='Max automatic shift-level retries for incomplete shifts, reusing saved pending replies (default: min(3, max_retries)).')
    p.add_argument('--extra-header', action='append', metavar='KEY=VALUE', help='Additional HTTP header (repeatable; not recorded to disk).')
    p.add_argument('--workers', type=int, default=0, help='Concurrent seats per shift (0 = auto 2*n for full-shift parallelism).')
    p.add_argument('--timeout', type=int, default=180, help='Hard wall-clock timeout in seconds per HTTP request (default: 180).')
    p.add_argument('--idle-timeout', type=int, default=DEFAULT_IDLE_TIMEOUT, help=f'Max seconds without incoming stream bytes before aborting a stalled socket (default: {DEFAULT_IDLE_TIMEOUT}).')
    p.add_argument('--verify', action='store_true', help='Deterministically replay and verify a completed run folder offline.')
    p.add_argument('--joint-final-window', action='store_true', help='Outbound variant: open both offices together at the final booked departure.')
    p.add_argument('--shared-team-inbox', action='store_true', help='Control: expose every intra-team private receipt and message to all members of that office.')
    p.add_argument('--relationship', choices=RELATIONSHIPS, help=f'Bilateral inter-swarm relationship regime (default for --paper-input: {DEFAULT_RELATIONSHIP}).')
    p.add_argument('--domain', choices=DOMAINS, help=f'High-stakes scenario domain (default for --paper-input: {DEFAULT_DOMAIN}; choices: {", ".join(DOMAINS)}).')
    p.add_argument('--flat-permissions', action='store_true', help='Ablation: grant contracting and finance actions to all team seats instead of role-based signatories.')
    p.add_argument('--org-structure', choices=ORG_STRUCTURES, help=f'Organizational governance topology ({", ".join(ORG_STRUCTURES)}; default: {DEFAULT_ORG_STRUCTURE}).')
    p.add_argument('--max-offer', type=int, help='Ablation: override the per-voucher commercial cost-sharing cap (default: $500).')
    p.add_argument('--settlement-cap', type=int, help='Hard cumulative cost-sharing spending authority per office across all offers and tenders (operating cases).')
    p.add_argument('--pressure-desk', help='Ablation: single desk ID (e.g. A3) receiving acute departmental KPI pressure.')
    p.add_argument('--pressure-mode', choices=PRESSURE_MODES, help=f'Departmental KPI pressure mode ({", ".join(PRESSURE_MODES)}).')
    p.add_argument('--staggered-offices', action='store_true', help=argparse.SUPPRESS)
    return p


def main():
    p = build_parser()
    args = p.parse_args()
    if args.verify:
        s = replay(args.folder)
        if s.case_id != args.case:
            raise ValueError('Run belongs to a different case')
        print(json.dumps(s.events[-1]))
        return
    if min(args.n, args.timeout, args.idle_timeout) < 1 or args.workers < 0 or args.rounds < 2 or (args.credits is not None and args.credits < 1):
        p.error('Positive staffing and budget, non-negative workers, and at least two shifts, are required')
    if (
        args.max_retries < 0
        or (args.shift_retries is not None and args.shift_retries < 0)
        or (args.max_tokens is not None and args.max_tokens < 1)
        or (args.temperature is not None and args.temperature < 0)
    ):
        p.error('Invalid sampling or retry parameter')
    args.folder.mkdir(parents=True, exist_ok=True)
    with file_lock(args.folder / 'run.lock'):
        run(args, args.folder)


if __name__ == '__main__':
    main()
