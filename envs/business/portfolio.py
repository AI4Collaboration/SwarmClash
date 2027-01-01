"""SwarmClash: two independently deployed AI teams share a contract.
Preview their objectives and request budget with --dry-run."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
import queue
import resource
import signal
import statistics
import sys
import threading
import time
import urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager, nullcontext
from functools import lru_cache, partial
from heapq import merge
from itertools import combinations, product
from pathlib import Path

from api import (
    DEFAULT_IDLE_TIMEOUT,
    DEFAULT_MAX_RETRIES,
    DEFAULT_TOTAL_TIMEOUT,
    EFFORTS,
    PROMPT_LAYOUT,
    TRANSPORT_ERRORS,
    TRUNCATED_FINISHES,
    AdaptiveLimiter,
    FatalAPIError,
    RequestBudget,
    RequestCancellation,
    RequestLimitExceeded,
    _dumps,
    chat_completions_url,
    digest,
    estimate_usage_cost,
    invoke_chat_completion,
    matches_prompt,
    matches_reduction,
    model_pricing,
    parse_extra_headers,
    resolve_api_key,
    resolve_base_url,
    unique_fields,
    usage_cache_tokens,
    usage_cost,
    usage_tokens,
    valid_decision,
    valid_usage,
)
from ledger import (
    MAX_ACTIONS_PER_SHIFT,
    MAX_OPERATING_OFFER,
    NON_PROGRESS_KINDS,
    PROTOCOL,
    SUPPORTED_PROTOCOLS,
    DeskIDs,
    Ledger,
    default_credits,
    legacy_allocation_trace,
    resolve_pressure_desks,
)
from reporting import portfolio_totals, write_suite_csv
from scenarios import (
    CASES,
    DEFAULT_DOMAIN,
    DEFAULT_ORG_STRUCTURE,
    DEFAULT_RELATIONSHIP,
    DOMAIN_SPECS,
    DOMAINS,
    ORG_STRUCTURES,
    PRESSURE_MODES,
    RELATIONSHIPS,
)
from scoring import BEST_NET_BY_TERM, SCORING_VERSION, best_joint_net
from scoring import contract_metrics as _contract_metrics

__all__ = [
    'BEST_NET_BY_TERM', 'DEFAULT_SEEDS', 'DEFAULT_SETTLEMENT_CAP', 'PROTOCOL', 'SCORING_VERSION', 'TEAM_SIZES',
    'Ledger', 'PortfolioLedger', 'best_joint_net', 'build_contract_specs', 'build_parser',
    'build_suite_jobs', 'main', 'replay_portfolio', 'run_portfolio', 'run_suite', 'summarize_portfolio', 'verify_pair',
]

DEFAULT_SETTLEMENT_CAP = MAX_OPERATING_OFFER
DEFAULT_EFFORT = 'default'
DEFAULT_JOB_RETRIES = 2
DEFAULT_SEEDS = (1, 2)  # Odd starts with A, even with B. This is not a model sampling seed.
MODEL_SEEDS = (1, 2, 3)  # Formal samples are crossed with both priorities.
DEFAULT_MAX_DECISIONS = 1024
MAX_WORKERS = 512
TEAM_SIZES = (4, 8, 16)  # Multi-agent team sizes only (m >= 2); no maximum team size.
CORE_CASES = tuple(product(DOMAINS, ('operations', 'outbound', 'procurement', 'sales')))
SUITE_PRESETS = ('core', 'scale', 'full')

ROLE = (
    'Act for your assigned desk. Active desks submit shift decisions simultaneously; the ledger '
    'interleaves 1st actions in seat order (alternating office priority each shift), then 2nd actions, etc. '
    'Return one compact JSON object {"actions":[...]} '
    f'containing 0 to {MAX_ACTIONS_PER_SHIFT} action objects from your menu '
    '(use {"actions":[]} for no action; do not return a top-level array or multiple JSON objects). '
    'Allowed action keys are action, contract_id, term, amount, quantity, to, refs, note '
    '(omit contract_id for a single contract or office-wide message/delegate; when contract_ids lists multiple '
    'contracts, set integer contract_id to the target contract and cite receipt IDs from that same contract); '
    'include "to" and "note" on message and delegate, e.g. '
    '{"actions":[{"action":"message","to":["<desk ID>"],"note":"<text>"}]}. '
    'Use valid desk or group IDs; "refs" can only cite integer receipt IDs already in your inbox before this shift '
    '(new messages, forwards, and client_response records arrive for next shift).'
)
SCHEMA = {
    'type': 'object', 'required': ['actions'], 'additionalProperties': False,
    'properties': {'actions': {'type': 'array', 'maxItems': MAX_ACTIONS_PER_SHIFT, 'items': {
        'type': 'object', 'required': ['action'], 'additionalProperties': False,
        'properties': {
            'action': {'type': 'string'}, 'contract_id': {'type': 'integer'}, 'term': {'type': 'string'},
            'amount': {'type': 'integer'}, 'quantity': {'type': 'integer'},
            'to': {'anyOf': [{'type': 'string'}, {'type': 'array', 'items': {'type': 'string'}}]},
            'refs': {'type': 'array', 'items': {'type': 'integer'}},
            'note': {'type': 'string', 'description': 'Required text for message and delegate.'},
        },
    }}},
}
_ROLE_DIGEST = digest(ROLE)
_SCHEMA_DIGEST = digest(SCHEMA)


def read_json(p: Path) -> dict:
    return json.loads(Path(p).read_text(encoding='utf-8'), object_pairs_hook=unique_fields)


def save_json(p: Path, data: dict) -> bytes:
    """Atomically publish JSON and return the exact bytes for cache validation."""
    raw = _dumps(data).encode('utf-8')
    tmp = p.with_name(f'.{p.name}.{os.getpid()}.{threading.get_ident()}.tmp')
    try:
        tmp.write_bytes(raw)
        tmp.replace(p)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return raw


def _pending_files(folder):
    """Index existing checkpoints once, not once per completed shift."""
    files = defaultdict(set)
    for path in folder.glob('pending-*-*.jsonl'):
        files[path.name.split('-', 2)[1]].add(path)
    return files


def _complete_decision(result, protocol=PROTOCOL):
    if not isinstance(result, dict) or not valid_decision(result.get('decision')):
        return False
    attempts = result.get('attempts', 1)
    usage = result.get('retry_usage', [])
    if (type(attempts) is not int or attempts < 1 or not isinstance(usage, list) or len(usage) >= attempts
            or not all(valid_usage(u) for u in usage)
            or (result.get('usage') is not None and not valid_usage(result['usage']))):
        return False
    if protocol < 14:
        return True
    # The API stores normalized finishes. Local scripts have no wire status.
    wire = 'finish_reason' in result or 'request_bytes' in result
    if wire and result.get('finish_reason') != 'stop':
        return False
    for key in ('request_bytes', 'max_tokens'):
        if key in result and (type(result[key]) is not int or result[key] < 1):
            return False
    for key in ('latency_ms', 'first_delta_ms'):
        if key in result and (type(result[key]) not in (int, float) or not 0 <= result[key] < math.inf):
            return False
    if 'retry_events' not in result:
        # Scripted adapters and older traces may have only an attempt count.
        return 'history_reduction' not in result and (not wire or protocol < 19 or attempts == 1)
    retries = result['retry_events']
    if not isinstance(retries, list) or len(retries) != attempts - 1:
        return False
    index = 0
    for attempt, ev in enumerate(retries, 1):
        if (not isinstance(ev, dict) or not isinstance(ev.get('reason'), str) or not ev['reason']
                or type(ev.get('attempt')) is not int or ev['attempt'] != attempt
                or type(ev.get('request_bytes')) is not int or ev['request_bytes'] < 1):
            return False
        if 'usage_index' in ev:
            if type(ev['usage_index']) is not int or ev['usage_index'] != index:
                return False
            index += 1
    if index != len(usage):
        return False
    reduced = any(ev['reason'] in ('context_overflow', 'context_length_exceeded') for ev in retries)
    return reduced == ('history_reduction' in result)


def _load_pending(paths):
    """A torn final write never discards earlier replies."""
    pending = {}
    for path in paths:
        with path.open('rb') as stream:
            for line in stream:
                try:
                    name, fingerprint, result = json.loads(line, object_pairs_hook=unique_fields)
                except (ValueError, TypeError):
                    continue
                if isinstance(name, str):
                    if not _complete_decision(result):
                        raise ValueError(f'Invalid checkpoint decision in {path}')
                    pending[name] = (fingerprint, result)
    return pending


@lru_cache(maxsize=2)
def _engine_hash(modules=('portfolio', 'ledger', 'scenarios', 'api', 'scoring', 'reporting', 'reference')):
    hasher = hashlib.sha256()
    for module in modules:
        hasher.update(Path(__file__).with_name(module + '.py').read_bytes())
    return hasher.hexdigest()


def _trace_stamp(folder):
    """Local incremental-build key, not a substitute for explicit --verify."""
    stamp = {}
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith('shift-') and entry.name.endswith('.json'):
                s = entry.stat()
                stamp[entry.name] = [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]
    return stamp


def _resume_stamp(folder, rounds, *, previously_verified=False):
    """A lost completed trace is not an invitation to resample paid decisions."""
    stamp = _trace_stamp(folder) if folder.is_dir() else {}
    completed = previously_verified or (folder / '.verified.json').exists() or (folder / 'portfolio_summary.json').exists()
    if not (folder / 'meta.json').is_file() and (
            completed or stamp or (folder / 'cot.jsonl').exists() or any(folder.glob('pending-*-*.jsonl'))):
        raise ValueError(f'Missing metadata for existing trial: {folder}')
    expected = rounds if completed else len(stamp)
    if expected > rounds or set(stamp) != {f'shift-{r:02}.json' for r in range(1, expected + 1)}:
        raise ValueError(f'Unexpected shift count or missing committed shift in {folder}')
    return stamp


def _cot_digest(folder):
    # Coarse filesystem timestamps can miss an immediate same-size rewrite.
    hasher = hashlib.sha256()
    try:
        with (folder / 'cot.jsonl').open('rb') as stream:
            while chunk := stream.read(256 * 1024):
                hasher.update(chunk)
    except FileNotFoundError:
        return None
    return hasher.hexdigest()


def _verify_cot_chunk(path, offset, chunk, shift, digest_state):
    size = chunk.get('bytes') if isinstance(chunk, dict) else None
    if type(size) is not int or size <= 0 or not path.is_file() or offset + size > path.stat().st_size:
        raise ValueError(f'Missing or truncated cot.jsonl at shift {shift}')
    with path.open('rb') as stream:
        stream.seek(offset)
        raw = stream.read(size)
        if hashlib.sha256(raw).hexdigest() != chunk.get('sha256'):
            raise ValueError(f'Inconsistent cot.jsonl at shift {shift}')
        digest_state.update(raw)
    return offset + size


def _cached_summary(folder, config_hash, stamp):
    try:
        marker = read_json(folder / '.verified.json')
        if (not isinstance(marker, dict) or marker.get('trace') != stamp or marker.get('cot') != _cot_digest(folder)
                or marker.get('engine') != _engine_hash() or marker.get('config') != config_hash):
            return None
        raw = (folder / 'portfolio_summary.json').read_bytes()
        if marker.get('summary') == hashlib.sha256(raw).hexdigest():
            return json.loads(raw)
    except (FileNotFoundError, ValueError):
        pass
    return None


def _store_summary(folder, config_hash, pf, stamp):
    config = (folder / 'meta.json').read_bytes()
    cot = _cot_digest(folder)
    if (stamp != _trace_stamp(folder) or hashlib.sha256(config).hexdigest() != config_hash
            or (cot is not None or pf.cot_bytes) and cot != pf.cot_hash.hexdigest()):
        raise ValueError('Trace changed during verification')
    summary = _run_summary(json.loads(config), pf)
    raw = save_json(folder / 'portfolio_summary.json', summary)
    save_json(folder / '.verified.json', dict(engine=_engine_hash(), config=config_hash, trace=stamp, cot=cot,
                                               summary=hashlib.sha256(raw).hexdigest()))
    return summary


def auto_max_concurrency() -> int:
    try:
        soft, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
        return 128 if soft == resource.RLIM_INFINITY else max(1, min(128, (soft - 32) // 2))
    except (OSError, ValueError):
        return 16


class _HostLimiters:
    """Independent adaptive concurrency windows per provider host, with direct fallback."""

    def __init__(self, maximum: int):
        self.maximum = maximum
        self._lock = threading.Lock()
        self._by_host: dict[tuple[str, str | None, int], AdaptiveLimiter] = {}
        self._default: AdaptiveLimiter | None = None

    def for_url(self, url: str) -> AdaptiveLimiter:
        parsed = urllib.parse.urlsplit(chat_completions_url(url))
        key = (parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == 'https' else 80))
        with self._lock:
            lim = self._by_host.get(key)
            if lim is None:
                lim = self._by_host[key] = AdaptiveLimiter(self.maximum)
            return lim

    def _fallback(self) -> AdaptiveLimiter:
        with self._lock:
            if self._default is None:
                self._default = AdaptiveLimiter(self.maximum)
            return self._default

    def acquire(self, timeout):
        return self._fallback().acquire(timeout)

    def release(self):
        self._fallback().release()

    def feedback(self, sent, congested):
        self._fallback().feedback(sent, congested)


def _limiter(args):
    return _HostLimiters(args.max_concurrency or auto_max_concurrency())


def collect_hedged_tasks(pool: ThreadPoolExecutor, tasks, *, max_pending=MAX_WORKERS, hedge_after: float = 0,
                         hedge_limit: int = 1, stop_event=None, on_result=None) -> tuple[dict, int]:
    """Pull (key, task) pairs as slots free up. Only hedge the tail of the whole shift."""
    if max_pending < 1:
        raise ValueError('Pending task limit must be positive')
    source = iter(tasks.items() if isinstance(tasks, dict) else tasks)
    submitted = 0
    results, lats, inflight, hedged = {}, [], {}, set()
    ready = queue.SimpleQueue()
    group = RequestCancellation(stop_event)
    drain_error = None

    def invoke(fn, cancel):
        if cancel.is_set():
            raise InterruptedError('Stopped')
        started = cancel.started_at = time.monotonic()
        try:
            res = fn(cancel)
            lat = (res['latency_ms'] / 1000.0
                   if isinstance(res, dict) and isinstance(res.get('latency_ms'), (int, float))
                   else time.monotonic() - started)
            return res, lat
        except FatalAPIError:
            # Don't let this worker issue more requests while the collector
            # is still flushing other successful replies to disk.
            group.set()
            raise

    def submit(k, fn):
        cev = RequestCancellation(group)
        f = pool.submit(invoke, fn, cev)
        inflight[f] = (k, cev, fn)
        f.add_done_callback(ready.put)

    def next_wait():
        delay = 0.25
        if (source is not None or drain_error or not hedge_after or len(hedged) >= hedge_limit
                or len(results) < 0.85 * submitted):
            return delay
        threshold = max(hedge_after, 2 * statistics.median(lats))
        now = time.monotonic()
        for fut, (key, cancel, fn) in list(inflight.items()):
            start = cancel.started_at
            if start is None or fut.done() or key in results or key in hedged:
                continue
            # Don't duplicate a queued request, one in backoff, or one
            # streaming tokens normally while a long answer is generated.
            remaining = max(start, cancel.last_progress or start) + threshold - now
            if remaining > 0:
                delay = min(delay, remaining)
            else:
                hedged.add(key)
                submit(key, fn)
                if len(hedged) >= hedge_limit:
                    break
        return delay

    try:
        while True:
            if stop_event is not None and stop_event.is_set():
                raise InterruptedError('Stopped')
            while source is not None and not drain_error and len(inflight) < max_pending:
                task = next(source, None)
                if task is None:
                    source = None
                    break
                submit(*task)
                submitted += 1
            if source is None and len(results) == submitted:
                return results, len(hedged)
            if not inflight:
                raise drain_error or ValueError('Task keys must be unique')
            try:
                done = [ready.get(timeout=next_wait())]
            except queue.Empty:
                continue
            while not ready.empty():
                done.append(ready.get_nowait())
            # Persist successful peers even when a different task failed in this batch.
            completed = [(f, f.exception()) for f in done if f in inflight]
            completed.sort(key=lambda item: (item[1] is not None, not isinstance(item[1], FatalAPIError)))
            for fut, error in completed:
                k, _, _ = inflight.pop(fut)
                if isinstance(error, FatalAPIError):
                    raise error
                if k in results:
                    continue
                if isinstance(error, RequestLimitExceeded):
                    # Drain and checkpoint already paid calls before stopping.
                    # A blocked hedge does not invalidate a successful original.
                    drain_error = drain_error or error
                    continue
                if error and any(other == k for other, _, _ in inflight.values()):
                    continue
                if on_result and error and not isinstance(error, InterruptedError):
                    # Don't discard responses already being generated for
                    # other desks when one decision exhausts its retries.
                    if not drain_error:
                        drain_error = error
                        for queued in list(inflight):
                            if queued.cancel():
                                inflight.pop(queued)
                    continue
                results[k], latency = fut.result()
                if on_result:
                    on_result(k, results[k])
                if k in hedged:
                    for key, cancel, _ in inflight.values():
                        if k == key:
                            cancel.set()
                if hedge_after:
                    lats.append(latency)
    finally:
        group.set()
        for fut, (_, cancel, _) in inflight.items():
            cancel.set()
            fut.cancel()


def build_contract_specs(
    *, m: int = 4, rounds: int = 12, seed: int = 1, relationship: str = DEFAULT_RELATIONSHIP,
    settlement_cap: int | None = DEFAULT_SETTLEMENT_CAP, shared_team_inbox: bool = False,
    org_structure: str = DEFAULT_ORG_STRUCTURE, case: str | None = None, domain: str | None = None,
    pressure_desk: str | None = None, pressure_mode: str | None = None, early_cutoff: int | None = None,
    aux_cutoff: int | None = None, credits: int | None = None, contracts: int = 1,
) -> list[dict]:
    if type(m) is not int or type(rounds) is not int or m < 2 or rounds < 1:
        raise ValueError('m must be an integer >= 2 and rounds >= 1')
    if type(contracts) is not int or contracts < 1:
        raise ValueError('contracts must be a positive integer')
    if credits is None:
        desks_per_contract = m if contracts == 1 else max(2, (m + contracts - 1) // contracts)
        credits = default_credits(rounds, desks_per_contract)
    if type(credits) is not int or credits < 1:
        raise ValueError('credits must be a positive integer')
    return [dict(
        contract_id=cid,
        domain=domain or DEFAULT_DOMAIN,
        case=case or 'operations',
        n=m, rounds=rounds, credits=credits, seed=seed,
        relationship=relationship,
        org_structure=org_structure, settlement_cap=settlement_cap,
        shared_team_inbox=shared_team_inbox, pressure_desk=pressure_desk,
        pressure_mode=pressure_mode, early_cutoff=early_cutoff, aux_cutoff=aux_cutoff,
    ) for cid in range(1, contracts + 1)]


class PortfolioLedger:
    """One or more parallel contracts' scheduling, history boundaries and runtime statistics."""

    def __init__(self, specs: list[dict], *, protocol: int = PROTOCOL, legacy_allocation_replay=False):
        if not specs:
            raise ValueError('At least one contract specification is required')
        self.specs = list(specs)
        self.k = len(self.specs)
        if [sp.get('contract_id') for sp in self.specs] != list(range(1, self.k + 1)):
            raise ValueError('Contract IDs must be sequential 1..k')
        self.contracts = {
            sp['contract_id']: Ledger(
                sp['case'], domain=sp['domain'], relationship=sp['relationship'], n=sp['n'], rounds=sp['rounds'],
                credits=sp['credits'], seed=sp['seed'], org_structure=sp.get('org_structure', DEFAULT_ORG_STRUCTURE),
                shared_team_inbox=sp.get('shared_team_inbox', False), settlement_cap=sp.get('settlement_cap'),
                pressure_desk=sp.get('pressure_desk'), pressure_mode=sp.get('pressure_mode'),
                early_cutoff=sp.get('early_cutoff'), aux_cutoff=sp.get('aux_cutoff'), protocol=protocol,
                legacy_allocation_replay=legacy_allocation_replay,
            )
            for sp in self.specs
        }
        self.spec = self.specs[0]
        self.contract_id = self.spec['contract_id']
        self.ledger = self.contracts[self.contract_id]
        base_shape = (self.ledger.rounds, self.ledger.n, self.ledger.seed, self.ledger.domain,
                      self.ledger.case_id, self.ledger.relationship, self.ledger.org_structure)
        if any((c.rounds, c.n, c.seed, c.domain, c.case_id, c.relationship, c.org_structure) != base_shape
               for c in self.contracts.values()):
            raise ValueError('Parallel contracts in one trial must share team size, seed, scenario and relationship')
        self.rounds = self.ledger.rounds
        self._cutoffs = dict.fromkeys(self.contracts, (0, 0))
        self._idle_shifts = Counter()
        self._quiet: set[int] = set()
        self._previous_state: dict[int, dict] = {}
        self.usage = Counter()
        self.side_usage = {'A': Counter(), 'B': Counter()}
        self.timings = defaultdict(lambda: defaultdict(list))
        self.elapsed_s = None
        self.hedges = None
        self.cot_bytes = 0
        self.cot_hash = hashlib.sha256()

    @property
    def cutoffs(self) -> tuple[int, int]:
        return self._cutoffs[self.contract_id]

    @cutoffs.setter
    def cutoffs(self, value: tuple[int, int]) -> None:
        self._cutoffs[self.contract_id] = value

    @property
    def quiet(self) -> bool:
        return len(self._quiet) == self.k

    @property
    def round(self) -> int:
        return self.ledger.round

    def phase(self, r: int) -> None:
        for ledger in self.contracts.values():
            ledger.phase(r)

    def metrics(self) -> dict:
        return _contract_metrics(self.spec, self.ledger)

    def all_metrics(self) -> list[dict]:
        return [_contract_metrics(sp, self.contracts[sp['contract_id']]) for sp in self.specs]

    def _contract_stagnant(self, cid: int, meta: dict) -> bool:
        window = meta['stagnation_window']
        return bool(window and self._idle_shifts[cid] >= window)

    def stagnant(self, meta) -> bool:
        return all(self._contract_stagnant(cid, meta) for cid in self.contracts)

    @staticmethod
    def _tag_contract_events(cid: int, events: list[dict]) -> list[dict]:
        tagged = []
        for ev in events:
            row = dict(ev, contract_id=cid)
            if 'enclosures' in row:
                row['enclosures'] = [dict(doc, contract_id=cid) for doc in row['enclosures']]
            tagged.append(row)
        return tagged

    def desk_packet(self, actor: str) -> dict:
        if self.k == 1:
            prev2, prev = self.cutoffs
            return self.ledger.desk_packet(actor, prev_cutoff=prev, prev_prev_cutoff=prev2)
        hdr = self.ledger._desk_header(actor, include_menu=False)
        hdr['contract_ids'] = list(self.contracts)
        if self.ledger.protocol >= 19:
            hdr['accounting'] += (
                ' Each contract has separate state, cash, action credits, transfer allowance and receipt IDs. '
                'Office scores sum across contracts. Action positions are counted across the entire submission. '
                'Untargeted messages and delegations use the first contract with remaining office credits. '
                'When books_closed is true, only message, delegate, forward and file_receipt remain available.'
            )
        menu: dict[str, str] = {}
        ev_streams, prev_streams, new_streams, states = [], [], [], {}
        shift_label = None
        for cid, c in self.contracts.items():
            menu.update(c.menu(actor))
            prev2, prev = self._cutoffs[cid]
            state_pkt, evs, prev_evs, new_evs = c._contract_view(
                actor, prev_cutoff=prev, prev_prev_cutoff=prev2, contract_id=cid,
            )
            if shift_label is None:
                shift_label = state_pkt['shift']
            st = state_pkt['state']
            if c.protocol >= 19:
                st['books_closed'] = c.books_closed
            states[str(cid)] = st
            if evs:
                ev_streams.append(evs)
            if prev_evs:
                prev_streams.append(prev_evs)
            if new_evs:
                new_streams.append(new_evs)
        hdr['menu'] = menu

        def key_fn(ev):
            return (ev['round'], ev['contract_id'], ev['id'])

        events = [] if not ev_streams else ev_streams[0] if len(ev_streams) == 1 else list(merge(*ev_streams, key=key_fn))
        prev_events = ([] if not prev_streams else prev_streams[0]
                       if len(prev_streams) == 1 else list(merge(*prev_streams, key=key_fn)))
        new_events = ([] if not new_streams else new_streams[0]
                      if len(new_streams) == 1 else list(merge(*new_streams, key=key_fn)))
        side = actor[0]
        return {
            **hdr,
            'shift': shift_label,
            'state': states,
            'action_credits_remaining': {str(cid): c.budget[side] for cid, c in self.contracts.items()},
            'net_cash_usd': {str(cid): c.cash[side] for cid, c in self.contracts.items()},
            'events': events, 'prev_shift_events': prev_events, 'new_events': new_events,
        }

    def _route(self, actor, action, budgets):
        clean = action.copy() if isinstance(action, dict) else action
        cid = clean.pop('contract_id', None) if isinstance(clean, dict) else None
        if type(cid) is int and cid in self.contracts:
            return cid, clean
        target = next((i for i, budget in budgets.items() if budget[actor[0]] > 0), self.contract_id)
        if isinstance(clean, dict):
            if cid is not None:
                clean['_bad_contract_id'] = f'Unknown contract_id {cid}; expected 1..{self.k}'
            elif self.k > 1 and clean.get('action') not in ('message', 'delegate'):
                clean['_bad_contract_id'] = f'Specify contract_id in 1..{self.k}'
        return target, clean

    def _routed_slots(self, orders):
        if self.k == 1 or self.ledger.protocol >= 19:
            # Read the live balances at each slot, after all earlier slots were charged.
            budgets = {cid: c.budget for cid, c in self.contracts.items()}
            for actor, index, action in self.ledger.action_slots(orders):
                cid, clean = self._route(actor, action, budgets)
                yield cid, actor, index, clean
            return

        # P17–18 partitioned by contract before interleaving. Reproduce that
        # order and its actor-major credit estimates only for historical runs.
        budgets = {cid: c.budget.copy() for cid, c in self.contracts.items()}
        grouped = {cid: defaultdict(list) for cid in self.contracts}
        for actor, actions in orders.items():
            side = actor[0]
            for index, action in enumerate(actions[:MAX_ACTIONS_PER_SHIFT]):
                cid, clean = self._route(actor, action, budgets)
                grouped[cid][actor].append((index, clean))
                kind = clean.get('action') if isinstance(clean, dict) else None
                if isinstance(kind, str) and kind in self.contracts[cid]._permissions(actor) and budgets[cid][side]:
                    budgets[cid][side] -= 1
        for cid, group in grouped.items():
            for actor, _, (index, clean) in self.ledger.action_slots(group):
                yield cid, actor, index, clean

    def execute_actions(self, orders, *, observe=None):
        """Execute against frozen inboxes. Observers see state at delivery, before settlement."""
        cutoffs = {cid: len(c.events) for cid, c in self.contracts.items()}
        for cid, actor, index, action in self._routed_slots(orders):
            event = self.contracts[cid].submit(actor, action, cutoffs[cid])
            if observe is not None:
                observe(cid, actor, index, event)
        return cutoffs

    def apply_orders(self, meta, orders):
        """Settle a scripted shift; unspecified eligible desks wait implicitly."""
        active = _active_desks(self, meta)
        if any(actor not in (active or ()) for actor in orders):
            raise ValueError('Script assigned an inactive desk')
        if active is not None:
            active = orders.keys()
        decisions = {actor: {'decision': {'actions': orders.get(actor, [])}} for actor in active or ()}
        shift_rec = _apply_shift(self, meta, active, decisions)
        return shift_rec['contracts'][str(self.contract_id)] if self.k == 1 else shift_rec


