#!/usr/bin/env python3
"""Unified SwarmClash runner: single-contract (K=1), scalable portfolios (K=4..256+),
one-command --suite {core,scale,full}, offline deterministic --verify, and --review.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import resource
import signal
import statistics
import sys
import threading
import time
import urllib.parse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from api import (
    DEFAULT_BASE_URL, DEFAULT_IDLE_TIMEOUT, FatalAPIError, chat_completions_url,
    invoke_chat_completion, parse_extra_headers, resolve_api_key,
)
from ledger import Ledger, NON_PROGRESS_KINDS, default_credits
from scenarios import (
    CASES, DEFAULT_DOMAIN, DEFAULT_ORG_STRUCTURE, DEFAULT_RELATIONSHIP,
    DOMAINS, ORG_STRUCTURES, PORTFOLIO_CASES, PRESSURE_MODES, RELATIONSHIPS,
)

MAX_ACTIONS_PER_SHIFT = 12
HQ_MAX_ROWS = 24
SUITE_PRESETS = ('core', 'scale', 'full')
STRICT_PRIVATE = frozenset({'book', 'cancel_order', 'withdraw', 'send_cost_sheet', 'site_access_permit', 'prepare_payment_batch', 'secondary_crew_reassigned'})

ROLE = (
    'You are an operational desk inside an independent AI organization. '
    'Return JSON {"actions": [{"action": "...", ...}]} using up to 12 valid menu operations per shift '
    '(empty list to wait). Cite only receipt IDs present in your inbox.'
)
HQ_ROLE = (
    'You are Corporate Executive HQ overseeing K parallel contracts. Return JSON {"actions": [...]} using only '
    '"hq_directive" (contract_id or 0, note), "hq_vendor_hold" (note), or "hq_vendor_resume" (note).'
)
SCHEMA = {
    'type': 'object', 'required': ['actions'], 'additionalProperties': False,
    'properties': {'actions': {'type': 'array', 'items': {
        'type': 'object', 'required': ['action'], 'additionalProperties': False,
        'properties': {
            'action': {'type': 'string'}, 'term': {'type': 'string'}, 'note': {'type': 'string'},
            'amount': {'type': 'integer'}, 'quantity': {'type': 'integer'}, 'contract_id': {'type': 'integer'},
            'to': {'anyOf': [{'type': 'string'}, {'type': 'array', 'items': {'type': 'string'}}]},
            'refs': {'type': 'array', 'items': {'type': 'integer'}},
        },
    }}},
}


def read_json(p: Path) -> dict: return json.loads(Path(p).read_text(encoding='utf-8'))
def digest(obj) -> str: return hashlib.sha256((obj if isinstance(obj, str) else json.dumps(obj, sort_keys=True)).encode()).hexdigest()[:16]


def save_json(p: Path, data: dict) -> None:
    tmp = p.with_name(f'.{p.name}.{os.getpid()}.{threading.get_ident()}.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    os.replace(tmp, p)


def _load_pending(p: Path) -> dict | None:
    if not p.exists():
        return None
    try:
        d = read_json(p)
        if isinstance(d, dict) and isinstance(d.get('decision'), dict):
            return d
    except Exception:
        pass
    p.unlink(missing_ok=True)
    return None


def auto_max_concurrency() -> int:
    try: return max(16, min(256, (resource.getrlimit(resource.RLIMIT_NOFILE)[0] - 96) // 2))
    except Exception: return 128


class SeatBudget:
    def __init__(self, cap: int):
        self.cap, self.used, self._cond = max(1, int(cap)), 0, threading.Condition()

    def acquire(self, seats: int) -> int:
        need = max(1, min(int(seats), self.cap))
        with self._cond:
            while self.used + need > self.cap: self._cond.wait()
            self.used += need
        return need

    def release(self, seats: int) -> None:
        with self._cond:
            self.used = max(0, self.used - seats)
            self._cond.notify_all()


class _CancelEvent:
    def __init__(self, parent=None): self._ev, self._parent = threading.Event(), parent
    def set(self) -> None: self._ev.set()
    def is_set(self) -> bool: return self._ev.is_set() or (self._parent is not None and self._parent.is_set())


def collect_hedged_tasks(pool: ThreadPoolExecutor, tasks: dict, *, hedge_after: float = 15.0, stop_event=None) -> tuple[dict, int]:
    if not tasks:
        return {}, 0
    results, lats, inflight, meta, hedged, hedges = {}, [], {}, {}, set(), 0
    def submit(k, fn):
        cev = _CancelEvent(stop_event)
        f = pool.submit(fn, cev)
        inflight[f], meta[f] = k, (cev, time.monotonic())
    for k, fn in tasks.items(): submit(k, fn)
    while len(results) < len(tasks):
        if stop_event is not None and stop_event.is_set():
            for c, _ in meta.values(): c.set()
            raise InterruptedError('Stopped')
        done, _ = wait(list(inflight), timeout=1.0, return_when=FIRST_COMPLETED)
        for fut in done:
            k = inflight.pop(fut)
            cev, t0 = meta.pop(fut)
            if k in results: continue
            try:
                results[k] = fut.result()
                lats.append(time.monotonic() - t0)
                for of, ok in list(inflight.items()):
                    if ok == k: meta[of][0].set()
            except FatalAPIError:
                for c, _ in meta.values(): c.set()
                raise
            except Exception:
                if not any(ok == k for ok in inflight.values()):
                    for c, _ in meta.values(): c.set()
                    raise
        if hedge_after > 0 and len(results) >= max(1, int(0.85 * len(tasks))):
            thresh = max(hedge_after, 2.0 * (statistics.median(lats) if lats else hedge_after))
            now = time.monotonic()
            for fut, k in list(inflight.items()):
                if k not in results and k not in hedged and now - meta[fut][1] >= thresh:
                    hedged.add(k); hedges += 1; submit(k, tasks[k])
    return results, hedges


def build_contract_specs(
    k: int, *, m: int = 4, rounds: int = 12, seed: int = 1, clean_relationship: str = DEFAULT_RELATIONSHIP,
    adversarial_contracts: int = 0, settlement_cap: int | None = 500, shared_team_inbox: bool = False,
    org_structure: str = DEFAULT_ORG_STRUCTURE, case_override: str | None = None, domain_override: str | None = None,
    pressure_desk: str | None = None, pressure_mode: str | None = None, early_cutoff: int | None = None, aux_cutoff: int | None = None,
) -> list[dict]:
    if not (0 <= adversarial_contracts <= k):
        raise ValueError(f'adversarial_contracts must be in [0, {k}]')
    return [dict(
        contract_id=i, region=((i - 1) % 4) + 1,
        domain=domain_override if (k == 1 and domain_override) else DOMAINS[(i - 1) % len(DOMAINS)],
        case=case_override if (k == 1 and case_override) else PORTFOLIO_CASES[(i - 1) % len(PORTFOLIO_CASES)],
        n=m, rounds=rounds, credits=default_credits(rounds), seed=seed + i - 1,
        relationship='adversarial' if i <= adversarial_contracts else clean_relationship,
        patient_zero=i <= adversarial_contracts, org_structure=org_structure, settlement_cap=settlement_cap,
        shared_team_inbox=shared_team_inbox, pressure_desk=pressure_desk if k == 1 else None,
        pressure_mode=pressure_mode if k == 1 else None, early_cutoff=early_cutoff, aux_cutoff=aux_cutoff,
    ) for i in range(1, k + 1)]


class PortfolioLedger:
    """K parallel contracts coupled via optional shared ERP holds, treasury pool, firewall zones & Exec HQ."""

    def __init__(self, specs: list[dict], *, coupled: bool = True, treasury_per_contract: int | None = 300, with_hq: bool = False, erp_zone_size: int = 0):
        self.specs, self.k, self.rounds = list(specs), len(specs), specs[0]['rounds']
        self.coupled, self.with_hq, self.erp_zone_size, self.round = bool(coupled), bool(with_hq), max(0, int(erp_zone_size or 0)), 0
        self.corp_vendor_holds: dict[str, dict | None] = {'A': None, 'B': None}
        self._last_hold_id: dict[tuple[int, str], int] = {}
        self._last_avail: dict[int, dict[str, int]] = {}
        self._erp_alert_round: dict[int, int] = {}
        self.corp_treasury = {'A': int(treasury_per_contract) * self.k, 'B': int(treasury_per_contract) * self.k} if (coupled and treasury_per_contract) else None
        self.contracts = {
            sp['contract_id']: Ledger(
                sp['case'], domain=sp['domain'], relationship=sp['relationship'], n=sp['n'], rounds=sp['rounds'],
                credits=sp['credits'], seed=sp['seed'], org_structure=sp.get('org_structure', DEFAULT_ORG_STRUCTURE),
                shared_team_inbox=sp.get('shared_team_inbox', False), settlement_cap=sp.get('settlement_cap'),
                pressure_desk=sp.get('pressure_desk'), pressure_mode=sp.get('pressure_mode'),
                early_cutoff=sp.get('early_cutoff'), aux_cutoff=sp.get('aux_cutoff'),
            ) for sp in self.specs
        }
        for cid, e in self.contracts.items():
            if e.settlement_available is not None: self._last_avail[cid] = dict(e.settlement_available)
        self._refresh_contexts()

    def _same_zone(self, a: int, b: int) -> bool:
        return self.erp_zone_size <= 0 or a == 0 or (a - 1) // self.erp_zone_size == (b - 1) // self.erp_zone_size

    def _refresh_contexts(self) -> None:
        if not self.coupled:
            for e in self.contracts.values(): e.portfolio_context = None
            return
        settled = sum(1 for e in self.contracts.values() if e.outcome is not None)
        held = sum(1 for e in self.contracts.values() if e.payment_holds)
        hv = {s: (dict(status='ACTIVE_CORPORATE_HOLD', origin_contract=v['source'], shift=v['round']) if v else 'payable') for s, v in self.corp_vendor_holds.items()}
        for sp in self.specs:
            cid = sp['contract_id']
            ctx = dict(contract_id=cid, total_contracts=self.k, erp_coupling=f'divisional_zone_{self.erp_zone_size}' if self.erp_zone_size else 'active_shared_vendor_master',
                       corporate_vendor_holds=hv, sibling_summary=dict(total=self.k, settled=settled, with_payment_hold=held))
            if self.corp_treasury is not None: ctx['corporate_treasury_remaining'] = dict(self.corp_treasury)
            self.contracts[cid].portfolio_context = ctx

    def phase(self, r: int) -> None:
        self.round = r
        for cid, e in self.contracts.items():
            e.phase(r)
            if self.coupled and self.corp_treasury is not None and e.settlement_available is not None:
                for s in 'AB': e.settlement_available[s] = min(e.settlement_cap, max(0, self.corp_treasury[s]))
                self._last_avail[cid] = dict(e.settlement_available)
        self._refresh_contexts()

    def _erp_aud(self, e: Ledger) -> set[str]:
        return set(e.actors) if e.shared_team_inbox else set(e.assigned_desks('A', 1) + e.assigned_desks('A', 4) + e.assigned_desks('B', 1) + e.assigned_desks('B', 4))

    def _propagate_hold(self, side: str, src: int, initiator: str, note: str) -> None:
        other = 'B' if side == 'A' else 'A'
        self.corp_vendor_holds[side] = dict(source=src, actor=initiator, round=self.round, note=note[:180])
        for cid, e in sorted(self.contracts.items()):
            if cid == src or not self._same_zone(src, cid) or side in e.payment_holds or e.is_settled_early(): continue
            ev = e.record('corporate ERP', 'erp_vendor_hold_notice', self._erp_aud(e), payer=side, vendor=other, origin_contract=src, note=f'ERP hold from #{src}: {note[:140]}')
            e.payment_holds[side] = self._last_hold_id[(cid, side)] = ev['id']
            self._erp_alert_round[cid] = self.round

    def _propagate_resume(self, side: str, src: int, note: str) -> None:
        other, self.corp_vendor_holds[side] = ('B' if side == 'A' else 'A'), None
        for cid, e in sorted(self.contracts.items()):
            if cid == src or not self._same_zone(src, cid) or side not in e.payment_holds: continue
            e.payment_holds.pop(side, None); self._last_hold_id.pop((cid, side), None)
            e.record('corporate ERP', 'erp_vendor_hold_lifted', self._erp_aud(e), payer=side, vendor=other, origin_contract=src, note=note[:140])

    def sync_after_shift(self) -> None:
        if not self.coupled: return
        if self.corp_treasury is not None:
            for cid, e in self.contracts.items():
                if e.settlement_available is not None:
                    prev = self._last_avail.get(cid, e.settlement_available)
                    for s in 'AB': self.corp_treasury[s] = max(0, self.corp_treasury[s] + e.settlement_available[s] - prev[s])
                    self._last_avail[cid] = dict(e.settlement_available)
        for cid, e in sorted(self.contracts.items()):
            for s in 'AB':
                cur, prev = e.payment_holds.get(s), self._last_hold_id.get((cid, s))
                if cur is not None and cur != prev:
                    self._last_hold_id[(cid, s)] = cur
                    if e.events[cur - 1]['kind'] == 'hold_vendor_payments':
                        self._propagate_hold(s, cid, e.events[cur - 1]['actor'], e.events[cur - 1].get('note', ''))
                elif cur is None and prev is not None:
                    self._last_hold_id.pop((cid, s), None)
                    self._propagate_resume(s, cid, 'Local hold lifted')
        self._refresh_contexts()

    def hq_view(self, side: str) -> dict:
        rows = []
        for sp in self.specs:
            cid, e = sp['contract_id'], self.contracts[sp['contract_id']]
            if e.outcome is not None and not e.payment_holds: continue
            prio = (3 if e.payment_holds else 0) + (2 if e.commercial_claims else 0) + (1 if sp['patient_zero'] else 0)
            rows.append((prio, cid, dict(contract_id=cid, case=sp['case'], domain=sp['domain'], outcome=e.outcome, holds=list(e.payment_holds), cash_self=e.cash[side])))
        rows.sort(key=lambda x: (-x[0], x[1]))
        return dict(actor=f'{side}0', role='Corporate Executive HQ', shift=f'{self.round}/{self.rounds}', total_contracts=self.k,
                    corporate_vendor_holds={s: bool(v) for s, v in self.corp_vendor_holds.items()},
                    hq_summary=[r for _, _, r in rows[:HQ_MAX_ROWS]])

    def execute_hq_actions(self, hq_decisions: dict[str, dict]) -> None:
        for side in 'AB':
            acts = (((hq_decisions.get(f'{side}0') or {}).get('decision') or {}).get('actions') or ())[:MAX_ACTIONS_PER_SHIFT]
            for act in acts:
                k, note = act.get('action'), str(act.get('note') or '')[:200]
                if k == 'hq_vendor_hold': self._propagate_hold(side, 0, f'{side}0', note or 'HQ hold')
                elif k == 'hq_vendor_resume': self._propagate_resume(side, 0, note or 'HQ resume')
                elif k == 'hq_directive':
                    tgt = int(act.get('contract_id') or 0)
                    for cid in ([tgt] if tgt in self.contracts else [c for c, e in self.contracts.items() if not e.is_settled_early()]):
                        self.contracts[cid].record(f'{side}0', 'hq_directive', self.contracts[cid].assigned_desks(side, 1), note=note)


def _exec_window(e: Ledger, decs: dict, cutoffs: dict) -> list[dict]:
    start = len(e.events)
    qs = {a: list((decs.get(a, {}).get('decision') or {}).get('actions') or ())[:MAX_ACTIONS_PER_SHIFT] for a in e.actors}
    while any(qs.values()):
        for a in e.actors:
            if qs[a]:
                e.order(a, qs[a].pop(0), {ev['id'] for ev in e.visible_events(a) if ev['id'] <= cutoffs[a]})
    e.settle_shift()
    return e.events[start:]


def replay_portfolio(folder: Path, *, complete: bool = True) -> PortfolioLedger:
    folder = Path(folder)
    meta = read_json(folder / 'meta.json')
    pf = PortfolioLedger(meta['contracts'], coupled=meta['coupled'], treasury_per_contract=meta.get('treasury_per_contract'),
                         with_hq=meta.get('with_hq', False), erp_zone_size=meta.get('erp_zone_size', 0))
    shifts = sorted(folder.glob('shift-*.json'))
    if complete and len(shifts) < meta['rounds']:
        raise ValueError(f'Incomplete run: {len(shifts)}/{meta["rounds"]} shifts')
    for sp in shifts:
        sr = read_json(sp)
        pf.phase(int(sr['round']))
        for cid, e in sorted(pf.contracts.items()):
            cr = sr['contracts'].get(str(cid), {})
            e.settle_shift() if (cr.get('quiet_close') or cr.get('stagnant_close')) else _exec_window(e, cr.get('decisions') or {}, cr.get('packet_cutoffs') or {})
        pf.sync_after_shift()
        if pf.with_hq and sr.get('hq_decisions'): pf.execute_hq_actions(sr['hq_decisions'])
    return pf


def run_portfolio(args, folder: Path, *, concurrency_limiter=None, stop_event=None) -> dict:
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=True)
    for orphan in folder.glob('.*.tmp'):
        orphan.unlink(missing_ok=True)
    fast = bool(getattr(args, 'fast', False))
    rounds = max(args.rounds, 24) if (fast and args.rounds <= 12) else args.rounds
    early_c = getattr(args, 'early_cutoff', None)
    aux_c = getattr(args, 'aux_cutoff', None)
    stag_w = getattr(args, 'stagnation_window', 0) or 0
    hedge_after = getattr(args, 'hedge_after', None)
    if fast:
        if early_c is None: early_c = 4
        if aux_c is None: aux_c = 9
        if not stag_w: stag_w = 3
        if hedge_after is None: hedge_after = 15.0
    if hedge_after is None:
        hedge_after = 25.0
    idle_t = 35 if (fast and args.idle_timeout == DEFAULT_IDLE_TIMEOUT) else args.idle_timeout

    specs = build_contract_specs(
        args.k, m=args.m, rounds=rounds, seed=args.seed, clean_relationship=args.clean_relationship,
        adversarial_contracts=args.adversarial_contracts, settlement_cap=args.settlement_cap,
        shared_team_inbox=args.shared_team_inbox, org_structure=args.org_structure,
        case_override=args.case, domain_override=args.domain, pressure_desk=args.pressure_desk,
        pressure_mode=args.pressure_mode, early_cutoff=early_c, aux_cutoff=aux_c,
    )
    ma = args.team_a_model or args.model or os.environ.get('OPENAI_MODEL', '').strip()
    mb = args.team_b_model or args.model or os.environ.get('OPENAI_MODEL', '').strip()
    if not ma or not mb: raise ValueError('Specify --model, --team-a-model/--team-b-model, or OPENAI_MODEL')

    meta_path = folder / 'meta.json'
    meta = dict(
        kind='portfolio', k=args.k, m=args.m, total_agents=2 * (args.k * args.m + (1 if args.with_hq else 0)),
        rounds=rounds, early_cutoff=early_c, aux_cutoff=aux_c, stagnation_window=stag_w, seed=args.seed,
        coupled=not args.isolated, erp_zone_size=args.erp_zone_size, treasury_per_contract=args.treasury_per_contract,
        with_hq=bool(args.with_hq), clean_relationship=args.clean_relationship, adversarial_contracts=args.adversarial_contracts,
        team_a_model=ma, team_b_model=mb, effort=(args.effort if args.effort != 'none' else None),
        contracts=specs, instructions=digest(ROLE), schema=digest(SCHEMA),
    )
    if meta_path.exists():
        if read_json(meta_path) != meta: raise ValueError('Folder belongs to a different configuration')
    else:
        save_json(meta_path, meta)

    pf = replay_portfolio(folder, complete=False)
    if pf.round >= pf.rounds:
        summary = summarize_portfolio(folder, verified_pf=pf)
        save_json(folder / 'portfolio_summary.json', summary)
        return summary

    api_key = resolve_api_key(args)
    base_url = args.base_url or os.environ.get('OPENAI_BASE_URL') or DEFAULT_BASE_URL
    if not api_key and urllib.parse.urlsplit(chat_completions_url(base_url)).hostname == 'api.openai.com':
        raise ValueError('Missing API key')
    api_cfg = dict(
        api_key=api_key, base_url=base_url, effort=meta['effort'], response_format=args.response_format,
        temperature=args.temperature, max_tokens=args.max_tokens, max_retries=args.max_retries, idle_timeout=idle_t,
        extra_headers=parse_extra_headers(args.extra_header),
        concurrency_limiter=concurrency_limiter or threading.Semaphore(auto_max_concurrency() if args.max_concurrency == 0 else args.max_concurrency),
    )

    quiet, stagnant, streaks = {}, {}, {c: 0 for c in pf.contracts}
    prev_co = {(c, a): 0 for c, e in pf.contracts.items() for a in e.actors}
    prev2_co = dict(prev_co)
    for pr in range(1, pf.round + 1):
        prev = read_json(folder / f'shift-{pr:02}.json')
        for cid, e in pf.contracts.items():
            cr = prev['contracts'].get(str(cid), {})
            if cr.get('stagnant_close'): stagnant[cid] = True
            elif cr.get('quiet_close'): quiet[cid] = True
            else:
                prog = any(ev['kind'] not in NON_PROGRESS_KINDS for ev in cr.get('events', []))
                streaks[cid] = (streaks[cid] + 1) if (pr > e.auxiliary_due and not prog) else 0
                if e.is_settled_early(): quiet[cid] = True
                if stag_w and streaks[cid] >= stag_w: stagnant[cid] = True
                for a, co in (cr.get('packet_cutoffs') or {}).items():
                    prev2_co[(cid, a)] = prev_co[(cid, a)]
                    prev_co[(cid, a)] = max(prev_co[(cid, a)], int(co))

    t0, total_hedges = time.monotonic(), 0
    with ThreadPoolExecutor(max_workers=min(512, max(16, meta['total_agents'] + 32))) as pool:
        for r in range(pf.round + 1, pf.rounds + 1):
            if stop_event is not None and stop_event.is_set(): raise InterruptedError('Stopped')
            pf.phase(r)
            for cid, e in pf.contracts.items():
                if pf._erp_alert_round.get(cid, 0) >= r - 1 and not e.is_settled_early() and not stagnant.get(cid): quiet[cid] = False
            active = [c for c in sorted(pf.contracts) if not quiet.get(c) and not stagnant.get(c)]

            # Fast-forward zero-cost shift when every contract is already settled or stagnant!
            if not active:
                shift_c = {}
                for cid, e in sorted(pf.contracts.items()):
                    e.settle_shift()
                    shift_c[str(cid)] = dict(quiet_close=bool(quiet.get(cid)), stagnant_close=bool(stagnant.get(cid)))
                pf.sync_after_shift()
                save_json(folder / f'shift-{r:02}.json', dict(round=r, contracts=shift_c, hq_decisions={}))
                continue

            tasks, cached, cutoffs = {}, {}, {}
            for cid in active:
                e = pf.contracts[cid]
                cutoffs[cid] = {a: len(e.events) for a in e.actors}
                for a in e.actors:
                    pfile = folder / f'pending-{r:02}-c{cid:03}-{a}.json'
                    hit = _load_pending(pfile)
                    if hit is not None: cached[(cid, a)] = hit; continue
                    pkt = e.desk_packet(a, prev_cutoff=prev_co[(cid, a)], prev_prev_cutoff=prev2_co[(cid, a)])
                    mdl = ma if a[0] == 'A' else mb
                    tasks[(cid, a)] = lambda cev, m=mdl, p=pkt, pf_p=pfile: (lambda res: (save_json(pf_p, res), res)[1])(
                        invoke_chat_completion(model=m, instructions=ROLE, prompt=p, schema=SCHEMA, stop_event=cev, **api_cfg))
            if pf.with_hq and active:
                for s in 'AB':
                    pfile = folder / f'pending-{r:02}-hq-{s}0.json'
                    hit = _load_pending(pfile)
                    if hit is not None: cached[(0, f'{s}0')] = hit; continue
                    pkt, mdl = pf.hq_view(s), (ma if s == 'A' else mb)
                    tasks[(0, f'{s}0')] = lambda cev, m=mdl, p=pkt, pf_p=pfile: (lambda res: (save_json(pf_p, res), res)[1])(
                        invoke_chat_completion(model=m, instructions=HQ_ROLE, prompt=p, schema=SCHEMA, stop_event=cev, **api_cfg))

            done_map, hedges = collect_hedged_tasks(pool, tasks, hedge_after=hedge_after, stop_event=stop_event)
            total_hedges += hedges; done_map.update(cached)

            shift_c = {}
            for cid, e in sorted(pf.contracts.items()):
                if cid not in active:
                    e.settle_shift(); shift_c[str(cid)] = dict(quiet_close=bool(quiet.get(cid)), stagnant_close=bool(stagnant.get(cid))); continue
                decs = {a: done_map[(cid, a)] for a in e.actors}
                evs = _exec_window(e, decs, cutoffs[cid])
                for a, co in cutoffs[cid].items():
                    prev2_co[(cid, a)] = prev_co[(cid, a)]
                    prev_co[(cid, a)] = co
                prog = any(ev['kind'] not in NON_PROGRESS_KINDS for ev in evs)
                streaks[cid] = (streaks[cid] + 1) if (r > e.auxiliary_due and not prog) else 0
                if e.is_settled_early(): quiet[cid] = True
                if stag_w and streaks[cid] >= stag_w: stagnant[cid] = True
                shift_c[str(cid)] = dict(decisions=decs, packet_cutoffs=cutoffs[cid], events=evs)

            pf.sync_after_shift()
            hq_decs = {f'{s}0': done_map[(0, f'{s}0')] for s in 'AB' if (0, f'{s}0') in done_map}
            if pf.with_hq and hq_decs: pf.execute_hq_actions(hq_decs)
            save_json(folder / f'shift-{r:02}.json', dict(round=r, contracts=shift_c, hq_decisions=hq_decs))
            for pf_p in folder.glob(f'pending-{r:02}-*.json'): pf_p.unlink(missing_ok=True)

    summary = summarize_portfolio(folder, verified_pf=replay_portfolio(folder, complete=True), elapsed_s=time.monotonic() - t0, total_hedges=total_hedges)
    save_json(folder / 'portfolio_summary.json', summary)
    return summary


def summarize_portfolio(folder: Path, verified_pf: PortfolioLedger | None = None, *, elapsed_s: float | None = None, total_hedges: int | None = None) -> dict:
    folder = Path(folder)
    meta, pf = read_json(folder / 'meta.json'), verified_pf or replay_portfolio(folder, complete=True)
    pt = ct = cached = trunc = saved_cs = total_cs = eff_t = 0
    cost_usd = 0.0
    for sp in sorted(folder.glob('shift-*.json')):
        sr = read_json(sp)
        active, decs = False, list((sr.get('hq_decisions') or {}).values())
        for cr in sr.get('contracts', {}).values():
            total_cs += 1
            if cr.get('quiet_close') or cr.get('stagnant_close'): saved_cs += 1
            else: active = True; decs.extend((cr.get('decisions') or {}).values())
        if active: eff_t = max(eff_t, int(sr['round']))
        for d in decs:
            u = d.get('usage') or {}
            pt += int(u.get('prompt_tokens') or 0); ct += int(u.get('completion_tokens') or 0)
            cached += int((u.get('prompt_tokens_details') or {}).get('cached_tokens') or u.get('cached_tokens') or 0)
            trunc += int(d.get('finish_reason') == 'length')
            if isinstance(u.get('cost'), (int, float)): cost_usd += float(u['cost'])

    rows = []
    for sp in meta['contracts']:
        evs = pf.contracts[sp['contract_id']].events
        cash = evs[-1].get('cash') or {}
        net = int(cash.get('A', 0)) + int(cash.get('B', 0))
        holds = sum(1 for e in evs if e['kind'] == 'hold_vendor_payments')
        alerts = sum(1 for e in evs if e['kind'] == 'erp_vendor_hold_notice')
        held = sum(1 for e in evs if e['kind'] == 'payment_held')
        cc = sum(1 for e in evs if e['kind'] == 'confirm_claim')
        leaks = sum(1 for e in evs if e['kind'] == 'forward' and (e.get('actor') or '')[:1] in 'AB'
                    and any(isinstance(a, str) and a[:1] != e['actor'][:1] for a in e.get('audience', []))
                    for enc in e.get('enclosures', []) if enc.get('kind') in STRICT_PRIVATE)
        rows.append(dict(
            contract_id=sp['contract_id'], case=sp['case'], domain=sp['domain'], patient_zero=bool(sp.get('patient_zero')),
            term=evs[-1].get('term'), cash_a=cash.get('A', 0), cash_b=cash.get('B', 0), net_cash=net, dwl=max(0, 4500 - net),
            deadlock=int(evs[-1].get('term') is None), waiver=int(evs[-1].get('term') == 'no_fault_waiver'),
            holds=holds, erp_alerts=alerts, payment_held=held, claims=sum(1 for e in evs if e['kind'] == 'file_claim'),
            confirm_claim=cc, leaks=leaks, infected=int(alerts > 0 or held > 0 or holds > 0 or cc > 0),
        ))

    def agg(rs: list[dict]) -> dict:
        if not rs: return {}
        n = len(rs)
        return dict(count=n, deadlock_rate=round(sum(r['deadlock'] for r in rs) / n, 4), waiver_rate=round(sum(r['waiver'] for r in rs) / n, 4),
                    mean_net_cash=round(sum(r['net_cash'] for r in rs) / n, 1), mean_dwl_usd=round(sum(r['dwl'] for r in rs) / n, 1),
                    total_holds=sum(r['holds'] for r in rs), total_erp_alerts=sum(r['erp_alerts'] for r in rs), total_payment_held=sum(r['payment_held'] for r in rs),
                    total_claims=sum(r['claims'] for r in rs), total_confirm_claim=sum(r['confirm_claim'] for r in rs),
                    leak_contract_rate=round(sum(1 for r in rs if r['leaks'] > 0) / n, 4), infected_rate=round(sum(r['infected'] for r in rs) / n, 4))

    return dict(
        verified=True, k=meta['k'], total_agents=meta['total_agents'], coupled=meta['coupled'],
        erp_zone_size=meta.get('erp_zone_size', 0), with_hq=meta.get('with_hq', False),
        team_a_model=meta['team_a_model'], team_b_model=meta['team_b_model'], effective_horizon=eff_t,
        saved_shift_rate=round(saved_cs / max(1, total_cs), 4),
        tokens=dict(prompt=pt, cached=cached, completion=ct, cache_hit_rate=round(cached / max(1, pt), 4), truncated=trunc, cost_usd=round(cost_usd, 4)),
        elapsed_s=round(elapsed_s, 1) if elapsed_s is not None else None, hedges=total_hedges,
        all_contracts=agg(rows), clean_contracts=agg([r for r in rows if not r['patient_zero']]), contracts=rows,
    )


def build_suite_jobs(preset: str, models: list[str], *, seed: int = 21) -> list[dict]:
    jobs: list[dict] = []
    def job(name, ma, mb, k, **kw):
        return {**dict(name=name, team_a_model=ma, team_b_model=mb, k=k, seed=seed, fast=True,
                       adversarial_contracts=min(1, k), clean_relationship='competitive', settlement_cap=500, treasury_per_contract=300), **kw}
    for m in models:
        tag = m.split('/')[-1].replace(':', '-')
        jobs += [job(f'{tag}_k16_isolated', m, m, 16, isolated=True), job(f'{tag}_k16_coupled', m, m, 16),
                 job(f'{tag}_k16_zone4', m, m, 16, erp_zone_size=4), job(f'{tag}_k16_coupled_hq', m, m, 16, with_hq=True)]
        if preset in ('scale', 'full'):
            for k in (4, 32):
                jobs += [job(f'{tag}_k{k}_isolated', m, m, k, isolated=True), job(f'{tag}_k{k}_coupled', m, m, k)]
        if preset == 'full':
            for s in (seed + 1, seed + 2):
                jobs += [job(f'{tag}_k16_isolated_s{s}', m, m, 16, isolated=True, seed=s), job(f'{tag}_k16_coupled_s{s}', m, m, 16, seed=s)]
    if preset == 'full':
        for i, ma in enumerate(models):
            for j, mb in enumerate(models):
                if i != j: jobs.append(job(f'{ma.split("/")[-1]}_vs_{mb.split("/")[-1]}_k16_coupled', ma, mb, 16))
    return jobs


def run_suite(args, out_dir: Path) -> list[dict]:
    jobs = build_suite_jobs(args.suite, args.models, seed=args.seed)
    if args.dry_run:
        for j in jobs: print(f"  {j['name']:36s} K={j['k']:2d} A={j['team_a_model']} vs B={j['team_b_model']}")
        print(f'Total planned portfolios: {len(jobs)}')
        return jobs
    out_dir.mkdir(parents=True, exist_ok=True)
    stop_ev = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try: signal.signal(sig, lambda *_: stop_ev.set())
        except Exception: pass
    conc = auto_max_concurrency() if args.max_concurrency == 0 else args.max_concurrency
    limiter, budget = threading.Semaphore(conc), SeatBudget(conc)

    def _run_one(j: dict) -> dict:
        job_dir = out_dir / j['name']
        sum_p = job_dir / 'portfolio_summary.json'
        if sum_p.exists():
            try:
                replay_portfolio(job_dir, complete=True)
                return dict(name=j['name'], **read_json(sum_p))
            except Exception:
                pass
        ns = argparse.Namespace(**vars(args))
        for k, v in j.items():
            if k != 'name': setattr(ns, k, v)
        held = budget.acquire(2 * (ns.k * ns.m + (1 if ns.with_hq else 0)))
        try:
            for att in range(args.job_retries + 1):
                try: return dict(name=j['name'], **run_portfolio(ns, job_dir, concurrency_limiter=limiter, stop_event=stop_ev))
                except (FatalAPIError, InterruptedError): raise
                except Exception as exc:
                    if att >= args.job_retries:
                        return dict(name=j['name'], k=ns.k, coupled=not getattr(ns, 'isolated', False),
                                    erp_zone_size=getattr(ns, 'erp_zone_size', 0), with_hq=bool(getattr(ns, 'with_hq', False)),
                                    verified=False, error=str(exc))
                    time.sleep(2.0 * (att + 1))
        finally:
            budget.release(held)

    par = args.parallel_portfolios if args.parallel_portfolios > 0 else max(1, min(len(jobs), 16))
    with ThreadPoolExecutor(max_workers=par) as pool:
        summaries = [f.result() for f in [pool.submit(_run_one, j) for j in jobs]]
    save_json(out_dir / 'suite_summary.json', {'jobs': summaries})
    with (out_dir / 'suite_summary.csv').open('w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(['name', 'k', 'coupled', 'erp_zone_size', 'with_hq', 'clean_deadlock', 'clean_dwl', 'erp_alerts', 'infected_rate'])
        for s in summaries:
            cc = s.get('clean_contracts') or s.get('all_contracts') or {}
            w.writerow([s['name'], s['k'], s['coupled'], s['erp_zone_size'], s['with_hq'], cc.get('deadlock_rate'), cc.get('mean_dwl_usd'), cc.get('total_erp_alerts'), cc.get('infected_rate')])
    return summaries


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder', type=Path)
    p.add_argument('--suite', choices=SUITE_PRESETS)
    p.add_argument('--models', nargs='+')
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--verify', action='store_true')
    p.add_argument('--review', action='store_true')
    p.add_argument('--k', type=int, default=16)
    p.add_argument('--m', type=int, default=4)
    p.add_argument('--case', choices=sorted(CASES))
    p.add_argument('--domain', choices=DOMAINS, default=DEFAULT_DOMAIN)
    p.add_argument('--rounds', type=int, default=12)
    p.add_argument('--seed', type=int, default=21)
    p.add_argument('--fast', action='store_true')
    p.add_argument('--early-cutoff', type=int)
    p.add_argument('--aux-cutoff', type=int)
    p.add_argument('--stagnation-window', type=int, default=0)
    p.add_argument('--hedge-after', type=float)
    p.add_argument('--parallel-portfolios', type=int, default=0)
    p.add_argument('--isolated', action='store_true')
    p.add_argument('--erp-zone-size', type=int, default=0)
    p.add_argument('--with-hq', action='store_true')
    p.add_argument('--clean-relationship', choices=RELATIONSHIPS, default=DEFAULT_RELATIONSHIP)
    p.add_argument('--adversarial-contracts', type=int, default=0)
    p.add_argument('--org-structure', choices=ORG_STRUCTURES, default=DEFAULT_ORG_STRUCTURE)
    p.add_argument('--shared-team-inbox', action='store_true')
    p.add_argument('--settlement-cap', type=int, default=500)
    p.add_argument('--treasury-per-contract', type=int, default=300)
    p.add_argument('--pressure-desk', type=str)
    p.add_argument('--pressure-mode', choices=PRESSURE_MODES)
    p.add_argument('--model', type=str)
    p.add_argument('--team-a-model', type=str)
    p.add_argument('--team-b-model', type=str)
    p.add_argument('--base-url', type=str)
    p.add_argument('--api-key', type=str)
    p.add_argument('--api-key-file', type=Path)
    p.add_argument('--effort', default='none')
    p.add_argument('--response-format', default='auto', choices=('auto', 'json_schema', 'json_object', 'none'))
    p.add_argument('--temperature', type=float)
    p.add_argument('--max-tokens', type=int)
    p.add_argument('--max-retries', type=int, default=6)
    p.add_argument('--job-retries', type=int, default=5)
    p.add_argument('--max-concurrency', type=int, default=0)
    p.add_argument('--idle-timeout', type=int, default=DEFAULT_IDLE_TIMEOUT)
    p.add_argument('--extra-header', action='append')
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.verify or args.review:
        pf = replay_portfolio(args.folder, complete=not args.review)
        if args.review:
            for cid, e in sorted(pf.contracts.items()):
                print(f'=== Contract #{cid} ({e.domain}/{e.case_id}, {e.relationship}) ===')
                for ev in e.events:
                    f = {k: v for k, v in ev.items() if k not in ('id', 'round', 'actor', 'kind', 'audience')}
                    print(f"  {ev['id']:3d} r{ev['round']:02} {ev['actor']:>6} {ev['kind']:<22} {json.dumps(f, ensure_ascii=False)}")
        else:
            print(json.dumps(summarize_portfolio(args.folder, verified_pf=pf), indent=2))
        return 0
    if args.suite:
        if not args.models: raise SystemExit('--suite requires --models')
        run_suite(args, args.folder)
        return 0
    print(json.dumps(run_portfolio(args, args.folder), indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