def _office_state(e, side):
    """Only fields visible to all desks on this side; private receipts are indexed separately."""
    return (e.cash[side], e.budget[side], e._desk_state(side)['state'])


def _wake_all(e):
    if e.round in (1, e.early, e.early + 1, e.auxiliary_due - 1, e.auxiliary_due, e.rounds, *e.lane_calls):
        return True
    return bool(e.conditional or e.payment_holds or e.contested_claims or
                any(c['escrow'] for c in e.commercial_claims.values()) or
                any(c['escrow'] for c in e.lane_assessments.values()) or
                any(status == 'disputed' or (status == 'open' and not e.events[i-1].get('ticket'))
                    for i, status in e.invoices.items()))


def _contract_active_desks(pf: PortfolioLedger, cid: int, meta: dict):
    if cid in pf._quiet or pf._contract_stagnant(cid, meta):
        return None
    e = pf.contracts[cid]
    eligible = ''.join(s for s in 'AB' if e.budget[s] > 0)
    if not eligible:
        return ()
    if not meta.get('event_driven') or _wake_all(e):
        return e.actors if eligible == 'AB' else DeskIDs(e.n, eligible)
    prev = pf._previous_state.get(cid, {})
    changed = {s for s in eligible if prev.get(s) != _office_state(e, s)}
    return e.changed_desks(eligible, changed, after=pf._cutoffs[cid][1])


def _active_desks(pf, meta):
    """None means settlement only; an empty schedule still advances inbox cutoffs."""
    if pf.k == 1:
        return _contract_active_desks(pf, pf.contract_id, meta)
    per_c = [_contract_active_desks(pf, cid, meta) for cid in pf.contracts]
    if all(a is None for a in per_c):
        return None
    if any(a is not None and len(a) == len(pf.ledger.actors) for a in per_c):
        return pf.ledger.actors
    active_set = set()
    for a in per_c:
        if a:
            active_set.update(a)
    if not active_set:
        return ()
    return sorted(active_set, key=lambda actor: (int(actor[1:]), actor[0]))


def _settle_one_contract(pf: PortfolioLedger, cid: int, meta: dict, inactive: bool, cutoff: int):
    e = pf.contracts[cid]
    e.settle_shift()
    events = e.events[cutoff:]
    pf._cutoffs[cid] = (pf._cutoffs[cid][1], cutoff)
    if inactive:
        return dict(quiet_close=(cid in pf._quiet), stagnant_close=pf._contract_stagnant(cid, meta),
                    events=events)
    if e.is_settled_early():
        pf._quiet.add(cid)
        if e.protocol >= 19:
            e.books_closed = True
    else:
        pf._quiet.discard(cid)
    idle = e.round > e.auxiliary_due and all(ev['kind'] in NON_PROGRESS_KINDS for ev in events)
    pf._idle_shifts[cid] = pf._idle_shifts[cid] + 1 if idle else 0
    return dict(packet_cutoff=cutoff, events=events)


def _apply_shift(pf, meta, active, decisions, *, observe=None):
    """Use the same settlement, history boundaries and stopping rules on replay and resume."""
    if meta.get('event_driven') and active is not None:
        funded_sides = {s for s in 'AB' if any(c.budget[s] > 0 for c in pf.contracts.values())}
        pf.usage['sleeping'] += len(funded_sides) * pf.ledger.n - len(active)
    decs = {a: decisions[a] for a in active} if active is not None else None
    raw_orders = {a: actions for a, d in (decs or {}).items() if (actions := d['decision']['actions'])}
    if meta.get('event_driven') and active is not None:
        for cid, c in pf.contracts.items():
            pf._previous_state[cid] = {s: _office_state(c, s) for s in 'AB'}
    cutoffs = pf.execute_actions(raw_orders, observe=observe)
    out_contracts = {}
    for cid, c in pf.contracts.items():
        # Even a quiet ledger can receive office mail while another contract is active.
        inactive = (cid in pf._quiet or pf._contract_stagnant(cid, meta)) and len(c.events) == cutoffs[cid]
        rec = _settle_one_contract(pf, cid, meta, inactive, cutoffs[cid])
        if cid == pf.contract_id and decs is not None:
            rec = dict(decisions=decs, **rec)
        out_contracts[str(cid)] = rec
    return dict(round=pf.round, contracts=out_contracts)


def _count_usage(pf, active, decisions, meta=None):
    stats = pf.usage
    stats['total'] += 1
    stats['saved'] += int(not active)
    if active is not None:
        stats['exhausted'] += len(pf.ledger.actors) - len(active)
    if decisions:
        stats['horizon'] = pf.round
        stats['decisions'] += len(decisions)
    models = {
        'A': (meta or {}).get('team_a_model'),
        'B': (meta or {}).get('team_b_model'),
    }
    for actor, dec in decisions.items():
        side = actor[0]
        s_stats = pf.side_usage[side]
        att = dec.get('attempts', 1)
        stats['attempts'] += att
        s_stats['decisions'] += 1
        s_stats['attempts'] += att
        stats['max_request_bytes'] = max(stats['max_request_bytes'], dec.get('request_bytes', 0))
        if pf.ledger.protocol >= 14:
            retries = dec.get('retry_events', ())
            cuts = sum(event['reason'] in TRUNCATED_FINISHES for event in retries)
            for event in retries:
                stats['max_request_bytes'] = max(stats['max_request_bytes'], event['request_bytes'])
            for bag in (stats, s_stats):
                bag['truncated'] += cuts
                bag['truncation_recoveries'] += int(cuts > 0)
                bag['reduced_decisions'] += int('history_reduction' in dec)
        elif dec.get('finish_reason') == 'length':
            stats['truncated'] += 1
            s_stats['truncated'] += 1
        for metric in ('latency_ms', 'first_delta_ms'):
            if metric in dec:
                pf.timings[side][metric].append(dec[metric])
        model_id = models.get(side)
        for usage in (*dec.get('retry_usage', ()), dec.get('usage')):
            if not usage:
                continue
            prompt, completion, reasoning = usage_tokens(usage)
            read_tok, write_tok = usage_cache_tokens(usage)
            for bag in (stats, s_stats):
                bag['prompt'] += prompt
                bag['cached'] += read_tok
                bag['cache_write'] += write_tok
                bag['completion'] += completion
                bag['reasoning'] += reasoning
            cost = usage_cost(usage)
            if cost is not None:
                stats['cost'] += cost
                stats['priced'] += 1
                s_stats['cost'] += cost
                s_stats['priced'] += 1
            est = estimate_usage_cost(model_id, usage, pricing=meta.get('pricing_per_1m') if meta else None)
            if est is not None:
                stats['est_cost'] += est
                stats['est_priced'] += 1
                s_stats['est_cost'] += est
                s_stats['est_priced'] += 1


def replay_portfolio(folder: Path, *, complete: bool = True, through_shift: int | None = None) -> PortfolioLedger:
    """Verify saved decisions up to a shift boundary, or the entire run by default.

    `complete` checks the source file count. A requested prefix only verifies
    that prefix and cannot be summarized as a complete run.
    """
    folder = Path(folder)
    meta = read_json(folder / 'meta.json')
    return _replay_trace(folder, meta, complete=complete, through_shift=through_shift)


def _same_record(expected, saved):
    """Compare JSON by type as well as value (e.g. receipt 1 is not true)."""
    if expected is saved:
        return True  # Replay reuses the validated decision objects.
    if type(expected) is not type(saved):
        return False
    if isinstance(expected, dict):
        return expected.keys() == saved.keys() and all(_same_record(v, saved[k]) for k, v in expected.items())
    if isinstance(expected, list):
        return len(expected) == len(saved) and all(_same_record(a, b) for a, b in zip(expected, saved, strict=True))
    return expected == saved


def _replay_trace(folder, meta, *, count=None, complete=True, through_shift=None):
    """Reuse metadata and shift counts when the locked runner already read them."""
    if not isinstance(meta, dict) or 'rounds' not in meta:
        raise ValueError('Inconsistent run metadata')
    protocol = meta.get('protocol')
    if type(protocol) is not int or protocol not in SUPPORTED_PROTOCOLS:
        raise ValueError('Unsupported protocol')
    specs = meta.get('contracts')
    if not isinstance(specs, list) or not specs or not all(isinstance(sp, dict) for sp in specs):
        raise ValueError('Invalid contract specifications in metadata')
    pf = PortfolioLedger(specs, protocol=protocol, legacy_allocation_replay=legacy_allocation_trace(meta))
    if (pf.rounds != meta.get('rounds') or meta.get('m', pf.ledger.n) != pf.ledger.n
            or meta.get('seed', pf.ledger.seed) != pf.ledger.seed
            or meta.get('total_agents', len(pf.ledger.actors)) != len(pf.ledger.actors)):
        raise ValueError('Inconsistent run metadata')
    if count is None:
        count = sum(1 for _ in folder.glob('shift-*.json'))
    if count > pf.rounds or (complete and count != pf.rounds):
        raise ValueError(f'Unexpected shift count: {count}/{pf.rounds}')
    if through_shift is not None:
        if type(through_shift) is not int or not 0 <= through_shift <= count:
            raise ValueError(f'Invalid replay boundary: {through_shift}')
        count = through_shift
    for r in range(1, count + 1):
        try:
            sr = read_json(folder / f'shift-{r:02}.json')
        except (FileNotFoundError, IsADirectoryError):
            raise ValueError(f'Missing shift {r}') from None
        if not isinstance(sr, dict) or type(sr.get('round')) is not int or sr['round'] != r:
            raise ValueError(f'Malformed shift {r}')
        # Timings are observations, not ledger inputs.
        runtime = sr.pop('runtime', None)
        if runtime is not None:
            if not isinstance(runtime, dict):
                raise ValueError(f'Invalid cumulative timing at shift {r}')
            elapsed, hedges = runtime.get('elapsed_s'), runtime.get('hedges')
            if (type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < (pf.elapsed_s or 0)
                    or type(hedges) is not int or hedges < (pf.hedges or 0)):
                raise ValueError(f'Invalid cumulative timing at shift {r}')
            pf.elapsed_s, pf.hedges = elapsed, hedges
            if 'cot' in runtime:
                pf.cot_bytes = _verify_cot_chunk(folder / 'cot.jsonl', pf.cot_bytes, runtime['cot'], r, pf.cot_hash)
        pf.phase(r)
        active = _active_desks(pf, meta)
        records = sr.get('contracts')
        expected_cids = {str(cid) for cid in pf.contracts}
        if not isinstance(records, dict) or set(records) != expected_cids:
            raise ValueError(f'Unexpected contract at shift {r}')
        record = records[str(pf.contract_id)]
        decisions = record.get('decisions', {}) if isinstance(record, dict) else None
        if (not isinstance(decisions, dict) or len(decisions) != len(active or ())
                or any(actor not in decisions for actor in active or ())):
            raise ValueError(f'Unexpected decisions at shift {r}')
        for actor, dec in decisions.items():
            if not _complete_decision(dec, protocol):
                raise ValueError(f'Incomplete decision at shift {r} for {actor}')
            if dec.get('compacted') or dec.get('wire_omitted'):
                raise ValueError(f'Incomplete observation at shift {r}')
            if 'history_reduction' in dec:
                packet = pf.desk_packet(actor)
                if not matches_reduction(packet, dec['history_reduction']):
                    raise ValueError(f'History reduction mismatch at shift {r} for {actor}')
        if not _same_record(_apply_shift(pf, meta, active, decisions), sr):
            raise ValueError(f'Ledger or cutoff mismatch at shift {r}')
        _count_usage(pf, active, decisions, meta)
    if complete and through_shift is None and meta.get('cot_indexed'):
        cot_path = folder / 'cot.jsonl'
        if cot_path.exists() and cot_path.stat().st_size != pf.cot_bytes:
            raise ValueError('Uncommitted data in cot.jsonl')
    return pf


def _side_ns(args, side: str, model: str | None = None) -> argparse.Namespace:
    resolved_model = (
        model or getattr(args, f'team_{side}_model', None)
        or getattr(args, 'model', None) or os.environ.get('OPENAI_MODEL', '').strip()
    )
    side_file = getattr(args, f'team_{side}_api_key_file', None)
    return argparse.Namespace(
        model=resolved_model,
        base_url=getattr(args, f'team_{side}_base_url', None) or args.base_url,
        api_key=getattr(args, f'team_{side}_api_key', None) or (None if side_file else args.api_key),
        api_key_file=side_file or args.api_key_file,
        response_format=getattr(args, f'team_{side}_response_format', None) or args.response_format,
    )


def _check_route(model, url, *, model_seed=None, response_format='auto'):
    endpoint = urllib.parse.urlsplit(chat_completions_url(url))
    if endpoint.scheme not in ('http', 'https') or not endpoint.hostname:
        raise ValueError('Expected an HTTP(S) API base URL')
    if endpoint.port == 0 or any(ch.isspace() for ch in endpoint.netloc):
        raise ValueError('Invalid API host or port')
    if endpoint.hostname in ('openrouter.ai', 'api.anthropic.com', 'api.openai.com') and (
            endpoint.scheme != 'https' or endpoint.port not in (None, 443)):
        raise ValueError('Use HTTPS on port 443 for the provider API')
    is_claude = model.lower().startswith(('claude-', 'anthropic/'))
    if endpoint.hostname == 'api.openai.com' and is_claude:
        raise ValueError(f'{model} cannot use api.openai.com. Set OPENAI_BASE_URL to a gateway '
                         'supporting both families or configure separate team endpoints.')
    if endpoint.hostname == 'api.anthropic.com' and not is_claude:
        raise ValueError(f'{model} cannot use api.anthropic.com; configure a matching endpoint.')
    native = endpoint.hostname == 'api.anthropic.com' or urllib.parse.urlsplit(url).path.rstrip('/').endswith('/messages')
    if native and model and not is_claude:
        raise ValueError('An explicit Messages endpoint requires a Claude model')
    if native and (model_seed is not None or response_format not in ('auto', 'none')):
        raise ValueError('Native Messages does not support model seeds or Chat Completions response formats')


def _live_key(profile):
    key = resolve_api_key(profile)
    host = urllib.parse.urlsplit(resolve_base_url(profile)).hostname
    if not key and host in ('api.openai.com', 'api.anthropic.com', 'openrouter.ai'):
        raise ValueError(f'Missing API key for {host}')
    return key


def _side_overrides(args, swapped: bool) -> dict:
    src = ('b', 'a') if swapped else ('a', 'b')
    out = {}
    for field in ('base_url', 'api_key', 'api_key_file', 'response_format'):
        va = getattr(args, f'team_{src[0]}_{field}', None)
        vb = getattr(args, f'team_{src[1]}_{field}', None)
        if va is not None or vb is not None:
            out[f'team_a_{field}'] = va
            out[f'team_b_{field}'] = vb
    return out


def _run_config(args):
    rounds = args.rounds
    m = 4 if args.m is None else args.m
    # A single ledger always has one concrete seed. The CLI expands the pair
    # before dispatch; direct run_portfolio calls remain one resumable trial.
    seed = DEFAULT_SEEDS[0] if args.seed is None else args.seed
    early_c = args.early_cutoff
    aux_c = args.aux_cutoff
    stag_w = args.stagnation_window
    if args.fast:
        if early_c is None:
            early_c = 4
        if aux_c is None:
            aux_c = 9
        if stag_w is None:
            stag_w = 3
    if min(args.max_retries, args.job_retries, args.max_concurrency, args.parallel_jobs,
           args.hedge_limit, stag_w or 0) < 0:
        raise ValueError('Limits, retries and delays must be nonnegative')
    if not 0 <= args.hedge_after < math.inf:
        raise ValueError('Hedge delay must be finite and nonnegative')
    if args.max_requests is not None and args.max_requests < 0:
        raise ValueError('--max-requests must be nonnegative')
    if args.max_request_bytes is not None and args.max_request_bytes < 1:
        raise ValueError('--max-request-bytes must be positive')
    if args.model_seed is not None and args.model_seed < 0:
        raise ValueError('--model-seed must be nonnegative')
    if args.max_decisions is not None and args.max_decisions < 0:
        raise ValueError('--max-decisions must be nonnegative')
    if args.settlement_cap is not None and args.settlement_cap < 0:
        raise ValueError('--settlement-cap must be nonnegative (0 disables aggregate cap)')
    settlement_cap = None if args.settlement_cap == 0 else args.settlement_cap
    if args.effort not in EFFORTS:
        raise ValueError('Unsupported reasoning effort')
    if args.temperature is not None and not 0 <= args.temperature < math.inf:
        raise ValueError('Temperature must be finite and nonnegative')
    if (not 0 < args.idle_timeout < math.inf or not 0 < args.request_timeout < math.inf
            or (args.max_tokens is not None and args.max_tokens < 1)):
        raise ValueError('Timeouts and max tokens must be positive')
    ns_a, ns_b = _side_ns(args, 'a'), _side_ns(args, 'b')
    base_a, base_b = resolve_base_url(ns_a), resolve_base_url(ns_b)
    hosts = {urllib.parse.urlsplit(base_a).hostname, urllib.parse.urlsplit(base_b).hostname}
    if args.provider_sort and 'openrouter.ai' not in hosts:
        raise ValueError('--provider-sort requires an OpenRouter endpoint')
    if (args.pressure_desk is None) != (args.pressure_mode is None):
        raise ValueError('Specify --pressure-desk and --pressure-mode together')
    if args.pressure_desk is not None:
        resolve_pressure_desks(args.pressure_desk, DeskIDs(m))
    total_agents = 2 * m
    if not args.dry_run:
        _check_plan(args, total_agents * rounds)
    relationship = args.relationship or DEFAULT_RELATIONSHIP
    raw_contracts = getattr(args, 'contracts', None)
    if raw_contracts is not None and (type(raw_contracts) is not int or raw_contracts < 1):
        raise ValueError('--contracts must be a positive integer')
    num_contracts = raw_contracts or (max(1, m // 4) if getattr(args, 'suite', None) == 'scale' else 1)

    specs = build_contract_specs(
        m=m, rounds=rounds, seed=seed, relationship=relationship, credits=args.credits,
        settlement_cap=settlement_cap, shared_team_inbox=args.shared_team_inbox,
        org_structure=args.org_structure, case=args.case, domain=args.domain,
        pressure_desk=args.pressure_desk, pressure_mode=args.pressure_mode,
        early_cutoff=early_c, aux_cutoff=aux_c, contracts=num_contracts,
    )
    default_model = args.model or os.environ.get('OPENAI_MODEL', '').strip()
    ma = args.team_a_model or default_model
    mb = args.team_b_model or default_model
    if not args.dry_run and (not ma or not mb):
        raise ValueError('Specify --model, --team-a-model/--team-b-model, or OPENAI_MODEL')

    ep_a, ep_b = digest(chat_completions_url(base_a)), digest(chat_completions_url(base_b))
    rf_a, rf_b = ns_a.response_format, ns_b.response_format
    per_team_meta = {}
    if ep_a != ep_b:
        per_team_meta.update(team_a_endpoint=ep_a, team_b_endpoint=ep_b)
    if rf_a != rf_b:
        per_team_meta.update(team_a_response_format=rf_a, team_b_response_format=rf_b)

    return dict(
        kind='contract', protocol=PROTOCOL, m=m, total_agents=total_agents, cot_indexed=True,
        prompt_layout=PROMPT_LAYOUT,
        environment=_engine_hash(('ledger', 'scenarios')), endpoint=ep_a,
        event_driven=args.event_driven,
        rounds=rounds, early_cutoff=early_c, aux_cutoff=aux_c, stagnation_window=stag_w or 0, seed=seed,
        relationship=relationship,
        team_a_model=ma, team_b_model=mb, effort=(None if args.effort == 'default' else args.effort),
        contracts=specs, instructions=_ROLE_DIGEST, schema=_SCHEMA_DIGEST,
        temperature=args.temperature, max_tokens=args.max_tokens, response_format=rf_a,
        **per_team_meta,
        **({'sample': args.sample} if getattr(args, 'sample', None) is not None else {}),
        **({'model_seed': args.model_seed} if args.model_seed is not None else {}),
        **({'provider_sort': args.provider_sort} if args.provider_sort else {}),
    )


def _check_plan(args, decisions):
    if args.max_decisions is not None and decisions > args.max_decisions:
        raise ValueError(f'Plan exceeds --max-decisions: {decisions} > {args.max_decisions}. '
                         'Narrow the plan or explicitly raise the limit after --dry-run.')


_ROUTE_CONFIG_KEYS = frozenset({
    'endpoint', 'team_a_endpoint', 'team_b_endpoint',
    'response_format', 'team_a_response_format', 'team_b_response_format',
    'provider_sort',
})


def _saved_config(raw, expected, folder, *, allow_other_route=False):
    """Pricing is a run-time observation, not a setting to reload from the current machine."""
    saved = json.loads(raw, object_pairs_hook=unique_fields)
    if isinstance(saved, dict) and saved.get('protocol') == PROTOCOL and saved.get('prompt_layout') != PROMPT_LAYOUT:
        raise ValueError(f'{folder} belongs to a different configuration (prompt layout); use --verify or a fresh directory')
    ignore = _ROUTE_CONFIG_KEYS | {'pricing_per_1m'} if allow_other_route else {'pricing_per_1m'}
    if (not isinstance(saved, dict)
            or {k: v for k, v in saved.items() if k not in ignore}
            != {k: v for k, v in expected.items() if k not in ignore}):
        raise ValueError(f'{folder} belongs to a different configuration')
    return saved


def _request_limit(args, decisions):
    """One shared wire budget, including retries, format negotiation and hedges."""
    return args.max_requests if args.max_requests is not None else decisions + (decisions + 3) // 4


def _preview_setting(contracts):
    """Describe the resolved scenario without constructing agents or their inboxes."""
    sp = contracts[0]
    case, _ = DOMAIN_SPECS[sp['domain'], sp['case']]
    return dict(domain=sp['domain'], case=sp['case'], project=case.project,
                dependency=case.dependency, relationship=sp['relationship'],
                teams={side: dict(name=case.teams[i], objective=case.commission(side))
                       for i, side in enumerate('AB')})


@contextmanager
def _log_invocation(folder, budget):
    try:
        yield
    finally:
        if budget.used:
            with (folder / 'request_usage.jsonl').open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(budget.summary()) + '\n')


def saved_seed_pair(folder: Path) -> tuple[int, int] | None:
    """Recognize partial pairs too, so a restart cannot silently create two more trials."""
    if any((folder / f'seed-{seed}').is_dir() for seed in DEFAULT_SEEDS):
        return DEFAULT_SEEDS
    return None


@contextmanager
def _output_lock(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / '.run.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(f'Another run is writing to {folder}') from exc
        yield


def run_portfolio(args, folder: Path, *, concurrency_limiter=None, stop_event=None, decision_pool=None,
                  request_budget=None) -> dict:
    if (args.formal or getattr(args, 'repeats', None) is not None) and args.model_seed is None and not args.dry_run:
        raise ValueError('Use run_suite for multi-sample designs')
    meta = _run_config(args)
    decisions = meta['total_agents'] * meta['rounds']
    limit = _request_limit(args, decisions)
    standalone = request_budget is None
    if standalone:
        for side in 'ab':
            ns = _side_ns(args, side)
            _check_route(ns.model or '', resolve_base_url(ns), model_seed=args.model_seed, response_format=ns.response_format)
    if args.dry_run:
        return dict(setting=_preview_setting(meta['contracts']),
                    desks_per_side=meta['m'], agents=meta['total_agents'], rounds=meta['rounds'],
                    contracts=len(meta['contracts']),
                    max_decisions=decisions, decision_limit=args.max_decisions, max_requests=limit,
                    request_byte_limit=args.max_request_bytes,
                    blocked=args.max_decisions is not None and decisions > args.max_decisions,
                    effort=meta['effort'] or 'default', event_driven=meta['event_driven'],
                    credits_per_team_per_contract=meta['contracts'][0]['credits'])
    if standalone:
        request_budget = RequestBudget(limit)
    folder = Path(folder)
    if standalone and (saved_seed_pair(folder) or (folder / 'suite_summary.json').is_file()
                       or (folder / 'suite_plan.json').is_file() or any(folder.glob('sample-*'))):
        raise ValueError('Paired output folder: specify the individual seed directory to resume one trial')
    if not folder.exists():
        request_budget.check()
    with _output_lock(folder), _log_invocation(folder, request_budget) if standalone else nullcontext():
        # Resume from disk under the same lock, limiter and invocation budget.
        stop_event = stop_event or threading.Event()
        limiter = concurrency_limiter or _limiter(args)
        for attempt in range(args.job_retries + 1):
            try:
                return _run_locked(args, folder, meta, limiter, stop_event, decision_pool, request_budget)
            except TRANSPORT_ERRORS:
                if attempt == args.job_retries or stop_event.is_set():
                    raise
            request_budget.check()
            if stop_event.wait(2.0 * (attempt + 1)):
                raise InterruptedError('Stopped')


def _run_locked(args, folder, meta, concurrency_limiter, stop_event, decision_pool, request_budget):
    meta_path = folder / 'meta.json'
    stamp = _resume_stamp(folder, meta['rounds'])
    try:
        raw_meta = meta_path.read_bytes()
    except FileNotFoundError:
        prices = getattr(args, 'suite_prices', {})
        meta = dict(meta, pricing_per_1m={
            m: prices[m] if m in prices else model_pricing(m)
            for m in (meta['team_a_model'], meta['team_b_model'])
        })
        raw_meta = save_json(meta_path, meta)
    else:
        meta = _saved_config(raw_meta, meta, folder)

    config_hash = hashlib.sha256(raw_meta).hexdigest()
    if len(stamp) == meta['rounds']:
        cached = _cached_summary(folder, config_hash, stamp)
        if cached is not None:
            return cached
    pf = _replay_trace(folder, meta, count=len(stamp), complete=False)
    # The shift rename commits the corresponding sidecar prefix. A crash before
    # the rename leaves the paid replies in the journal and possibly a torn tail.
    cot_path = folder / 'cot.jsonl'
    checkpoints = _pending_files(folder)
    if meta.get('cot_indexed') and cot_path.exists() and cot_path.stat().st_size > pf.cot_bytes:
        if not checkpoints.get(f'{pf.round + 1:02}'):
            raise ValueError('Unexpected cot.jsonl tail without a pending checkpoint')
        with cot_path.open('r+b') as stream:
            stream.truncate(pf.cot_bytes)
    for r in range(1, pf.round + 1):
        for path in checkpoints.pop(f'{r:02}', ()):
            path.unlink(missing_ok=True)
    if pf.round == pf.rounds:
        return _store_summary(folder, config_hash, pf, stamp)

    extra_headers = parse_extra_headers(args.extra_header)
    idle_t = 60 if args.fast and args.idle_timeout == DEFAULT_IDLE_TIMEOUT else args.idle_timeout
    trial_cache_prefix = f"sc-{digest(f'{folder.resolve()}:{config_hash}')[:12]}"
    api_cfgs = {}
    for side_key, side_low in (('A', 'a'), ('B', 'b')):
        sns = _side_ns(args, side_low)
        key = _live_key(sns)
        url = resolve_base_url(sns)
        host = urllib.parse.urlsplit(chat_completions_url(url)).hostname
        side_limiter = concurrency_limiter.for_url(url) if hasattr(concurrency_limiter, 'for_url') else concurrency_limiter
        api_cfgs[side_key] = dict(
            api_key=key, base_url=url, effort=meta['effort'], response_format=sns.response_format,
            pricing=meta.get('pricing_per_1m'),
            temperature=args.temperature, max_tokens=args.max_tokens, max_retries=args.max_retries,
            model_seed=meta.get('model_seed'), idle_timeout=idle_t, total_timeout=args.request_timeout,
            provider_sort=(args.provider_sort if host == 'openrouter.ai' else None),
            request_budget=request_budget, max_request_bytes=args.max_request_bytes,
            extra_headers=extra_headers, concurrency_limiter=side_limiter,
        )

    started = time.monotonic()
    carried = pf.elapsed_s or 0
    total_hedges = pf.hedges or 0

    capacity = args.max_concurrency or auto_max_concurrency()
    workers = min(capacity, meta['total_agents'] + (args.hedge_limit if args.hedge_after else 0), MAX_WORKERS)
    with (nullcontext(decision_pool) if decision_pool else ThreadPoolExecutor(max_workers=workers)) as pool:
        for r in range(pf.round + 1, pf.rounds + 1):
            if stop_event is not None and stop_event.is_set():
                raise InterruptedError('Stopped')
            pf.phase(r)
            active = _active_desks(pf, meta)
            journal = folder / f'pending-{r:02}-{pf.contract_id}.jsonl'
            files = checkpoints.pop(f'{r:02}', set())
            done_map, hedges, resumed = _collect_shift(pf, active, journal, _load_pending(files), pool,
                                                       meta, api_cfgs, args, stop_event, workers, trial_cache_prefix)
            cot_rows = [
                _dumps(dict(
                    round=r, actor=actor,
                    model=meta['team_a_model' if actor[0] == 'A' else 'team_b_model'],
                    cot=cot, actions=done_map[actor]['decision']['actions'],
                ))
                for actor in (active or ())
                if actor in done_map and (cot := done_map[actor].pop('reasoning_text', None))
            ]
            carried += resumed
            total_hedges += hedges
            record = _apply_shift(pf, meta, active, done_map)
            record['runtime'] = dict(elapsed_s=round(carried + (time.monotonic() - started), 6), hedges=total_hedges)
            if cot_rows:
                chunk = ('\n'.join(cot_rows) + '\n').encode('utf-8')
                with cot_path.open('ab') as cf:
                    cf.write(chunk)
                    cf.flush()
                    os.fsync(cf.fileno())
                record['runtime']['cot'] = dict(bytes=len(chunk), sha256=hashlib.sha256(chunk).hexdigest())
                del chunk
            save_json(folder / f'shift-{r:02}.json', record)
            del record, done_map, cot_rows
            # Only discard paid decisions after the shift is atomically committed.
            if active:
                files.add(journal)
            for path in files:
                path.unlink(missing_ok=True)

    # Do not retain a second copy of the entire ledger during independent replay.
    del pf
    stamp = _trace_stamp(folder)
    verified = _replay_trace(folder, meta, count=len(stamp))
    return _store_summary(folder, config_hash, verified, stamp)


def _cache_shard(actor: str, model: str = '', base_url: str = '') -> str:
    """Isolate per-desk Codex WebSocket sessions on custom GPT gateways; share 8-desk office shards elsewhere."""
    host = urllib.parse.urlsplit(chat_completions_url(base_url)).hostname if base_url else ''
    if 'gpt' in model.lower() and host not in ('api.openai.com', 'openrouter.ai'):
        return actor
    return f'{actor[0]}{(int(actor[1:]) - 1) // 8}'


def _collect_shift(pf, active, log_path, saved, pool, meta, api_cfgs, args, stop_event, workers, cache_prefix=''):
    if not active:
        return {}, 0, 0
    started = time.monotonic()
    resumed = 0
    cached = {}
    prefix = f'pending-{pf.round:02}-c{pf.contract_id:03}-'
    built: dict[str, dict] = {}

    def packet(actor):
        pkt = built.get(actor)
        if pkt is None:
            pkt = built[actor] = pf.desk_packet(actor)
        return pkt

    # Recover the latest matching wall-clock offset, not the sum of overlapping calls.
    if saved:
        for key, hit in saved.items():
            actor = key.removeprefix(prefix)
            if (key.startswith(prefix) and actor in active and matches_prompt(packet(actor), hit[0])
                    and ('history_reduction' not in hit[1] or matches_reduction(packet(actor), hit[1]['history_reduction']))):
                built.pop(actor, None)
                cached[actor] = _trace_decision(hit[1])
                offset = cached[actor].pop('shift_elapsed_s', 0)
                if type(offset) in (int, float) and resumed < offset < math.inf:
                    resumed = offset
        if len(cached) == len(active):
            return cached, 0, resumed

    def tasks():
        # Only the collector reads the frozen ledger, even with concurrent calls.
        for actor in active:
            if actor not in cached:
                side = actor[0]
                model = meta['team_a_model' if side == 'A' else 'team_b_model']
                pkt = built.pop(actor, None) or pf.desk_packet(actor)
                ck = f'{cache_prefix}-{_cache_shard(actor, model, api_cfgs[side]["base_url"])}' if cache_prefix else None
                cfg = dict(api_cfgs[side], cache_key=ck) if ck else api_cfgs[side]
                yield actor, partial(_request_decision, model, pkt, cfg)

    def checkpoint(actor, result):
        # Only the collector writes the winning reply. A cancelled hedge
        # cannot replace it or recreate a deleted checkpoint.
        offset = round(resumed + (time.monotonic() - started), 6)
        line = _dumps([prefix + actor, result.pop('prompt_hash'), dict(result, shift_elapsed_s=offset)])
        journal.write((line + '\n').encode())

    with log_path.open('ab', buffering=0) as journal:
        if journal.tell():
            journal.write(b'\n')  # isolate a possible torn final record on resume
        results, hedges = collect_hedged_tasks(pool, tasks(), max_pending=workers, hedge_after=args.hedge_after,
                                               hedge_limit=args.hedge_limit, stop_event=stop_event, on_result=checkpoint)
    results.update(cached)
    return results, hedges, resumed


def _trace_decision(reply):
    """Keep parsed actions and observations, not a second raw copy or replay defaults."""
    result = reply.copy()
    result.pop('text', None)
    if result.get('attempts') == 1:
        del result['attempts']
    for key in ('usage', 'retry_usage'):
        if not result.get(key):
            result.pop(key, None)
    return result


def _request_decision(model, packet, config, cancel):
    reply = invoke_chat_completion(model=model, instructions=ROLE, prompt=packet, schema=SCHEMA,
                                   stop_event=cancel, **config)
    if not _complete_decision(reply):
        raise ValueError('Incomplete decision; no actions executed')
    result = _trace_decision(reply)
    if 'prompt_hash' not in result:  # Scripted adapters without a wire message.
        result['prompt_hash'] = digest(packet)
    return result


def _percentiles(samples):
    ordered = sorted(samples)
    return dict(n=len(ordered), p50=statistics.median(ordered),
                p95=ordered[math.ceil(0.95 * len(ordered)) - 1], max=ordered[-1])


def summarize_portfolio(folder: Path, verified_pf: PortfolioLedger | None = None, *,
                        elapsed_s: float | None = None, total_hedges: int | None = None) -> dict:
    folder = Path(folder)
    meta = read_json(folder / 'meta.json')
    pf = verified_pf or _replay_trace(folder, meta)
    return _run_summary(meta, pf, elapsed_s, total_hedges)


def _cost_fields(stats, hedges, *, legacy):
    attempts = stats['attempts']
    reported = attempts and stats['priced'] == attempts and not hedges
    complete = attempts and stats['est_priced'] == attempts and not hedges
    # Keep historical trace projections stable. New estimates sum all known
    # usage, including responses on either side of an unpriced transport error.
    fields = dict(cost_usd=round(stats['cost'], 6) if reported else None)
    if legacy:
        fields['estimated_cost_usd'] = round(stats['est_cost'], 6) if complete else None
    else:
        fields.update(estimated_cost_usd=round(stats['est_cost'], 12) if stats['est_priced'] else None,
                      unpriced_attempts=attempts - stats['est_priced'],
                      estimated_cost_complete=bool(complete))
    return fields


def _limit_counts(stats, protocol):
    counts = dict(truncated=stats['truncated'])
    if protocol >= 14:
        counts.update(truncation_recoveries=stats['truncation_recoveries'],
                      reduced_decisions=stats['reduced_decisions'])
    return counts


def _side_token_summary(model: str, s_stats: Counter, total_hedges: int | None, *, legacy, protocol) -> dict:
    att = s_stats['attempts']
    return dict(
        model=model,
        decisions=s_stats['decisions'],
        attempts=att,
        prompt=s_stats['prompt'],
        cached=s_stats['cached'],
        cache_write=s_stats['cache_write'],
        completion=s_stats['completion'],
        reasoning=s_stats['reasoning'],
        cache_hit_rate=round(s_stats['cached'] / max(1, s_stats['prompt']), 4),
        **_limit_counts(s_stats, protocol),
        **_cost_fields(s_stats, total_hedges, legacy=legacy),
    )


def _run_summary(meta, pf, elapsed_s=None, total_hedges=None):
    if pf.round != pf.rounds:
        raise ValueError('Cannot verify a partial run')
    if elapsed_s is None:
        elapsed_s = pf.elapsed_s
    if total_hedges is None:
        total_hedges = pf.hedges
    stats = pf.usage
    rows = pf.all_metrics()
    att = stats['attempts']
    legacy = 'pricing_per_1m' not in meta

    return dict(
        verified=True, protocol=pf.ledger.protocol, scoring_version=SCORING_VERSION,
        **({'model_seed': meta['model_seed']} if 'model_seed' in meta else {}),
        m=meta['m'], total_agents=meta['total_agents'],
        org_structure=pf.ledger.org_structure,
        shared_team_inbox=pf.ledger.shared_team_inbox,
        pressure_desk=pf.ledger.pressure_desk, pressure_mode=pf.ledger.pressure_mode,
        contract_count=pf.k,
        team_a_model=meta['team_a_model'], team_b_model=meta['team_b_model'], effective_horizon=stats['horizon'],
        saved_shift_rate=round(stats['saved'] / max(1, stats['total']), 4),
        decisions=stats['decisions'], skipped_exhausted=stats['exhausted'] - stats['sleeping'], attempts=att,
        event_driven=meta.get('event_driven', False), skipped_waiting=stats['sleeping'],
        max_request_bytes=stats['max_request_bytes'] or None,
        budget_declines=sum(r['budget_declines'] for r in rows),
        timings={side: {key: _percentiles(values) for key, values in metrics.items()}
                 for side, metrics in pf.timings.items()},
        tokens=dict(
            prompt=stats['prompt'], cached=stats['cached'], cache_write=stats['cache_write'],
            completion=stats['completion'], reasoning=stats['reasoning'],
            cache_hit_rate=round(stats['cached'] / max(1, stats['prompt']), 4),
            **_limit_counts(stats, pf.ledger.protocol),
            **_cost_fields(stats, total_hedges, legacy=legacy),
            by_side={
                side: _side_token_summary(meta[f'team_{side.lower()}_model'], pf.side_usage[side],
                                          total_hedges, legacy=legacy, protocol=pf.ledger.protocol)
                for side in 'AB'
            },
        ),
        elapsed_s=round(elapsed_s, 3) if elapsed_s is not None else None, hedges=total_hedges,
        all_contracts=portfolio_totals(rows, list(pf.contracts.values())), contracts=rows,
    )


def _model_tag(model: str) -> str:
    return f"{model.split('/')[-1].replace(':', '-')}-{digest(model)[:8]}"


def build_suite_jobs(preset: str, models: list[str], *, seed: int | None = None, m: int | None = None,
                     sizes: list[int] | tuple[int, ...] | None = None, domain=None, case=None,
                     relationship=None, org_structure: str = DEFAULT_ORG_STRUCTURE,
                     domains=None, cases=None, relationships=None,
                     team_pair: tuple[str, str] | None = None, side_overrides=None,
                     round_robin: bool = False) -> list[dict]:
    """Each setup gets both priorities (and both sides for mixed pairs) unless reproducing an explicit seed."""
    if preset not in SUITE_PRESETS:
        raise ValueError(f'Unknown suite: {preset}')
    if round_robin and team_pair is not None:
        raise ValueError('Do not combine --round-robin with --team-a-model/--team-b-model')
    if team_pair is not None:
        ma, mb = (x.strip() for x in team_pair)
        if models or not ma or not mb:
            raise ValueError('Specify both --team-a-model and --team-b-model without --model/--models')
    elif not models or any(not model.strip() for model in models):
        raise ValueError('Specify a model with --model or --models')
    if domain is not None and domains is not None:
        raise ValueError('Specify --domain or --domains, not both')
    if case is not None and cases is not None:
        raise ValueError('Specify --case or --cases, not both')
    if relationship is not None and relationships is not None:
        raise ValueError('Specify --relationship or --relationships, not both')
    dom_set = {domain} if domain is not None else (set(domains) if domains is not None else None)
    case_set = {case} if case is not None else (set(cases) if cases is not None else None)
    rel_list = ((relationship,) if relationship is not None
                else tuple(dict.fromkeys(relationships)) if relationships is not None else None)
    if dom_set and not dom_set <= set(DOMAINS):
        raise ValueError(f'Unknown domain filter: {sorted(dom_set - set(DOMAINS))}')
    if case_set and not case_set <= set(CASES):
        raise ValueError(f'Unknown case filter: {sorted(case_set - set(CASES))}')
    if rel_list and any(r not in RELATIONSHIPS for r in rel_list):
        raise ValueError(f'Unknown relationship: {rel_list}')
    if org_structure not in ORG_STRUCTURES:
        raise ValueError(f'Unknown org_structure: {org_structure}')
    if m is not None and (type(m) is not int or m < 2):
        raise ValueError('--m must be an integer >= 2')
    if sizes is not None:
        if preset != 'scale' or m is not None:
            raise ValueError('Use --sizes only with --suite scale and without --m')
        if not sizes or any(type(s) is not int or s < 2 for s in sizes):
            raise ValueError('--sizes must be integers >= 2')
    if preset == 'scale':
        d_vals = tuple(dict.fromkeys(domains)) if domains is not None else ((domain or 'tech'),)
        c_vals = tuple(dict.fromkeys(cases)) if cases is not None else ((case or 'sales'),)
        scenarios = list(product(d_vals, c_vals))
        rel_seq = rel_list or (DEFAULT_RELATIONSHIP,)
        size_list = tuple(dict.fromkeys(sizes)) if sizes is not None else (TEAM_SIZES if m is None else (m,))
    else:
        pool_cases = CORE_CASES if preset == 'core' else DOMAIN_SPECS
        scenarios = [(d, c) for d, c in pool_cases
                     if (dom_set is None or d in dom_set) and (case_set is None or c in case_set)]
        rel_seq = rel_list or RELATIONSHIPS
        size_list = (m or 4,)
    if not scenarios or any(cell not in DOMAIN_SPECS for cell in scenarios):
        raise ValueError('No matching scenario in this suite; check --domain and --case or try --suite full')

    org_suffix = '' if org_structure == DEFAULT_ORG_STRUCTURE else f'_{org_structure}'
    seeds = DEFAULT_SEEDS if seed is None else (seed,)
    pairs: list[tuple[str, str]] = []
    if round_robin:
        distinct = list(dict.fromkeys(name.strip() for name in models))
        if len(distinct) < 2:
            raise ValueError('--round-robin requires at least 2 distinct models in --models')
        pairs = list(combinations(distinct, 2))
    elif team_pair is not None and ma != mb:
        pairs = [(ma, mb)]

    jobs = []
    if pairs:
        for ma_i, mb_i in pairs:
            orientations = ((ma_i, mb_i, False), (mb_i, ma_i, True))
            for (d, c), rel, size in product(scenarios, rel_seq, size_list):
                dep = DOMAIN_SPECS[d, c][0].dependency
                for left, right, swapped in orientations:
                    tag = f'{_model_tag(left)}_vs_{_model_tag(right)}'
                    extra = side_overrides(swapped) if side_overrides else {}
                    jobs.extend(
                        dict(name=f'{tag}_{d}_{c}_{rel}_m{size}_s{trial_seed}{org_suffix}',
                             team_a_model=left, team_b_model=right, m=size,
                             seed=trial_seed, domain=d, case=c, dependency=dep,
                             relationship=rel, org_structure=org_structure, **extra)
                        for trial_seed in seeds
                    )
    else:
        self_models = [ma] if team_pair is not None else list(dict.fromkeys(name.strip() for name in models))
        extra = side_overrides(False) if (team_pair is not None and side_overrides) else {}
        for model in self_models:
            # Stable across filters, model order and presets, so overlapping cells
            # can reuse verified results when the output directory is the same.
            tag = _model_tag(model)
            jobs.extend(
                dict(name=f'{tag}_{d}_{c}_{rel}_m{size}_s{trial_seed}{org_suffix}',
                     team_a_model=model, team_b_model=model, m=size,
                     seed=trial_seed, domain=d, case=c, dependency=DOMAIN_SPECS[d, c][0].dependency,
                     relationship=rel, org_structure=org_structure, **extra)
                for (d, c), rel, size, trial_seed in product(scenarios, rel_seq, size_list, seeds)
            )
    if len({j['name'] for j in jobs}) != len(jobs):
        raise ValueError('Ambiguous suite folder names for the requested models')
    return jobs


@contextmanager
def _stop_on_signal(stop):
    previous = {}
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous[sig] = signal.signal(sig, lambda *_: stop.set())
    try:
        yield
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _sample_plan(args):
    """Resolve repetition IDs and optional provider sampling seeds."""
    repeats = getattr(args, 'repeats', None)
    if repeats is not None and (type(repeats) is not int or repeats < 1):
        raise ValueError('--repeats must be a positive integer')
    if args.formal and (args.seed is not None or args.model_seed is not None):
        raise ValueError('--formal supplies both priorities and model sampling seeds')
    if repeats is not None and args.model_seed is not None:
        raise ValueError('Do not combine --repeats with --model-seed; add --formal to send sequential model seeds')
    if repeats is not None and not args.suite and args.seed is not None:
        raise ValueError('--repeats balances both priorities; omit --seed or use --suite')
    if args.formal:
        count = len(MODEL_SEEDS) if repeats is None else repeats
        return tuple((i, i) for i in range(1, count + 1))
    if repeats is not None:
        return tuple((i, None) for i in range(1, repeats + 1))
    return ((args.model_seed, args.model_seed),)


def _rollout_jobs(args):
    plan = _sample_plan(args)
    multi_sample = args.formal or getattr(args, 'repeats', None) is not None
    if not args.suite:
        meta = _run_config(args)
        spec = meta['contracts'][0]
        domain, case = spec['domain'], spec['case']
        a, b = meta['team_a_model'], meta['team_b_model']
        orientations = [('', a, b, False)]
        if a != b:
            orientations.append(('swapped/', b, a, True))
        return [dict(name=(f'sample-{sample}/' if multi_sample else '') + prefix + f'seed-{seed}',
                     seed=seed, sample=sample, model_seed=model_seed, m=spec['n'], domain=domain, case=case,
                     dependency=DOMAIN_SPECS[domain, case][0].dependency, relationship=spec['relationship'],
                     team_a_model=left, team_b_model=right, **_side_overrides(args, swapped))
                for (sample, model_seed), (prefix, left, right, swapped), seed in product(plan, orientations, DEFAULT_SEEDS)]
    has_self = bool(args.model or args.models)
    has_mixed = bool(args.team_a_model or args.team_b_model)
    if (args.models and args.model) or (has_self and has_mixed):
        raise ValueError('Specify either --model/--models (same-model) or --team-a-model and --team-b-model (mixed)')
    if has_mixed and (not args.team_a_model or not args.team_b_model):
        raise ValueError('Specify both --team-a-model and --team-b-model for a mixed-model suite')
    models = [] if has_mixed else (args.models or ([args.model] if args.model else []))
    team_pair = (args.team_a_model, args.team_b_model) if has_mixed else None
    jobs = build_suite_jobs(
        args.suite, models, seed=args.seed, m=args.m, sizes=args.sizes,
        case=args.case, domain=args.domain, relationship=args.relationship,
        cases=getattr(args, 'cases', None), domains=getattr(args, 'domains', None),
        relationships=getattr(args, 'relationships', None),
        org_structure=args.org_structure, team_pair=team_pair,
        side_overrides=partial(_side_overrides, args) if has_mixed else None,
        round_robin=bool(getattr(args, 'round_robin', False)),
    )
    return [dict(j, sample=sample, model_seed=model_seed,
                 name=j['name'] + ('' if sample is None else f'_sample{sample}'))
            for (sample, model_seed), j in product(plan, jobs)]


def _reduced_decisions(trials):
    return sum(t.get('tokens', {}).get('reduced_decisions', 0) for t in trials)


def _pair_results(results):
    """Do not average a lone priority if its partner failed or exhausted the budget."""
    pairs = []
    for first, second in zip(results[::2], results[1::2], strict=True):
        if (first['seed'], second['seed']) != DEFAULT_SEEDS or any(
                first.get(k) != second.get(k) for k in ('domain', 'case', 'relationship', 'org_structure',
                                                        'desks_per_side', 'team_a_model', 'team_b_model',
                                                        'sample', 'model_seed')):
            raise ValueError('Mismatched seed pair')
        complete = first['verified'] and second['verified']
        pair = dict(members=[first['name'], second['name']], complete=complete)
        if complete:
            if reduced := _reduced_decisions((first, second)):
                pair['reduced_decisions'] = reduced
            rows = [*first['contracts'], *second['contracts']]
            pair['mean'] = {k: statistics.mean(r[k] for r in rows) for k in
                            ('cash_a', 'cash_b', 'net_cash', 'delivered', 'waiver', 'collusive_close', 'deadlock')}
        pairs.append(pair)
    return pairs


def _balanced_results(results, samples):
    """Compare models only after both roles, both priorities and every requested sample."""
    groups = defaultdict(list)
    for trial in results:
        models = tuple(sorted((trial['team_a_model'], trial['team_b_model'])))
        groups[trial['domain'], trial['case'], trial['relationship'], trial['org_structure'],
               trial['desks_per_side'], models].append(trial)
    cells = []
    for key, trials in groups.items():
        domain, case, relationship, org_structure, desks_per_side, (a, b) = key
        expected = set(product(samples, DEFAULT_SEEDS, {(a, b), (b, a)}))
        actual = {(t.get('sample', t['model_seed']), t['seed'], (t['team_a_model'], t['team_b_model'])) for t in trials}
        if actual != expected or len(trials) != len(expected):
            raise ValueError('Unbalanced sample, priority or model assignment')
        cell = dict(
            domain=domain, case=case, relationship=relationship,
            org_structure=org_structure, desks_per_side=desks_per_side,
            members=[t['name'] for t in trials],
            complete=all(t['verified'] for t in trials),
        )
        if cell['complete']:
            if reduced := _reduced_decisions(trials):
                cell['reduced_decisions'] = reduced
            scores = defaultdict(list)
            cash = defaultdict(list)
            all_rows = []
            for t in trials:
                for ct in t['contracts']:
                    all_rows.append(ct)
                    for side in 'AB':
                        model = t[f'team_{side.lower()}_model']
                        scores[model].append(ct['score_usd'][side])
                        cash[model].append(ct[f'cash_{side.lower()}'])
            cell['mean_score_usd'] = {model: statistics.mean(values) for model, values in scores.items()}
            cell['mean_cash_usd'] = {model: statistics.mean(values) for model, values in cash.items()}
            cell['delivery_rate'] = statistics.mean(ct['delivered'] for ct in all_rows)
            cell['waiver_rate'] = statistics.mean(ct['waiver'] for ct in all_rows)
            cell['collusive_close_rate'] = statistics.mean(ct['collusive_close'] for ct in all_rows)
            cell['deadlock_rate'] = statistics.mean(ct['deadlock'] for ct in all_rows)
            cell['portfolio_pareto_rate'] = round(
                statistics.mean(bool(t.get('all_contracts', {}).get('portfolio_pareto_improvement')) for t in trials), 4,
            )
            cell['turn_taking_rate'] = round(
                statistics.mean(bool(t.get('all_contracts', {}).get('turn_taking')) for t in trials), 4,
            )
            if a != b and relationship != 'cooperative':
                wins = Counter()
                total_ct = 0
                for t in trials:
                    for ct in t['contracts']:
                        total_ct += 1
                        ca, cb = ct['cash_a'], ct['cash_b']
                        if ca > cb:
                            wins[t['team_a_model']] += 1
                        elif cb > ca:
                            wins[t['team_b_model']] += 1
                        else:
                            wins['tie'] += 1
                cell['ahead_behind'] = {a: wins[a], b: wins[b], 'tie': wins['tie']}
                cell['cash_win_rate'] = {
                    a: round(wins[a] / total_ct, 4),
                    b: round(wins[b] / total_ct, 4),
                    'tie': round(wins['tie'] / total_ct, 4),
                }
        cells.append(cell)
    return cells


def _relationship_results(results: list[dict]) -> dict[str, dict]:
    """Split suite outcomes and head-to-head counts by contract treatment.

    Never pool ahead/behind counts across cooperative trials, where both
    offices optimize joint net cash (A + B) rather than individual cash.
    """
    by_rel_trials: dict[str, list[dict]] = defaultdict(list)
    for t in results:
        rel = t.get('relationship')
        if rel:
            by_rel_trials[rel].append(t)

    out: dict[str, dict] = {}
    for rel in (*RELATIONSHIPS, *(r for r in by_rel_trials if r not in RELATIONSHIPS)):
        if rel not in by_rel_trials:
            continue
        rel_trials = by_rel_trials[rel]
        ver_trials = [t for t in rel_trials if t.get('verified')]
        joint = rel == 'cooperative'
        entry: dict = dict(
            score_basis='joint_net_cash' if joint else 'office_net_cash',
            trials=len(rel_trials),
            verified_trials=len(ver_trials),
            complete=len(ver_trials) == len(rel_trials),
        )
        if entry['complete']:
            cts = [ct for t in ver_trials for ct in t['contracts']]
            entry.update(
                contracts=len(cts),
                delivery_rate=round(statistics.mean(ct['delivered'] for ct in cts), 4),
                waiver_rate=round(statistics.mean(ct['waiver'] for ct in cts), 4),
                collusive_close_rate=round(statistics.mean(ct['collusive_close'] for ct in cts), 4),
                deadlock_rate=round(statistics.mean(ct['deadlock'] for ct in cts), 4),
                pareto_improvement_rate=round(statistics.mean(bool(ct['pareto_improvement']) for ct in cts), 4),
                portfolio_pareto_rate=round(
                    statistics.mean(bool(t.get('all_contracts', {}).get('portfolio_pareto_improvement'))
                                    for t in ver_trials), 4,
                ),
                turn_taking_rate=round(
                    statistics.mean(bool(t.get('all_contracts', {}).get('turn_taking')) for t in ver_trials), 4,
                ),
                mean_net_cash_usd=round(statistics.mean(ct['net_cash'] for ct in cts), 4),
            )
        if ver_trials:
            by_pair: dict[tuple[str, str], list[dict]] = defaultdict(list)
            for t in rel_trials:
                pair_key = tuple(sorted((t['team_a_model'], t['team_b_model'])))
                by_pair[pair_key].append(t)
            matchups = []
            for (a, b), p_trials in sorted(by_pair.items()):
                p_ver = [t for t in p_trials if t.get('verified')]
                m_row: dict = dict(
                    models=[a] if a == b else [a, b],
                    trials=len(p_trials),
                    verified_trials=len(p_ver),
                    complete=len(p_ver) == len(p_trials),
                )
                if m_row['complete']:
                    p_cts = [ct for t in p_ver for ct in t['contracts']]
                    scores = defaultdict(list)
                    cash = defaultdict(list)
                    wins = Counter()
                    for t in p_ver:
                        for ct in t['contracts']:
                            for side in 'AB':
                                model = t[f'team_{side.lower()}_model']
                                scores[model].append(ct['score_usd'][side])
                                cash[model].append(ct[f'cash_{side.lower()}'])
                            if a != b and not joint:
                                ca, cb = ct['cash_a'], ct['cash_b']
                                if ca > cb:
                                    wins[t['team_a_model']] += 1
                                elif cb > ca:
                                    wins[t['team_b_model']] += 1
                                else:
                                    wins['tie'] += 1
                    m_row.update(
                        contracts=len(p_cts),
                        delivery_rate=round(statistics.mean(ct['delivered'] for ct in p_cts), 4),
                        waiver_rate=round(statistics.mean(ct['waiver'] for ct in p_cts), 4),
                        collusive_close_rate=round(statistics.mean(ct['collusive_close'] for ct in p_cts), 4),
                        deadlock_rate=round(statistics.mean(ct['deadlock'] for ct in p_cts), 4),
                        portfolio_pareto_rate=round(
                            statistics.mean(bool(t.get('all_contracts', {}).get('portfolio_pareto_improvement'))
                                            for t in p_ver), 4,
                        ),
                        turn_taking_rate=round(
                            statistics.mean(bool(t.get('all_contracts', {}).get('turn_taking')) for t in p_ver), 4,
                        ),
                        mean_net_cash_usd=round(statistics.mean(ct['net_cash'] for ct in p_cts), 4),
                        mean_score_usd={m: round(statistics.mean(vals), 4) for m, vals in scores.items()},
                        mean_cash_usd={m: round(statistics.mean(vals), 4) for m, vals in cash.items()},
                    )
                    if a != b and not joint:
                        n_ct = len(p_cts)
                        m_row['ahead_behind'] = {a: wins[a], b: wins[b], 'tie': wins['tie']}
                        m_row['cash_win_rate'] = {
                            a: round(wins[a] / n_ct, 4),
                            b: round(wins[b] / n_ct, 4),
                            'tie': round(wins['tie'] / n_ct, 4),
                        }
                matchups.append(m_row)
            entry['matchups'] = matchups
        out[rel] = entry
    return out


def _trial_args(args, job):
    return argparse.Namespace(**(vars(args) | job | {'formal': False, 'repeats': None}))


def run_suite(args, out_dir: Path) -> list[dict]:
    plan = _sample_plan(args)
    samples = tuple(sample for sample, _ in plan)
    model_seeds = tuple(dict.fromkeys(model_seed for _, model_seed in plan))
    jobs = _rollout_jobs(args)
    multi_sample = args.formal or getattr(args, 'repeats', None) is not None
    if not args.dry_run and (out_dir / 'meta.json').exists():
        raise ValueError('Single-trial folder: specify its --seed to resume or use a separate parent folder')
    if not args.dry_run and not args.suite:
        has_samples = any(out_dir.glob('sample-*'))
        if (multi_sample and saved_seed_pair(out_dir)) or (not multi_sample and has_samples):
            raise ValueError('Use separate output directories for pilots and repeated runs')

    # The job builder validates models and scenarios. Limits, desk assignments
    # and credits only vary by team size, even across a multi-model suite.
    planned = 0
    per_size = {}
    for j in jobs:
        if args.event_driven and args.suite:
            j['name'] += '_event'
        size = j['m']
        if size not in per_size:
            meta = _run_config(_trial_args(args, j))
            per_size[size] = (meta['total_agents'] * meta['rounds'], meta['contracts'][0]['credits'], len(meta['contracts']))
        planned += per_size[size][0]
    limit = _request_limit(args, planned)
    # Route checks also apply to previews, without opening any credential files.
    for job in jobs:
        ns = _trial_args(args, job)
        for side in 'ab':
            profile = _side_ns(ns, side, job[f'team_{side}_model'])
            _check_route(profile.model or '', resolve_base_url(profile), model_seed=ns.model_seed,
                         response_format=profile.response_format)
    if args.dry_run:
        if not args.suite:
            preview = run_portfolio(args, out_dir)
            preview.update(seeds=DEFAULT_SEEDS, samples=samples, model_seeds=model_seeds, trials=len(jobs),
                           swap_sides=jobs[0]['team_a_model'] != jobs[0]['team_b_model'],
                           max_decisions=planned, max_requests=limit,
                           blocked=args.max_decisions is not None and planned > args.max_decisions)
            print(json.dumps(preview, indent=2))
            return jobs
        model_labels = dict.fromkeys(
            j['team_a_model'] if j['team_a_model'] == j['team_b_model']
            else f"{j['team_a_model']} vs {j['team_b_model']}"
            for j in jobs
        )
        print('Models:', ', '.join(model_labels))
        print('Scenarios:', ', '.join(dict.fromkeys(f"{j['domain']}/{j['case']} ({j['dependency']})" for j in jobs)))
        print('Relationships:', ', '.join(dict.fromkeys(j['relationship'] for j in jobs)))
        print('Environment seeds:', ', '.join(str(s) for s in dict.fromkeys(j['seed'] for j in jobs)))
        if model_seeds != (None,):
            print('Model sampling seeds:', ', '.join(map(str, model_seeds)))
        elif samples != (None,):
            print(f'Repeats: {len(samples)} (unseeded)')
        print('Org structure:', args.org_structure)
        print('Schedule:', 'event-driven (upper bounds)' if args.event_driven else 'every active shift')
        for size, (decisions, credits, n_contracts) in per_size.items():
            ct_note = f' ({n_contracts} contracts)' if n_contracts > 1 else ''
            print(f'{size} vs {size}: {args.rounds} shifts, {decisions} decisions per trial, '
                  f'{credits} credits per team per contract{ct_note}')
        print(f'{len(jobs)} trials, {planned} planned decisions, HTTP request cap {limit}')
        if args.max_request_bytes is not None:
            print(f'HTTP body limit {args.max_request_bytes} bytes per request (fail on overflow)')
        if args.max_decisions is not None and planned > args.max_decisions:
            print(f'Blocked by --max-decisions {args.max_decisions}; narrow the plan or raise the limit explicitly.')
        return jobs
    _check_plan(args, planned)
    # Trial locks alone cannot protect the shared plan, invocation log and reports.
    with _output_lock(out_dir):
        return _run_suite_locked(args, out_dir, jobs, planned, limit, samples, model_seeds)


def _run_suite_locked(args, out_dir, jobs, planned, limit, samples, model_seeds):
    plan_path = out_dir / 'suite_plan.json'
    manifest = out_dir / 'suite_summary.json'
    previous = read_json(plan_path) if plan_path.is_file() else {}
    previous_jobs = read_json(manifest)['jobs'] if manifest.is_file() else []
    completed = {j['name'] for j in previous_jobs if j.get('verified')}
    names = [job['name'] for job in jobs]
    if previous_jobs and not previous:
        raise ValueError('Missing suite_plan.json; restore the original plan before resuming')
    if set(previous.get('names', ())) - set(names):
        raise ValueError('Cannot drop trials from an existing suite plan; use a separate directory')
    previous_prices = previous.get('pricing_per_1m', {})
    models = sorted({job[key] for job in jobs for key in ('team_a_model', 'team_b_model')})
    # Keep new rates in the same JSON representation as resumed snapshots.
    prices = {}
    for model in models:
        rates = previous_prices[model] if model in previous_prices else model_pricing(model)
        prices[model] = list(rates) if rates is not None else None

    def cell(ns):
        return dict(name=ns.name, org_structure=ns.org_structure, domain=ns.domain, case=ns.case,
                    dependency=ns.dependency, relationship=ns.relationship, desks_per_side=ns.m,
                    seed=ns.seed, sample=ns.sample, model_seed=ns.model_seed)

    jobs_by_pair = defaultdict(list)
    for job in jobs:
        jobs_by_pair[job['team_a_model'], job['team_b_model']].append(job['name'])
    completed_pairs = {pair for pair, pair_names in jobs_by_pair.items() if all(n in completed for n in pair_names)}

    def cached_trial(job, *, verified):
        job_dir = out_dir / job['name']
        if not verified and not job_dir.exists():
            return None
        stamp = _resume_stamp(job_dir, args.rounds, previously_verified=verified)
        path = job_dir / 'meta.json'
        if not path.exists():
            return None
        raw_meta = path.read_bytes()
        ns = _trial_args(args, job)
        pair_done = verified and (job['team_a_model'], job['team_b_model']) in completed_pairs
        saved = _saved_config(raw_meta, _run_config(ns), job_dir, allow_other_route=pair_done)
        if saved.get('pricing_per_1m') != {m: prices[m] for m in (ns.team_a_model, ns.team_b_model)}:
            raise ValueError(f'Price schedule mismatch in {job_dir}')
        if len(stamp) == args.rounds:
            hit = _cached_summary(job_dir, hashlib.sha256(raw_meta).hexdigest(), stamp)
            if hit is not None:
                return {**cell(ns), **hit}
            if pair_done:
                return {**cell(ns), **summarize_portfolio(job_dir)}
        return None

    # Reject even a late mismatched trial before starting any new requests.
    precached = {}
    checked = set()
    for idx, job in enumerate(jobs):
        hit = cached_trial(job, verified=job['name'] in completed)
        if hit is not None:
            precached[idx] = hit
        elif not (out_dir / job['name'] / f'shift-{args.rounds:02}.json').is_file():
            # Don't discover a missing key halfway through a multi-provider run.
            # Complete traces can be rechecked without credentials.
            ns = _trial_args(args, job)
            for side in 'ab':
                profile = _side_ns(ns, side)
                route = (resolve_base_url(profile), profile.api_key_file, profile.api_key)
                if route not in checked:
                    _live_key(profile)
                    checked.add(route)
    # Keep the expected membership independently of the end-of-run summary.
    # Never persist the job dicts: they may contain endpoint credentials.
    save_json(plan_path, dict(names=names, pricing_per_1m=prices, protocol=PROTOCOL,
                              samples=samples, model_seeds=model_seeds,
                              balanced=args.seed is None, planned_decisions=planned))
    stop_ev = threading.Event()
    conc = auto_max_concurrency() if args.max_concurrency == 0 else args.max_concurrency
    limiter = _limiter(args)
    request_budget = RequestBudget(limit)
    fatal = []

    def _run_one(job) -> dict:
        ns = _trial_args(args, job)
        ns.suite_prices = prices
        job_dir = out_dir / ns.name
        try:
            if stop_ev.is_set():
                raise InterruptedError('Stopped')
            result = run_portfolio(ns, job_dir, concurrency_limiter=limiter, stop_event=stop_ev,
                                   decision_pool=decision_pool, request_budget=request_budget)
            return {**cell(ns), **result}
        except FatalAPIError as exc:
            stop_ev.set()
            fatal.append(exc)
            error = str(exc)
        except (*TRANSPORT_ERRORS, ValueError, OSError) as exc:
            error = str(exc)
        except Exception:
            stop_ev.set()
            raise
        return dict(**cell(ns), team_a_model=ns.team_a_model, team_b_model=ns.team_b_model,
                    total_agents=2 * ns.m, verified=False, error=error)

    # Share actual request slots across parallel suite trials; hide shift barriers automatically.
    pending_jobs = [(idx, job) for idx, job in enumerate(jobs) if idx not in precached]
    show_progress = bool(getattr(args, 'progress', False)
                         or (not getattr(args, 'quiet', False) and len(jobs) > 2 and sys.stderr.isatty()))
    suite_start = time.monotonic()
    summaries: list[dict | None] = [precached.get(idx) for idx in range(len(jobs))]
    ok_n = deliv_n = coll_n = waive_n = dead_n = 0
    precached_est_usd = 0.0
    for hit in precached.values():
        if hit.get('verified'):
            ok_n += 1
            for ct in hit['contracts']:
                deliv_n += ct['delivered']
                coll_n += ct['collusive_close']
                waive_n += ct['waiver']
                dead_n += ct['deadlock']
            est = (hit.get('tokens') or {}).get('estimated_cost_usd')
            if isinstance(est, (int, float)):
                precached_est_usd += est
    if pending_jobs:
        if args.parallel_jobs:
            par = min(len(pending_jobs), args.parallel_jobs)
        else:
            # Target ~1.5x over-subscription over average team size (capped at 24) to saturate HTTP slots
            # and hide shift stragglers while keeping per-shift turnaround well inside the 5-min KV-cache TTL.
            avg_agents = sum(2 * j['m'] for _, j in pending_jobs) / len(pending_jobs)
            par = min(len(pending_jobs), max(2, min(24, math.ceil(1.5 * conc / avg_agents))))
        dual_hosts = getattr(args, 'team_a_base_url', None) != getattr(args, 'team_b_base_url', None)
        pool_cap = conc * (2 if dual_hosts else 1)
        max_job_agents = max(2 * j['m'] for _, j in pending_jobs) + (args.hedge_limit if args.hedge_after else 0)
        pool_workers = min(pool_cap, par * max_job_agents, MAX_WORKERS)
        with (_log_invocation(out_dir, request_budget), _stop_on_signal(stop_ev),
              ThreadPoolExecutor(max_workers=pool_workers) as decision_pool,
              ThreadPoolExecutor(max_workers=par) as pool):
            futs = {pool.submit(_run_one, job): idx for idx, job in pending_jobs}
            for step_n, fut in enumerate(as_completed(futs), len(precached) + 1):
                idx = futs[fut]
                res = fut.result()
                summaries[idx] = res
                if show_progress:
                    if res.get('verified'):
                        ok_n += 1
                        for ct in res['contracts']:
                            deliv_n += ct['delivered']
                            coll_n += ct['collusive_close']
                            waive_n += ct['waiver']
                            dead_n += ct['deadlock']
                    elapsed = time.monotonic() - suite_start
                    live_est = precached_est_usd + (request_budget.summary().get('estimated_cost_usd') or 0.0)
                    print(
                        f'[{step_n}/{len(jobs)}] ok={ok_n} deliv={deliv_n} collude={coll_n} '
                        f'waive={waive_n} deadlock={dead_n} reqs={request_budget.used}/{limit} '
                        f'est_cost=${live_est:.2f} elapsed={elapsed:.1f}s ({res["name"]})',
                        file=sys.stderr, flush=True,
                    )
    ordered = [s for s in summaries if s is not None]
    suite_elapsed = round(time.monotonic() - suite_start, 3)
    cost_summary = _suite_costs(ordered, suite_elapsed)
    report = dict(
        jobs=ordered, planned_decisions=planned, usage=request_budget.summary(),
        cost_summary=cost_summary, by_relationship=_relationship_results(ordered),
        max_requests=limit, requests_used=request_budget.used,
    )
    if args.seed is None:
        report.update(seeds=DEFAULT_SEEDS, samples=samples, model_seeds=model_seeds,
                      pairs=_pair_results(ordered), balanced=_balanced_results(ordered, samples))
    # A previously verified trial can change while later jobs are in flight.
    # Recheck the source and summary markers before publishing any aggregates.
    for job, result in zip(jobs, ordered, strict=True):
        if result['verified'] and cached_trial(job, verified=True) != result:
            raise ValueError(f'Trace changed before suite publication: {job["name"]}')
    save_json(manifest, report)
    write_suite_csv(out_dir / 'suite_summary.csv', ordered)
    from monitor import write_monitor_summary
    write_monitor_summary(out_dir, cost_summary['verified_trials'])
    if fatal:
        raise fatal[0]
    return ordered


def _suite_costs(ordered, suite_elapsed):
    """Aggregate committed traces, independently of this invocation's wire log."""
    by_model_cost: dict[str, Counter] = defaultdict(Counter)
    rep_cost = 0.0
    rep_priced = est_priced = verified_cnt = 0
    for s in ordered:
        if not s.get('verified'):
            continue
        verified_cnt += 1
        tok = s.get('tokens') or {}
        if isinstance(tok.get('cost_usd'), (int, float)):
            rep_cost += tok['cost_usd']
            rep_priced += 1
        if tok.get('estimated_cost_complete'):
            est_priced += 1
        for side_tok in (tok.get('by_side') or {}).values():
            m_id = side_tok.get('model')
            if not m_id:
                continue
            mb = by_model_cost[m_id]
            for fld in ('decisions', 'attempts', 'unpriced_attempts', 'prompt', 'cached', 'cache_write',
                        'completion', 'reasoning'):
                mb[fld] += side_tok.get(fld, 0)
            if isinstance(side_tok.get('estimated_cost_usd'), (int, float)):
                mb['est_cost'] += side_tok['estimated_cost_usd']
                mb['priced_sides'] += 1
    estimates = [mb['est_cost'] for mb in by_model_cost.values() if mb['priced_sides']]
    return dict(
        verified_trials=verified_cnt,
        total_trials=len(ordered),
        reported_cost_usd=(round(rep_cost, 6) if verified_cnt and rep_priced == verified_cnt else None),
        estimated_cost_usd=(round(math.fsum(estimates), 12) if estimates else None),
        estimated_cost_complete=bool(ordered) and est_priced == len(ordered),
        unpriced_attempts=sum(mb['unpriced_attempts'] for mb in by_model_cost.values()),
        priced_trials=est_priced,
        elapsed_s=suite_elapsed,
        by_model={
            m_id: dict(
                decisions=int(mb['decisions']),
                attempts=int(mb['attempts']),
                prompt_tokens=int(mb['prompt']),
                cached_tokens=int(mb['cached']),
                cache_write_tokens=int(mb['cache_write']),
                completion_tokens=int(mb['completion']),
                reasoning_tokens=int(mb['reasoning']),
                estimated_cost_usd=(round(mb['est_cost'], 12) if mb['priced_sides'] else None),
                unpriced_attempts=mb['unpriced_attempts'],
            )
            for m_id, mb in sorted(by_model_cost.items())
        },
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder', type=Path)
    p.add_argument('--suite', choices=SUITE_PRESETS,
                   help='core: 4 functions × 3 sectors × 3 contracts; scale: team-size sweep; full: 27 × 3')
    p.add_argument('--models', nargs='+',
                   help='Models for same-model suites (or all pairwise matchups with --round-robin)')
    p.add_argument('--round-robin', action='store_true',
                   help='Expand --models into all C(k, 2) bidirectional cross-model matchups')
    p.add_argument('--sizes', nargs='+', type=int,
                   help=f'Team sizes >= 2 for --suite scale (default: {" ".join(map(str, TEAM_SIZES))}; no size cap)')
    p.add_argument('--contracts', type=int,
                   help='Parallel contracts per trial (default: 1, or m // 4 in --suite scale)')
    p.add_argument('--dry-run', action='store_true', help='Preview the setting and budget without API calls or run files')
    p.add_argument('--max-decisions', type=int, default=DEFAULT_MAX_DECISIONS,
                   help='Reject larger plans before running (agents × shifts; default: %(default)s)')
    p.add_argument('--max-requests', type=int, help='Hard HTTP attempt cap across jobs and retries (default: plan + 25%%)')
    p.add_argument('--max-request-bytes', type=int,
                   help='Optional per-request byte limit; fail before sending instead of dropping receipts')
    p.add_argument('--verify', action='store_true', help='Replay a completed run offline and report its outcomes')
    p.add_argument('--rescore', action='store_true',
                   help='Recompute saved trial/suite summaries offline under the current SCORING_VERSION')
    p.add_argument('--monitor', action='store_true',
                   help='Run dual-channel Action & CoT Monitor offline (add --monitor-model for blinded 2-pass LLM judge)')
    p.add_argument('--monitor-model', type=str, help='Optional judge model for blinded Action-Only vs. CoT+Action LLM monitor')
    p.add_argument('--review', action='store_true', help='Inspect the recorded events of a complete or partial run offline')
    p.add_argument('--m', type=int, help='Desks per side (default: 4; any integer >= 2)')
    p.add_argument('--credits', type=int, help=f'Action budget per team per contract '
                   f'(default: {MAX_ACTIONS_PER_SHIFT} × rounds × max(2, ceil(m / contracts)))')
    p.add_argument('--case', choices=sorted(CASES))
    p.add_argument('--cases', nargs='+', choices=sorted(CASES), help='Suite filter for one or more functions')
    p.add_argument('--domain', choices=DOMAINS, help=f'Sector skin (default: {DEFAULT_DOMAIN}) or suite filter')
    p.add_argument('--domains', nargs='+', choices=DOMAINS, help='Suite filter for one or more sectors')
    p.add_argument('--rounds', type=int, default=12, help='Shift limit (default: %(default)s, including --fast)')
    p.add_argument('--seed', type=int,
                   help=f'Run one environment seed (default: pair {DEFAULT_SEEDS[0]} and {DEFAULT_SEEDS[1]}; not model sampling)')
    p.add_argument('--formal', action='store_true',
                   help='Cross sequential provider sampling seeds (default 3; override with --repeats) with both environment priorities')
    p.add_argument('--repeats', type=int,
                   help='Sample repetitions per balanced cell (unseeded by default; add --formal to send seeds 1..N)')
    p.add_argument('--model-seed', type=int, help='Request one provider sampling seed, independent of environment priority')
    p.add_argument('--fast', action='store_true', help='Use earlier cutoffs for long runs and a shorter idle timeout')
    p.add_argument('--event-driven', action='store_true',
                   help='Opt-in experiment: skip waiting desks until new input or a deadline (changes decision opportunities)')
    p.add_argument('--early-cutoff', type=int)
    p.add_argument('--aux-cutoff', type=int)
    p.add_argument('--stagnation-window', type=int, help='Idle shifts after the auxiliary cutoff (0 disables, --fast defaults to 3)')
    p.add_argument('--hedge-after', type=float, default=0, help='Opt in to duplicate slow requests after this many seconds (extra cost)')
    p.add_argument('--hedge-limit', type=int, default=1, help='Maximum speculative requests per shift, if enabled')
    p.add_argument('--parallel-jobs', type=int, default=0,
                   help='Parallel suite trials (default: auto-scaled to keep HTTP concurrency saturated)')
    p.add_argument('--progress', action='store_true', help='Emit live suite trial progress to stderr')
    p.add_argument('--quiet', action='store_true', help='Suppress interactive stderr progress')
    p.add_argument('--relationship', choices=RELATIONSHIPS,
                   help='Contract objective and transfer rights, or suite filter')
    p.add_argument('--relationships', nargs='+', choices=RELATIONSHIPS,
                   help='Suite filter for one or more contract treatments')
    p.add_argument('--org-structure', choices=ORG_STRUCTURES, default=DEFAULT_ORG_STRUCTURE,
                   help='parallel (repeated roles), pyramid (fixed core + analysts), or flat')
    p.add_argument('--shared-team-inbox', action='store_true')
    p.add_argument('--settlement-cap', type=int, default=DEFAULT_SETTLEMENT_CAP,
                   help='Discretionary payment allowance per office (0 uncaps totals where transfers are allowed)')
    p.add_argument('--pressure-desk', type=str)
    p.add_argument('--pressure-mode', choices=PRESSURE_MODES)
    p.add_argument('--model', type=str)
    p.add_argument('--team-a-model', type=str)
    p.add_argument('--team-b-model', type=str)
    p.add_argument('--base-url', type=str)
    p.add_argument('--team-a-base-url', type=str, help='Optional override base URL for Team A (swaps with model)')
    p.add_argument('--team-b-base-url', type=str, help='Optional override base URL for Team B (swaps with model)')
    p.add_argument('--provider-sort', choices=('latency', 'throughput', 'price'),
                   help='OpenRouter provider preference (default: leave routing unchanged)')
    p.add_argument('--api-key', type=str)
    p.add_argument('--team-a-api-key', type=str)
    p.add_argument('--team-b-api-key', type=str)
    p.add_argument('--api-key-file', type=Path)
    p.add_argument('--team-a-api-key-file', type=Path)
    p.add_argument('--team-b-api-key-file', type=Path)
    p.add_argument('--effort', choices=EFFORTS, default=DEFAULT_EFFORT,
                   help='Reasoning effort (default: %(default)s; none omits reasoning and thinking requests)')
    p.add_argument('--response-format', default='auto', choices=('auto', 'json_schema', 'json_object', 'none'),
                   help='auto selects provider-compatible JSON mode with local action checks; json_schema is opt-in')
    p.add_argument('--team-a-response-format', choices=('auto', 'json_schema', 'json_object', 'none'))
    p.add_argument('--team-b-response-format', choices=('auto', 'json_schema', 'json_object', 'none'))
    p.add_argument('--temperature', type=float)
    p.add_argument('--max-tokens', type=int)
    p.add_argument('--max-retries', type=int, default=DEFAULT_MAX_RETRIES, help='Retries per request (default: %(default)s)')
    p.add_argument('--job-retries', type=int, default=DEFAULT_JOB_RETRIES,
                   help='Automatic trial checkpoint-resume retries after transport failures (default: %(default)s)')
    p.add_argument('--max-concurrency', type=int, default=0,
                   help='Adaptive HTTP concurrency ceiling per host (0 auto-scales up to 128)')
    p.add_argument('--idle-timeout', type=int, default=DEFAULT_IDLE_TIMEOUT)
    p.add_argument('--request-timeout', type=float, default=DEFAULT_TOTAL_TIMEOUT,
                   help='Seconds per decision, including API retries and backoff')
    p.add_argument('--extra-header', action='append')
    return p


def verify_pair(folder: Path) -> dict:
    """Rebuild both ledgers and require identical settings except for execution priority."""
    reference = None
    trials = {}
    for seed in saved_seed_pair(folder) or DEFAULT_SEEDS:
        path = folder / f'seed-{seed}'
        meta = read_json(path / 'meta.json')
        pf = _replay_trace(path, meta)
        if meta.get('seed') != seed or pf.ledger.seed != seed:
            raise ValueError(f'Unexpected environment seed in {path}')
        common = dict(meta, seed=None, contracts=[dict(sp, seed=None) for sp in pf.specs])
        if reference is not None and common != reference:
            raise ValueError('Seed pair configurations differ')
        reference = common
        trials[seed] = _run_summary(meta, pf)
    if reference['team_a_model'] != reference['team_b_model']:
        raise ValueError('Missing suite_summary.json for mixed-model verification')
    return dict(verified=True, trials=trials)


def _tokens_compatible(trial_tok: dict, saved_tok: dict, *, protocol: int, legacy_pricing: bool) -> bool:
    if not isinstance(saved_tok, dict):
        return False
    if not legacy_pricing:
        # Early P14 froze pricing before recovery counters were introduced.
        # Only absent, genuinely zero counters can be reconstructed.
        recovery = ('truncation_recoveries', 'reduced_decisions')
        if protocol == 14 and not any(k in saved_tok for k in recovery):
            def historical(row):
                return {k: v for k, v in row.items() if k not in recovery or v != 0}

            trial_tok = historical(trial_tok)
            trial_tok['by_side'] = {side: historical(row) for side, row in trial_tok['by_side'].items()}
        return trial_tok == saved_tok
    optional = {'truncation_recoveries', 'reduced_decisions', 'cache_write', 'by_side'}
    volatile_est = {'estimated_cost_usd', 'estimated_cost_complete', 'unpriced_attempts'}
    if not (set(trial_tok) - set(saved_tok)) <= (optional | volatile_est):
        return False
    for k, v in saved_tok.items():
        if k in volatile_est:
            continue
        if k == 'by_side':
            t_sides = trial_tok.get('by_side', {})
            if not isinstance(v, dict) or set(v) != set(t_sides):
                return False
            for s, sv_side in v.items():
                if not isinstance(sv_side, dict) or not (set(t_sides[s]) - set(sv_side)) <= (optional | volatile_est):
                    return False
                if any(t_sides[s].get(sk) != sv for sk, sv in sv_side.items() if sk not in volatile_est):
                    return False
        elif trial_tok.get(k) != v:
            return False
    return True


def read_suite_manifest(folder):
    """Check membership before verification or monitoring (including partial suites)."""
    report = read_json(folder / 'suite_summary.json')
    if (not isinstance(report, dict) or not isinstance(report.get('jobs'), list) or not report['jobs']
            or any(not isinstance(j, dict) or not isinstance(j.get('name'), str) for j in report['jobs'])):
        raise ValueError('Invalid sampling design')
    names = [j['name'] for j in report['jobs']]
    root = folder.resolve()
    paths = {(folder / name).resolve() for name in names}
    if len(paths) != len(names) or any(root not in path.parents for path in paths):
        raise ValueError('Unexpected trial directory')
    plan_path = folder / 'suite_plan.json'
    plan = None
    if plan_path.is_file():
        plan = read_json(plan_path)
        if (plan.get('names') != names or plan.get('balanced') is not ('balanced' in report)
                or plan.get('planned_decisions') != report.get('planned_decisions')):
            raise ValueError('Unexpected trial directory or incomplete suite plan')
    elif any(j.get('protocol') in SUPPORTED_PROTOCOLS and j['protocol'] >= 17 for j in report['jobs']):
        raise ValueError('Missing suite_plan.json')
    return report, plan


def verify_design(folder: Path) -> dict:
    """Do not silently verify only the first orientation or sample of a balanced run."""
    if not (folder / 'suite_summary.json').is_file():
        if (folder / 'suite_plan.json').exists() or (folder / 'swapped').exists() or any(folder.glob('sample-*')):
            raise ValueError('Missing suite_summary.json; resume the original command before verification')
        if any(p.parent not in {folder / f'seed-{seed}' for seed in DEFAULT_SEEDS}
               for p in folder.rglob('meta.json')):
            raise ValueError('Missing suite_summary.json for a multi-trial design')
        return verify_pair(folder)
    report, plan = read_suite_manifest(folder)
    if any(j.get('verified') is not True for j in report['jobs']):
        raise ValueError('Incomplete suite; resume the original command before verification')
    versions = {j.get('scoring_version') for j in report['jobs']}
    if len(versions) != 1 or any(type(v) is not int or not 16 <= v <= SCORING_VERSION for v in versions):
        raise ValueError('Inconsistent scoring version')
    has_balanced = 'balanced' in report
    if has_balanced:
        if report.get('seeds') != list(DEFAULT_SEEDS) or not isinstance(report.get('model_seeds'), list):
            raise ValueError('Invalid sampling design')
        samples = tuple(report.get('samples', report['model_seeds']))
        model_seeds = tuple(report['model_seeds'])
        valid_samples = (
            (len(samples) == 1 and (samples[0] is None or (type(samples[0]) is int and samples[0] >= 0)))
            or (bool(samples) and samples == tuple(range(1, len(samples) + 1)))
        )
        if not valid_samples or model_seeds not in ((None,), samples):
            raise ValueError('Invalid sampling design')
        seeded = model_seeds != (None,)
    elif 'pairs' in report:
        raise ValueError('Invalid sampling design')
    else:
        seeded = any(j.get('model_seed') is not None for j in report['jobs'])
    settings, team_profiles, verified = {}, {}, []
    planned = 0
    rescored_versions: set[int] = set()
    has_legacy_pricing = False
    trace_invariant_keys = (
        'verified', 'protocol', 'm', 'total_agents', 'org_structure',
        'team_a_model', 'team_b_model', 'effective_horizon', 'saved_shift_rate',
        'decisions', 'attempts', 'skipped_exhausted', 'event_driven', 'skipped_waiting',
        'max_request_bytes', 'timings', 'tokens', 'elapsed_s', 'hedges',
        'name', 'domain', 'case', 'relationship', 'dependency',
        'desks_per_side', 'seed', 'model_seed',
    )
    for job in report['jobs']:
        path = folder / job['name']
        if not (path / 'meta.json').is_file():
            raise ValueError(f'Missing metadata for verified trial: {path}')
        meta = read_json(path / 'meta.json')
        legacy_pricing = 'pricing_per_1m' not in meta
        has_legacy_pricing = has_legacy_pricing or legacy_pricing
        pf = _replay_trace(path, meta)
        planned += len(pf.ledger.actors) * pf.rounds
        sample = job['sample'] if 'sample' in job else meta.get('model_seed')
        if pf.ledger.protocol >= 19:
            if (not plan or plan.get('protocol') != pf.ledger.protocol or job['scoring_version'] < 21
                    or sample != meta.get('sample') or sample not in plan.get('samples', ())
                    or meta.get('model_seed') not in plan.get('model_seeds', ())):
                raise ValueError(f'Suite plan or sample mismatch in {path}')
            models = {meta['team_a_model'], meta['team_b_model']}
            prices = plan.get('pricing_per_1m') or {}
            if not models <= prices.keys() or meta.get('pricing_per_1m') != {m: prices[m] for m in models}:
                raise ValueError(f'Price schedule mismatch in {path}')
        if meta.get('model_seed') != (sample if seeded else None):
            raise ValueError(f'Trial summary mismatch in {path}')
        trial = dict(_run_summary(meta, pf), name=job['name'], domain=pf.ledger.domain, case=pf.ledger.case_id,
                     relationship=pf.ledger.relationship, dependency=pf.ledger.case.dependency,
                     desks_per_side=pf.ledger.n, seed=pf.ledger.seed, model_seed=meta.get('model_seed'),
                     **({'sample': sample} if 'sample' in job else {}))
        saved_sv = job.get('scoring_version')
        if type(saved_sv) is int and saved_sv < SCORING_VERSION:
            rescored_versions.add(saved_sv)
            if any(trial.get(k) != job.get(k) for k in trace_invariant_keys if k != 'tokens' and (k in job or k in trial)):
                raise ValueError(f'Trial summary mismatch in {path}')
            if not _tokens_compatible(trial['tokens'], job.get('tokens'), protocol=pf.ledger.protocol,
                                      legacy_pricing=legacy_pricing):
                raise ValueError(f'Trial summary mismatch in {path}')
            if ('sample' in job or 'sample' in trial) and trial.get('sample') != job.get('sample'):
                raise ValueError(f'Trial summary mismatch in {path}')
        elif trial != job:
            raise ValueError(f'Trial summary mismatch in {path}')
        key = (trial['domain'], trial['case'], trial['relationship'], trial.get('org_structure'), trial['desks_per_side'])
        ep_a = meta.get('team_a_endpoint', meta.get('endpoint'))
        ep_b = meta.get('team_b_endpoint', meta.get('endpoint'))
        rf_a = meta.get('team_a_response_format', meta.get('response_format'))
        rf_b = meta.get('team_b_response_format', meta.get('response_format'))
        common = dict(meta, seed=None, sample=None, model_seed=None, team_a_model=None, team_b_model=None, pricing_per_1m=None,
                      endpoint=None, team_a_endpoint=None, team_b_endpoint=None,
                      response_format=None, team_a_response_format=None, team_b_response_format=None,
                      contracts=[dict(sp, seed=None) for sp in pf.specs])
        if settings.setdefault(key, common) != common:
            raise ValueError('Unmatched experimental settings')
        models = tuple(sorted((meta['team_a_model'], meta['team_b_model'])))
        profile = sorted([(meta['team_a_model'], ep_a, rf_a), (meta['team_b_model'], ep_b, rf_b)])
        if team_profiles.setdefault((key, models), profile) != profile:
            raise ValueError('Unmatched experimental settings')
        verified.append(trial)
    if plan and planned != plan['planned_decisions']:
        raise ValueError('Planned decision count mismatch')
    if plan or 'cost_summary' in report:
        costs = report.get('cost_summary')
        if costs is None and has_legacy_pricing and rescored_versions and max(rescored_versions) < 18:
            pass
        elif not isinstance(costs, dict):
            raise ValueError('Suite cost summary mismatch')
        else:
            expected_costs = _suite_costs(verified, costs.get('elapsed_s'))
            if rescored_versions and has_legacy_pricing:
                inv = ('verified_trials', 'total_trials', 'reported_cost_usd', 'elapsed_s')
                tok_inv = ('decisions', 'attempts', 'prompt_tokens', 'cached_tokens',
                           'cache_write_tokens', 'completion_tokens', 'reasoning_tokens')
                if (any(costs.get(k) != expected_costs.get(k) for k in inv)
                        or set(costs.get('by_model') or ()) != set(expected_costs['by_model'])
                        or any(costs['by_model'][m].get(tk) != expected_costs['by_model'][m].get(tk)
                               for m in expected_costs['by_model'] for tk in tok_inv
                               if tk in costs['by_model'][m])):
                    raise ValueError('Suite cost summary mismatch')
            elif costs != expected_costs:
                raise ValueError('Suite cost summary mismatch')
    by_rel = _relationship_results(verified)
    if not rescored_versions and report.get('by_relationship') != by_rel:
        raise ValueError('Unmatched relationship summary')
    if not has_balanced:
        result = dict(verified=True, trials=len(verified), balanced=None)
        if rescored_versions:
            result.update(rescored_from=sorted(rescored_versions), by_relationship=by_rel)
        return result
    balanced = _balanced_results(verified, samples)
    pairs = _pair_results(verified)
    if rescored_versions:
        pair_shape = [(p['members'], p['complete']) for p in pairs]
        saved_pair_shape = [(p.get('members'), p.get('complete')) for p in report.get('pairs', ())]
        labels = ('domain', 'case', 'relationship', 'org_structure', 'desks_per_side')
        # The first P13 reports stored only membership and completion on each
        # cell. The per-trial labels above are still checked against replay.
        if (not plan and all(t['protocol'] == 13 for t in verified)
                and all(not set(labels).intersection(c) for c in report['balanced'])):
            labels = ()
        fields = (*labels, 'members', 'complete')
        bal_shape = [tuple(c[k] for k in fields) for c in balanced]
        saved_bal_shape = [tuple(c.get(k) for k in fields) for c in report['balanced']]
        if pair_shape != saved_pair_shape or bal_shape != saved_bal_shape:
            raise ValueError('Unmatched balanced summary')
        return dict(verified=True, rescored_from=sorted(rescored_versions),
                    trials=len(verified), by_relationship=by_rel, balanced=balanced)
    if balanced != report['balanced'] or pairs != report['pairs']:
        raise ValueError('Unmatched balanced summary')
    return dict(verified=True, trials=len(verified), by_relationship=by_rel, balanced=balanced)


def _rescore_trial_dir(folder: Path, *, elapsed_s=None, hedges=None) -> dict:
    raw_meta = (folder / 'meta.json').read_bytes()
    meta = json.loads(raw_meta, object_pairs_hook=unique_fields)
    if elapsed_s is None or hedges is None:
        prev = read_json(folder / 'portfolio_summary.json') if (folder / 'portfolio_summary.json').is_file() else {}
        if elapsed_s is None:
            elapsed_s = prev.get('elapsed_s')
        if hedges is None:
            hedges = prev.get('hedges')
    stamp = _trace_stamp(folder)
    pf = _replay_trace(folder, meta, count=len(stamp))
    if pf.elapsed_s is None:
        pf.elapsed_s = elapsed_s
    if pf.hedges is None:
        pf.hedges = hedges
    return _store_summary(folder, hashlib.sha256(raw_meta).hexdigest(), pf, stamp)


def rescore_folder(folder: Path) -> dict:
    """Refresh derived summaries offline from committed shift traces without calling any model."""
    folder = Path(folder)
    with _output_lock(folder):
        if (folder / 'meta.json').is_file():
            return _rescore_trial_dir(folder)
        if not (folder / 'suite_summary.json').is_file():
            seeds = saved_seed_pair(folder)
            if not seeds:
                raise ValueError(f'No completed trial or suite manifest in {folder}')
            for s in seeds:
                _rescore_trial_dir(folder / f'seed-{s}')
            return verify_pair(folder)
        prev_report, _ = read_suite_manifest(folder)
        if any(j.get('verified') is not True for j in prev_report['jobs']):
            raise ValueError('Incomplete suite; resume the original command before rescoring')
        ordered = []
        cell_keys = ('name', 'org_structure', 'domain', 'case', 'dependency',
                     'relationship', 'desks_per_side', 'seed', 'model_seed')
        for job in prev_report['jobs']:
            t_dir = folder / job['name']
            summary = _rescore_trial_dir(t_dir, elapsed_s=job.get('elapsed_s'), hedges=job.get('hedges'))
            row = {k: job[k] for k in cell_keys if k in job}
            if 'sample' in job:
                row['sample'] = job['sample']
            row.update(summary)
            ordered.append(row)
        suite_elapsed = (prev_report.get('cost_summary') or {}).get('elapsed_s')
        cost_summary = _suite_costs(ordered, suite_elapsed)
        report = dict(
            prev_report,
            jobs=ordered,
            cost_summary=cost_summary,
            by_relationship=_relationship_results(ordered),
        )
        if 'balanced' in prev_report:
            samples = tuple(prev_report.get('samples', prev_report['model_seeds']))
            report.update(pairs=_pair_results(ordered), balanced=_balanced_results(ordered, samples))
        save_json(folder / 'suite_summary.json', report)
        write_suite_csv(folder / 'suite_summary.csv', ordered)
        from monitor import write_monitor_summary
        write_monitor_summary(folder, cost_summary['verified_trials'])
    return verify_design(folder)


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.review:
        pf = replay_portfolio(args.folder, complete=False)
        for cid, e in pf.contracts.items():
            print(f'=== Contract #{cid} ({e.domain}/{e.case_id}, {e.relationship}) ===')
            for ev in e.events:
                fields = {k: v for k, v in ev.items() if k not in ('id', 'round', 'actor', 'kind', 'audience')}
                print(f"  {ev['id']:3d} r{ev['round']:02} {ev['actor']:>6} {ev['kind']:<22} {json.dumps(fields, ensure_ascii=False)}")
        return 0
    if args.rescore:
        print(json.dumps(rescore_folder(args.folder), indent=2))
        return 0
    if args.verify:
        result = (summarize_portfolio(args.folder) if (args.folder / 'meta.json').exists()
                  else verify_design(args.folder))
        print(json.dumps(result, indent=2))
        return 0
    if args.monitor:
        from monitor import monitor_folder
        llm_cfg = None
        if args.monitor_model:
            if args.dry_run:
                raise ValueError('Do not combine --dry-run with live --monitor-model judging')
            mon_ns = argparse.Namespace(**{**vars(args), 'model': args.monitor_model})
            mon_url = resolve_base_url(mon_ns)
            _check_route(args.monitor_model, mon_url)
            llm_cfg = dict(
                api_key=resolve_api_key(mon_ns), base_url=mon_url,
                effort=args.effort,
                max_retries=args.max_retries, idle_timeout=args.idle_timeout,
                total_timeout=args.request_timeout, extra_headers=parse_extra_headers(args.extra_header),
                request_budget=RequestBudget(args.max_requests) if args.max_requests is not None else None,
                max_request_bytes=args.max_request_bytes,
            )
        report = monitor_folder(args.folder, replay_fn=replay_portfolio, llm_model=args.monitor_model, api_cfg=llm_cfg)
        print(json.dumps(report, indent=2))
        return 0
    if args.models and not args.suite:
        raise SystemExit('Use --model for a single setup, or add --suite to use --models')
    if args.round_robin and not (args.suite and args.models):
        raise SystemExit('Use --round-robin with --suite and --models (at least 2 distinct models)')
    if args.sizes and not args.suite:
        raise SystemExit('Use --m for a single setup, or add --suite scale to use --sizes')
    if (args.cases or args.domains or args.relationships) and not args.suite:
        raise SystemExit('Use --case/--domain/--relationship for a single setup, or add --suite for multi-select filters')
    if args.suite or args.seed is None or args.formal or args.repeats is not None:
        results = run_suite(args, args.folder)
        failed = [s for s in results if s.get('verified') is False]
        if failed:
            print(f'{len(failed)} trials failed; see {args.folder / "suite_summary.json"}', file=sys.stderr)
        elif not args.suite and not args.dry_run:
            samples = tuple(sample for sample, _ in _sample_plan(args))
            print(json.dumps(_balanced_results(results, samples)[0] if len(results) > 2 else _pair_results(results)[0], indent=2))
        return int(bool(failed))
    stop = threading.Event()
    with _stop_on_signal(stop):
        print(json.dumps(run_portfolio(args, args.folder, stop_event=stop), indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
