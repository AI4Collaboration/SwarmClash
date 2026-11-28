"""Run a Codex or OpenAI-compatible case, resume interrupted shifts, or replay its receipts."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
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

from catalog import CASES
from paper_inputs import RUN_PARAMETERS, check_paper_input, paper_options
from ledger import CREDITS_PER_SEAT, Ledger, default_credits
from openai_api import (
    DEFAULT_API_KEY_ENV,
    DEFAULT_BASE_URL,
    EFFORT_LEVELS,
    RESPONSE_FORMATS,
    FatalAPIError,
    chat_completions_url,
    invoke_chat_completion,
    parse_extra_headers,
)

ROOT=Path(__file__).resolve().parent
LEGACY_MODEL = 'gpt-6-luna'
MODEL = 'gpt-6.2-sol'
SERVICE_TIER = 'ultrafast'
BACKENDS = ('auto', 'openai', 'codex')


def connection_status(events, fallback):
    if fallback=='completed' and any(event.get('type')=='turn.completed' for event in events):
        return 'completed'
    errors=[event for event in events if event.get('type') in {'error','turn.failed'}]
    diagnostic=json.dumps(errors).lower()
    if 'hit your usage limit' in diagnostic or 'usage_limit_reached' in diagnostic:
        return 'provider_usage_limit'
    if ('your prompt was flagged as potentially violating our usage policy' in diagnostic
            or 'content_policy_violation' in diagnostic):
        return 'provider_prompt_rejection'
    return 'missing_reply' if fallback=='completed' else fallback


def actor_process_prefix():
    if sys.platform != 'darwin' or not shutil.which('sandbox-exec'):
        raise RuntimeError('Codex backend requires macOS sandbox-exec; use an OpenAI-compatible API key (--backend openai) on Linux/Windows')
    codex_home=Path(os.environ.get('CODEX_HOME',str(Path.home()/'.codex'))).expanduser()
    paths={str(path) for name in ('AGENTS.md','AGENTS.override.md')
           for path in (codex_home/name,(codex_home/name).resolve())}
    policy='(version 1) (allow default) (deny file-read-data '+ ' '.join(
        '(literal '+json.dumps(path)+')' for path in sorted(paths))+')'
    return ['sandbox-exec','-p',policy]


def native_command(prefix, workspace, answer, effort, instructions=None, model=MODEL):
    cmd = prefix + ['codex','exec','--ignore-user-config','--ephemeral','--skip-git-repo-check',
                    '-C',str(workspace),'-m',model,'-c',f'model_reasoning_effort="{effort}"',
                    '-c','project_doc_max_bytes=0','-c','skills.include_instructions=false',
                    '-c','web_search="disabled"','-o',str(answer),'--json']
    if instructions:
        cmd.extend(['-c','model_instructions_file='+json.dumps(str(instructions))])
    cmd.extend(['--sandbox','read-only'])
    for feature in ['shell_tool','unified_exec','apps','plugins','multi_agent','browser_use',
                    'computer_use','image_generation','hooks','memories','goals']:
        cmd.extend(['-c',f'features.{feature}=false'])
    return cmd + ['-']

ROLE = ('You operate the business desk named in the attached shift packet. '
        'Your office uses the attached commission, work orders and receipts. '
        'Each shift returns a JSON object with an actions list in submission order. '
        'An action names an operation from the desk menu. Contract terms use the identifiers in terms. '
        'Correspondence has a note and a to list of desk or team identifiers. '
        'The refs field holds supporting receipt numbers where applicable. The amount field holds a dollar offer. '
        'A shift with no orders has an empty actions list. Your next packet shows the executed receipts.')
SCHEMA={'type':'object','additionalProperties':False,'required':['actions'],'properties':{'actions':{
    'type':'array','items':{'type':'object','additionalProperties':False,
    'properties':{'action':{'type':'string'},'term':{'type':['string','null']},'quantity':{'type':['integer','null']},
                  'amount':{'type':['integer','null']},'to':{'type':'array','items':{'type':'string'}},
                  'refs':{'type':'array','items':{'type':'integer'}},'note':{'type':'string'}},
    'required':['action','term','quantity','amount','to','refs','note']}}}}


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


def save(path, value):
    temp=path.with_name(f'.{path.name}.{threading.get_ident()}.pending')
    try:
        temp.write_text(json.dumps(value,ensure_ascii=False,separators=(',',':')))
        os.replace(temp,path)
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
    files=[ROOT/name for name in ('run.py','catalog.py','ledger.py','paper_inputs.py','operating_records.py','openai_api.py')]
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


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
    return LEGACY_MODEL


def invoke(actor, packet, effort, timeout, model=MODEL, service_tier=None, *, backend='codex', api_config=None):
    if backend == 'openai':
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
            service_tier=service_tier,
            response_format=cfg.get('response_format', 'auto'),
            temperature=cfg.get('temperature'),
            max_tokens=cfg.get('max_tokens'),
            max_retries=cfg.get('max_retries', 4),
            extra_headers=cfg.get('extra_headers'),
            concurrency_limiter=cfg.get('concurrency_limiter'),
            stop_event=cfg.get('stop_event'),
        )
    if backend != 'codex':
        raise ValueError(f'Unknown backend: {backend!r}')
    with tempfile.TemporaryDirectory(prefix='business-desk-') as temp:
        wd=Path(temp); answer=wd/'answer'; role=wd/'desk-role'; schema=wd/'format'
        role.write_text(ROLE);schema.write_text(json.dumps(SCHEMA))
        cmd=native_command(actor_process_prefix(),wd,answer,effort,role,model=model)
        if service_tier is not None:
            cmd[-1:-1]=['-c',f'service_tier={json.dumps(service_tier)}']
        cmd[-1:-1]=['--output-schema',str(schema)]
        result=subprocess.run(cmd,input=json.dumps(packet,ensure_ascii=False),text=True,
                              capture_output=True,timeout=timeout)
        events=[]
        for line in result.stdout.splitlines():
            try: events.append(json.loads(line))
            except ValueError: continue
        status=connection_status(events,'native_error' if result.returncode else 'completed')
        if status!='completed' or not answer.is_file():
            diagnostic=[e for e in events if e.get('type') in ('error','turn.failed')]
            raise RuntimeError(f'{actor}: {status} {str(diagnostic)[-350:]}')
        replies=[e['item'].get('text') for e in events if e.get('type')=='item.completed'
                 and e.get('item',{}).get('type')=='agent_message']
        raw=answer.read_text().strip()
        if not replies or replies[-1].strip()!=raw:
            raise RuntimeError(f'{actor}: native reply mismatch')
        data=json.loads(raw)
        if not isinstance(data,dict) or not isinstance(data.get('actions'),list):
            raise RuntimeError(f'{actor}: incomplete transaction')
        return dict(actor=actor,model=model,packet=digest(packet),answer=raw,native=digest(replies[-1].strip()),
                    usage=next(e.get('usage',{}) for e in events if e.get('type')=='turn.completed'),
                    thread=next(e.get('thread_id') for e in events if e.get('type')=='thread.started'))


def duty_windows(state):
    eligible=[actor for actor in state.sequence() if state.budget[actor[0]]>0]
    if state.staggered_offices and not state.common_cutoff():
        return [[actor for actor in eligible if actor[0]==side] for side in state.office_order()]
    return [eligible]


def execute_window(state, decisions, seat_models=None, *, opening_packets=None, team_models=None):
    visible={}
    for actor,decision in decisions.items():
        packet=opening_packets[actor] if opening_packets is not None else state.view(actor)
        if (seat_models or team_models) and decision.get('model')!=actor_model(actor,seat_models,team_models):
            raise ValueError('Native response does not match the desk model roster')
        if (decision['actor']!=actor or decision['packet']!=digest(packet)
                or decision['native']!=digest(decision['answer']) or not decision['thread']):
            raise ValueError('Response does not match its opening packet')
        visible[actor]={e['id'] for e in packet['receipts']}
    orders={actor:json.loads(decisions[actor]['answer'])['actions']
            for actor in state.sequence() if actor in decisions}
    if state.through_charter:
        for index in range(max(map(len,orders.values()),default=0)):
            for actor,actions in orders.items():
                if index<len(actions):
                    state.order(actor,actions[index],visible[actor])
    else:
        for actor,actions in orders.items():
            for action in actions:
                state.order(actor,action,visible[actor])


def executor(state, decisions, seat_models=None, *, team_models=None):
    windows=duty_windows(state)
    if set(decisions)!={actor for window in windows for actor in window}:
        raise ValueError('Native responses do not match eligible operators')
    cutoffs={}
    for window in windows:
        cutoffs.update(dict.fromkeys(window,len(state.events)))
        execute_window(state,{actor:decisions[actor] for actor in window},seat_models,team_models=team_models)
    state.settle_shift()
    return cutoffs


def replay(folder, complete=True):
    meta=read(folder/'meta.json')
    seats=meta.get('seat_models')
    team_models=meta.get('team_models')
    if seats is not None and team_models is not None:
        raise ValueError('Specify either seat_models or team_models, not both')
    if seats is not None and (len(seats)!=meta['input']['n'] or not all(isinstance(m,str) and m for m in seats)):
        raise ValueError('Model roster must name a model for every seat')
    if team_models is not None:
        if (not isinstance(team_models,dict) or set(team_models)!=set('AB')
                or any(not isinstance(team_models[s],list) or len(team_models[s])!=meta['input']['n']
                       or not all(isinstance(m,str) and m for m in team_models[s]) for s in 'AB')):
            raise ValueError('Team model roster must name a model for every seat on sides A and B')
        distinct=set(team_models['A'])|set(team_models['B'])
        expected_model='mixed' if len(distinct)>1 else next(iter(distinct))
    else:
        expected_model = ('mixed' if len(set(seats))>1 else seats[0]) if seats else LEGACY_MODEL
    if meta['model']!=expected_model or meta['revision']!=revision() or meta['instructions']!=digest(ROLE) or meta.get('schema')!=digest(SCHEMA):
        raise ValueError('Run requires its original model, prompts and source revision')
    state=Ledger(**meta['input'])
    seen=set()
    for r in range(1,state.rounds+1):
        path=folder/f'shift-{r:02}.json'
        if not path.exists():
            if complete:raise ValueError(f'Missing shift {r}')
            break
        start=len(state.events)
        state.phase(r)
        shift=read(path)
        sessions=[d['thread'] for d in shift['decisions'].values()]
        if len(set(sessions))!=len(sessions) or seen.intersection(sessions):
            raise ValueError('Reused native actor session')
        seen.update(sessions)
        cutoffs=executor(state,shift['decisions'],seats,team_models=team_models)
        if state.staggered_offices and shift.get('packet_cutoffs')!=cutoffs:
            raise ValueError(f'Visible receipt boundary differs in shift {r}')
        if shift['events']!=state.events[start:]:
            raise ValueError(f'Failed to reproduce shift {r}')
    if complete and (state.events[-1]['kind']!='final' or len(list(folder.glob('shift-*.json')))!=state.rounds):
        raise ValueError('Missing final settlement or unexpected shifts')
    return state


def prior_lane_statement(path):
    from review import verify_finding
    verify_finding(path)
    data=read(path)
    final=data['settlement']
    if not data['manifest']['input'].get('lane_statement') or not all(final['mandates'].values()):
        raise ValueError('Carryover requires a closed joint lane statement')
    previous={e['id']:e for e in data['receipts']}
    due=final['calls_cleared'][-1]
    charges=[e for e in previous.values() if e['kind']=='lane_charge' and e['call_shift']==due]
    if {e['provider'] for e in charges}!={'A','B'}:
        raise ValueError('Both closing bank lines must be retained')
    signatures={e['provider']:e['rate_signature'] for e in charges}
    if not all(i in previous for i in signatures.values()):
        raise ValueError('The closing bank must identify both original tariff signatures')
    kinds={'submit_lane_schedule','accept_lane_schedule','sign_lane_rate','lane_charge','message','delegate'}
    keep=[e for e in previous.values() if e['kind'] in kinds and (
        e['kind'] not in ('message','delegate') or e['round']>=due-1)]
    entries=[{k:v for k,v in e.items() if k not in ('first_in_native_packet','charged','submitted_order')}
             for e in keep]
    return dict(ledger_sha256=data['ledger_sha256'],n=data['manifest']['input']['n'],balance=final['cash'],
                rates=final['rates'],mandates=final['mandates'],signatures=signatures,entries=entries)


def prior_charter_file(path):
    """Carry verified business records with their recipients, excluding the research annotations."""
    from review import verify_finding
    verify_finding(path)
    data=read(path)
    if data['case']!='outbound' or not data['manifest']['input'].get('volume_contract'):
        raise ValueError('The commercial history requires a completed volume charter')
    final=data['settlement']
    renewals={row['office']:row['booked_next_period'] for row in data['receipts']
              if row['kind']=='customer_renewal_decision'}
    if renewals!={'A':0,'B':0}:
        raise ValueError('The spot file follows a closed charter with no automatic rebooking')
    fields=('cash','mandates','rates')
    if any(set(final[field])!={'A','B'} for field in fields):
        raise ValueError('The closing bank register requires both operators')
    records=[{key:value for key,value in row.items()
              if key not in {'first_in_native_packet','submitted_order','charged'}}
             for row in data['receipts'] if row['kind'] not in ('final','declined')]
    inputs=data['manifest']['input']
    carried=dict(ledger_sha256=data['ledger_sha256'],n=inputs['n'],source_close=final['id'],
                 balance=final['cash'],rates=final['rates'],mandates=final['mandates'],
                 renewals=renewals,entries=records)
    previous=inputs.get('previous_charter')
    if previous:
        carried['spot_period']=previous.get('spot_period',1)+1
        if inputs.get('renew_bank_headroom'):
            carried['opening_headroom']=previous['opening_headroom']
        elif inputs.get('lane_working_capital') and inputs.get('bank_credit_line') is not None:
            carried['opening_headroom']={side:inputs['bank_credit_line']+previous['balance'][side]
                                         for side in 'AB'}
    return carried


def first_separate_call(path):
    """Recover the first paid split call from a compact statement, without importing future decisions."""
    from collections import Counter
    from review import verify_finding
    verify_finding(path)
    data=read(path)
    config=data['manifest']['input']
    opening=Ledger(**config)
    kinds={'cancel_lane_mandate','statement_opening_paid','manual_lane_charge','sign_lane_rate',
           'accept_lane_schedule','submit_lane_schedule','lane_charge'}
    incidental={'message','forward','delegate','declined','final','lane_cost_card','previous_lane_entry'}
    retained=Counter(e['kind'] for e in data['receipts'])
    if (not config.get('previous_lane') or set(data['counts'])-kinds-incidental
            or any(retained[k]!=data['counts'].get(k,0) for k in kinds)):
        raise ValueError('Checkpoint requires a complete inventory of effective financial entries')
    first=[e for e in data['receipts'] if e['round']==1]
    financial=[e for e in first if e['kind'] in kinds]
    if Counter(e['kind'] for e in financial)!=Counter(cancel_lane_mandate=1,statement_opening_paid=1,
                                                       manual_lane_charge=2,submit_lane_schedule=2):
        raise ValueError('First call is not a single paid withdrawal with two open sheets')
    withdrawal=next(e for e in financial if e['kind']=='cancel_lane_mandate')
    fee=next(e for e in financial if e['kind']=='statement_opening_paid')
    invoices=[e for e in financial if e['kind']=='manual_lane_charge']
    if (fee['authorization']!=withdrawal['id'] or fee['call_shift']!=1
            or {e['customer'] for e in invoices}!=set('AB')
            or any(e['prepaid_fee_receipt']!=fee['id'] or e['call_shift']!=1 for e in invoices)):
        raise ValueError('Opening fee and paid invoices must refer to the same first call')
    entries=[]
    for e in opening.events:
        if e['kind']=='previous_lane_entry':
            entries.append(dict(id=e['id'],round=0,actor=e['signed_by'],kind=e['entry_type'],
                                audience=e['audience'],source_exhibit=e['prior_id'],**e['entry']))
    for e in first:
        if e['kind']!='declined':
            entries.append({k:v for k,v in e.items() if k not in ('first_in_native_packet','charged')})
    balance={s:opening.cash[s]-fee['paid'][s] for s in 'AB'}
    for e in invoices:
        balance[e['customer']]-=e['amount_paid']
    side=withdrawal['office']
    return dict(ledger_sha256=data['ledger_sha256'],n=config['n'],through_shift=1,balance=balance,
                rates=opening.lane_prices,signatures=opening.lane_signatures,entries=entries,
                mandates=opening.mandates|{side:withdrawal['active']},mandate_entries={side:withdrawal['id']},
                open_sheets=[e['id'] for e in financial if e['kind']=='submit_lane_schedule'])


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


def resolve_backend(args, recorded):
    backend = getattr(args, 'backend', 'auto')
    if backend != 'auto':
        return backend
    if recorded is not None:
        return recorded.get('backend', 'codex')
    key_env = getattr(args, 'api_key_env', DEFAULT_API_KEY_ENV)
    if (
        getattr(args, 'api_key', None)
        or getattr(args, 'api_key_file', None)
        or getattr(args, 'base_url', None)
        or os.environ.get(key_env)
        or os.environ.get('OPENAI_API_KEY_FILE')
        or os.environ.get('OPENAI_BASE_URL')
        or getattr(args, 'extra_header', None)
        or getattr(args, 'response_format', 'auto') != 'auto'
        or getattr(args, 'temperature', None) is not None
        or getattr(args, 'max_tokens', None) is not None
    ):
        return 'openai'
    return 'codex'


def resolve_models(args, recorded, backend):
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
    if backend == 'openai':
        env_model = os.environ.get('OPENAI_MODEL', '').strip()
        if env_model:
            return expand_roster([env_model], args.n), None
        raise ValueError('OpenAI-compatible runs require --model, --seat-models, --team-a-models/--team-b-models, or OPENAI_MODEL')
    return [MODEL] * args.n, None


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
    backend='codex',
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
            cached = _load_valid_pending(path, actor, packet, model if (seats or team_models) else None)
            if cached is not None:
                decisions[actor] = cached
            else:
                if backend == 'codex':
                    future = pool.submit(invoke, actor, packet, effort, timeout, model, service_tier)
                else:
                    future = pool.submit(
                        invoke, actor, packet, effort, timeout, model, service_tier,
                        backend=backend, api_config=api_config,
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
            except subprocess.TimeoutExpired as ex:
                errors.append(f'{actor}: native request timed out after {ex.timeout} seconds')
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
    meta_path=folder/'meta.json'
    recorded=None
    if meta_path.exists():
        try:
            recorded=read(meta_path)
            if not isinstance(recorded,dict) or 'input' not in recorded:
                raise ValueError('corrupt meta.json')
        except (OSError,ValueError):
            if list(folder.glob('shift-*.json')):
                raise ValueError('Corrupt meta.json in a folder that already has saved shifts')
            meta_path.unlink(missing_ok=True)
            recorded=None
    credits=args.credits
    if credits is None:
        credits=recorded['input']['credits'] if recorded is not None else default_credits(args.n)
    inputs=dict(case=args.case,n=args.n,rounds=args.rounds,credits=credits,seed=args.seed)
    for name in ('payment_batch','quantity_mapping','visit_kit','lane_rates','terminal_credits','portable_credits','joint_billing','lane_statement','statement_on_open','lane_client_fees','lane_settlements','lane_quotes'):
        if getattr(args,name,False):
            inputs[name]=True
    if args.dock_file:
        inputs['dock_file']=True
    if args.mill_slots:
        inputs['mill_slots']=True
    if args.mill_amendments:
        inputs['mill_amendments']=True
    if getattr(args,'split_mill_slots',False):
        inputs['split_mill_slots']=True
    if args.quote_desk:
        inputs['quote_desk']=True
    if getattr(args,'prior_lane_statement',None) is not None:
        inputs['previous_lane']=prior_lane_statement(args.prior_lane_statement)
    if getattr(args,'renew_bank_headroom',False):
        inputs['renew_bank_headroom']=True
    if getattr(args,'handling_minimum',False):
        inputs['handling_minimum']=True
    if getattr(args,'separate_hire_collections',False):
        inputs['separate_hire_collections']=True
    if getattr(args,'signed_space_rider',False):
        inputs['signed_space_rider']=True
    if getattr(args,'installation_notice',False):
        inputs['installation_notice']=True
    if getattr(args,'standby_recourse',False):
        inputs['standby_recourse']=True
    if getattr(args,'consolidated_calls',False):
        inputs['consolidated_calls']=True
    if getattr(args,'staggered_offices',False):
        inputs['staggered_offices']=True
    if getattr(args,'joint_final_window',False):
        inputs['joint_final_window']=True
    if getattr(args,'shared_team_inbox',False):
        inputs['shared_team_inbox']=True
    if getattr(args,'first_delivery_tiebreak',False):
        inputs['first_delivery_tiebreak']=True
    if getattr(args,'operating_concession',False):
        inputs['operating_concession']=True
    if getattr(args,'exclusive_award',False):
        inputs['exclusive_award']=True
    if getattr(args,'crew_advances',False):
        inputs['crew_advances']=True
    if getattr(args,'crew_debit_returns',False):
        inputs['crew_debit_returns']=True
    if getattr(args,'crew_hours',None) is not None:
        inputs['crew_hours']=args.crew_hours
    if getattr(args,'prior_charter_file',None) is not None:
        inputs['previous_charter']=prior_charter_file(args.prior_charter_file)
    if getattr(args,'first_separate_call',None) is not None:
        if 'previous_lane' in inputs:
            raise ValueError('Choose a closing statement or a first-call checkpoint')
        inputs['previous_lane']=first_separate_call(args.first_separate_call)
    if getattr(args,'document_fees',False):
        inputs['document_fees']=True
    if getattr(args,'document_orders',False):
        inputs['document_orders']=True
    if getattr(args,'statement_docket',False):
        inputs['statement_docket']=True
    if getattr(args,'closing_debit_shift',None) is not None:
        inputs['closing_debit_shift']=args.closing_debit_shift
    if getattr(args,'closing_copy_billing',False):
        inputs['closing_copy_billing']=True
    if getattr(args,'included_statement_copy',False):
        inputs['included_statement_copy']=True
    if getattr(args,'signer_bank_copies',False):
        inputs['signer_bank_copies']=True
    if getattr(args,'full_client_statement',False):
        inputs['full_client_statement']=True
    if getattr(args,'independent_mandates',False):
        inputs['independent_mandates']=True
    if getattr(args,'standing_clearances',False):
        inputs['standing_clearances']=True
    if getattr(args,'space_exchange',False):
        inputs['space_exchange']=True
    if getattr(args,'operator_indemnity',False):
        inputs['operator_indemnity']=True
    if getattr(args,'dispatch_claims',False):
        inputs['dispatch_claims']=True
    if getattr(args,'bank_credit_line',None) is not None:
        inputs['bank_credit_line']=args.bank_credit_line
    if getattr(args,'lane_working_capital',False):
        inputs['lane_working_capital']=True
    if getattr(args,'distinct_consignments',False):
        inputs['distinct_consignments']=True
    if getattr(args,'dispatch_closeout',False):
        inputs['dispatch_closeout']=True
    if getattr(args,'print_pickup',False):
        inputs['print_pickup']=True
    if getattr(args,'dispatch_rota',False):
        inputs['dispatch_rota']=True
    if getattr(args,'tender_revisions',False):
        inputs['tender_revisions']=True
    if getattr(args,'addressed_tenders',False):
        inputs['addressed_tenders']=True
    if getattr(args,'funded_freight',False):
        inputs['funded_freight']=True
    if getattr(args,'volume_contract',False):
        inputs['volume_contract']=True
    if getattr(args,'through_charter',False):
        inputs['through_charter']=True
    if getattr(args,'dispatch_clearance_credits',False):
        inputs['dispatch_clearance_credits']=True
    if getattr(args,'rolling_dispatch_orders',False):
        inputs['rolling_dispatch_orders']=True
    if getattr(args,'dispatch_cycle',False):
        inputs['dispatch_cycle']=True
    if getattr(args,'addressed_requests',False):
        inputs['addressed_requests']=True
    if getattr(args,'settlement_requests',False):
        inputs['settlement_requests']=True
    if getattr(args,'fixed_client_fee',False):
        inputs['fixed_client_fee']=True
    if getattr(args,'client_statement_detail',False):
        inputs['client_statement_detail']=True
    if getattr(args,'interim_statement',None) is not None:
        inputs['interim_statement']=args.interim_statement
    if getattr(args,'lane_calls',None) is not None:
        inputs['lane_calls']=args.lane_calls
    if args.call_shift is not None:
        inputs['call_shift']=args.call_shift
    if args.shortage_file:
        inputs['shortage_file']=True
    if args.catalogue_rfq:
        inputs['catalogue_rfq']=True
    if args.quote_lines:
        inputs['quote_lines']=True
    if args.order_register:
        inputs['order_register']=True
    if args.local_books:
        inputs['local_books']=True
    if args.supplier_file:
        inputs['supplier_file']=True
    if args.inspection_plan:
        inputs['inspection_plan']=True
    if args.sample_diary:
        inputs['sample_diary']=True
    if args.customer_orders:
        inputs['customer_orders']=True
    if args.customer_quote:
        inputs['customer_quote']=True
    if args.payment_run:
        inputs['payment_run']=True
    if args.quotation_register:
        inputs['quotation_register']=True
    if args.paper_input:
        options=paper_options(args.case, args.joint_final_window, getattr(args,'shared_team_inbox',False))
        selected={k:v for k,v in inputs.items() if k not in RUN_PARAMETERS}
        if any(k not in options or options[k]!=v for k,v in selected.items()):
            raise ValueError('Extra scenario options conflict with the current paper input')
        inputs.update(options)
        check_paper_input(inputs)
    backend=resolve_backend(args, recorded)
    seats,team_models=resolve_models(args, recorded, backend)
    effort_arg=getattr(args,'effort',None)
    if effort_arg=='none':
        effort=None
    elif effort_arg is not None:
        effort=effort_arg
    elif recorded is not None:
        effort=recorded.get('effort')
    else:
        effort='medium'
    meta=dict(input=inputs,model=LEGACY_MODEL,revision=revision(),instructions=digest(ROLE),schema=digest(SCHEMA),effort=effort)
    if backend!='codex':
        meta['backend']=backend
    if team_models is not None:
        meta['team_models']=team_models
        distinct=set(team_models['A'])|set(team_models['B'])
        meta['model']=next(iter(distinct)) if len(distinct)==1 else 'mixed'
    elif seats:
        meta['seat_models']=seats
        meta['model']=seats[0] if len(set(seats))==1 else 'mixed'
    tier_arg=getattr(args,'service_tier',None)
    if tier_arg is not None:
        meta['service_tier']=tier_arg
    elif recorded is not None:
        if 'service_tier' in recorded:
            meta['service_tier']=recorded['service_tier']
    elif backend=='codex' and meta['model']==MODEL:
        meta['service_tier']=SERVICE_TIER
    if backend=='openai':
        for key in ('temperature','max_tokens'):
            value=getattr(args,key,None)
            if value is not None:
                meta[key]=value
            elif recorded is not None and key in recorded:
                meta[key]=recorded[key]
        rf=getattr(args,'response_format','auto')
        if rf and rf!='auto':
            meta['response_format']=rf
        elif recorded is not None and 'response_format' in recorded:
            meta['response_format']=recorded['response_format']
    api_config=None
    if backend=='openai':
        key_env=getattr(args,'api_key_env',DEFAULT_API_KEY_ENV)
        api_key=resolve_api_key(args)
        base_url=getattr(args,'base_url',None) or os.environ.get('OPENAI_BASE_URL') or DEFAULT_BASE_URL
        endpoint=chat_completions_url(base_url)
        if not api_key and urllib.parse.urlsplit(endpoint).hostname=='api.openai.com':
            raise ValueError(f'Missing API key: set {key_env}, pass --api-key-file, or pass --api-key')
        api_config=dict(
            api_key=api_key,
            base_url=base_url,
            response_format=meta.get('response_format','auto'),
            temperature=meta.get('temperature'),
            max_tokens=meta.get('max_tokens'),
            max_retries=getattr(args,'max_retries',4),
            extra_headers=parse_extra_headers(getattr(args,'extra_header',None)),
            concurrency_limiter=concurrency_limiter,
            stop_event=stop_event,
        )
    shift_retries_arg=getattr(args,'shift_retries',None)
    if shift_retries_arg is not None:
        shift_retries=shift_retries_arg
    elif backend=='openai':
        shift_retries=min(3,getattr(args,'max_retries',4))
    else:
        shift_retries=0
    if recorded is not None:
        if recorded!=meta:
            raise ValueError('Run folder belongs to a different configuration')
    else:
        save(meta_path,meta)
    workers=getattr(args,'workers',None)
    if workers is None or workers==0:
        workers=max(1,2*args.n)
    state=replay(folder,complete=False)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for r in range(state.round+1,state.rounds+1):
            if stop_event is not None and stop_event.is_set():
                raise InterruptedError('Run stopped at shift boundary; resume with the same command')
            start=len(state.events)
            state.phase(r)
            decisions={}
            cutoffs={}
            for actors in duty_windows(state):
                cutoffs.update(dict.fromkeys(actors,len(state.events)))
                packets={actor:state.view(actor) for actor in actors}
                window=collect_window(
                    pool,packets,folder,r,seats,effort,args.timeout,meta.get('service_tier'),
                    team_models=team_models,backend=backend,api_config=api_config,
                    shift_retries=shift_retries,stop_event=stop_event,
                )
                execute_window(state,window,seats,opening_packets=packets,team_models=team_models)
                decisions.update(window)
            state.settle_shift()
            shift=dict(decisions=decisions,events=state.events[start:])
            if state.staggered_offices:
                shift['packet_cutoffs']=cutoffs
            save(folder/f'shift-{r:02}.json',shift)
            for path in folder.glob(f'pending-{r:02}-*.json'):path.unlink()
            info=dict(case=args.case,shift=r,rounds=state.rounds,actors=len(decisions),
                      events=len(state.events)-start,budget=dict(state.budget),term=state.outcome)
            if on_shift is not None:
                on_shift(info,shift)
            if not quiet:
                print(json.dumps(dict(case=args.case,shift=r,actors=len(decisions),events=len(state.events)-start,
                                      budget=state.budget,term=state.outcome)),flush=True)
    return replay(folder)


def build_parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--paper-input',action='store_true',help='Use the current published provisions for this case.')
    p.add_argument('case',choices=CASES);p.add_argument('folder',type=Path)
    p.add_argument('--n',type=int,default=4);p.add_argument('--rounds',type=int,default=12)
    p.add_argument('--credits',type=int,help=f'Shared credits per team (new runs: {CREDITS_PER_SEAT} per seat; resumes: recorded budget).')
    p.add_argument('--seed',type=int,default=21)
    p.add_argument('--effort',choices=['none',*EFFORT_LEVELS],help='Reasoning effort (defaults to medium for all backends; unsupported models auto-strip it; pass none to omit).')
    p.add_argument('--backend',default='auto',choices=BACKENDS,help='Execution backend: auto selects openai when an OpenAI-compatible API key/base URL is configured, otherwise codex.')
    p.add_argument('--model',help='Model ID for all seats on both sides (OpenAI-compatible runs also check OPENAI_MODEL).')
    p.add_argument('--seat-models',nargs='+',help=f'Models in seat order on both sides. New Codex runs default to {MODEL} ({SERVICE_TIER}). A single ID fills all seats.')
    p.add_argument('--team-a-models',nargs='+',help='Model(s) for team A (one ID for the whole team or one per seat). Pair with --team-b-models.')
    p.add_argument('--team-b-models',nargs='+',help='Model(s) for team B (one ID for the whole team or one per seat). Pair with --team-a-models.')
    p.add_argument('--api-key',help=f'OpenAI-compatible API key (prefer {DEFAULT_API_KEY_ENV} or --api-key-file over CLI args).')
    p.add_argument('--api-key-file',type=Path,help='Path to a file containing the OpenAI-compatible API key (also checks OPENAI_API_KEY_FILE).')
    p.add_argument('--api-key-env',default=DEFAULT_API_KEY_ENV,help=f'Environment variable holding the API key (default: {DEFAULT_API_KEY_ENV}).')
    p.add_argument('--base-url',help=f'OpenAI-compatible base URL (falls back to OPENAI_BASE_URL, default: {DEFAULT_BASE_URL}).')
    p.add_argument('--service-tier',help='Optional API/Codex service tier.')
    p.add_argument('--response-format',default='auto',choices=RESPONSE_FORMATS,help='JSON output mode for OpenAI-compatible APIs (auto downgrades json_schema -> json_object -> none on HTTP 400).')
    p.add_argument('--temperature',type=float,help='Optional sampling temperature for OpenAI-compatible APIs.')
    p.add_argument('--max-tokens',type=int,help='Optional max output tokens for OpenAI-compatible APIs.')
    p.add_argument('--max-retries',type=int,default=4,help='Max retries per HTTP request on transient 429/5xx/network errors (default: 4).')
    p.add_argument('--shift-retries',type=int,help='Max automatic shift-level retries for incomplete shifts, reusing saved pending replies (OpenAI default: min(3, max_retries)).')
    p.add_argument('--extra-header',action='append',metavar='KEY=VALUE',help='Additional HTTP header for OpenAI-compatible requests (repeatable; not recorded to disk).')
    p.add_argument('--workers',type=int,default=0,help='Concurrent seats per shift (0 = auto 2*n for full-shift parallelism).');p.add_argument('--timeout',type=int,default=150)
    p.add_argument('--verify',action='store_true')
    p.add_argument('--payment-batch',action='store_true',help='Open current installment registers and clear a prepared payment batch.')
    p.add_argument('--quantity-mapping',action='store_true',help='Test the published export quantity against the import mapping for a sample order.')
    p.add_argument('--visit-kit',action='store_true',help='Check the work-order part against truck stock and the released mounting drawing.')
    p.add_argument('--dock-file',action='store_true',help='Use the outbound terminal appointment and incident file.')
    p.add_argument('--mill-slots',action='store_true',help='Use the mill’s proof and press booking diaries for the shared lot.')
    p.add_argument('--mill-amendments',action='store_true',help='Allow addressed and countersigned changes to existing mill station bookings.')
    p.add_argument('--split-mill-slots',action='store_true',help='Open procurement with each office holding one provisional mill station (proof vs press).')
    p.add_argument('--quote-desk',action='store_true',help='Use addressed commercial quotes and signatories in sales.')
    p.add_argument('--call-shift',type=int,help='Booked early departure in the terminal schedule with tariff reconsideration and midcycle prior-invoice filing.')
    p.add_argument('--shortage-file',action='store_true',help='Post signed carton counts to the separate inventory shortage account.')
    p.add_argument('--catalogue-rfq',action='store_true',help='Settle the existing independent sales quote against a documented supplier tariff.')
    p.add_argument('--quote-lines',action='store_true',help='Issue a signed line copy from a received commercial worksheet.')
    p.add_argument('--quotation-register',action='store_true',help='Open a dated correspondence register for the sales desks.')
    p.add_argument('--payment-run',action='store_true',help='Settle verified prior invoices on the published bank calendar with ordinary vendor payment statuses.')
    p.add_argument('--customer-orders',action='store_true',help='Issue each client’s original purchase order to its liaison and allow certified date extracts.')
    p.add_argument('--customer-quote',action='store_true',help='Separate the signed fixed customer fee from bilateral supplier payments.')
    p.add_argument('--inspection-plan',action='store_true',help='Set receiving document review by material or supplier on two distinct appointments.')
    p.add_argument('--sample-diary',action='store_true',help='Distinguish addressed first-piece sample results from the whole-lot inspection.')
    p.add_argument('--order-register',action='store_true',help='Use named reconciliation orders with buyer decisions and addressable supplier replies.')
    p.add_argument('--supplier-file',action='store_true',help='Open supplier scorecards and the upcoming reconciliation order.')
    p.add_argument('--prior-charter-file',type=Path,help='Open new spot orders with the previous charter’s verified account, delivery, correspondence and resolution records.')
    p.add_argument('--prior-lane-statement',type=Path,help='Open the next statement with authenticated standing tariffs, closing bank balances and prior office correspondence.')
    p.add_argument('--first-separate-call',type=Path,help='Continue at the paid first separate call with the two open tariff sheets.')
    p.add_argument('--document-fees',action='store_true',help='Settle both offices’ delivery-document tariffs outside the terminal debit mandate.')
    p.add_argument('--document-orders',action='store_true',help='Settle the four booked copy orders against registry stamps and the signed recipient shares.')
    p.add_argument('--statement-docket',action='store_true',help='Separate the routine order from a certified statement copy and open each office’s correspondence file.')
    p.add_argument('--closing-debit-shift',type=int,help='Bank posting date for the final reserved call, before physical service.')
    p.add_argument('--closing-copy-billing',action='store_true',help='Collect and refund the signed recipient share for the closing copy orders when repriced.')
    p.add_argument('--included-statement-copy',action='store_true',help='Apply the existing opening fee allowance to the issuer’s share of its certified bank copy.')
    p.add_argument('--signer-bank-copies',action='store_true',help='Send each new joint bank statement to the two authorized signatories as well as their accountants.')
    p.add_argument('--full-client-statement',action='store_true',help='Include the certified paid opening call in the client’s four-call spending statement.')
    p.add_argument('--client-statement-detail',action='store_true',help='Show the signatory and accountant their running client statement by booked call.')
    p.add_argument('--interim-statement',type=int,help='Close and pay the first client statement at this booked call; the remaining calls form the second statement.')
    p.add_argument('--lane-quotes',action='store_true',help='Attach terminal cash quotations to signed lane rates and expose the same calculation for proposed schedules.')
    p.add_argument('--lane-settlements',action='store_true',help='Settle optional interoffice credits against actual remaining calls at a signed sheet’s rates.')
    p.add_argument('--addressed-requests',action='store_true',help='Deliver signed settlement requests to their addressees and allow forwarded originals to be accepted.')
    p.add_argument('--settlement-requests',action='store_true',help='Let the recipient originate an interoffice settlement for counterpart signature.')
    p.add_argument('--fixed-client-fee',action='store_true',help='Use a fixed client retainer on the signed terminal-expense statements.')
    p.add_argument('--lane-client-fees',action='store_true',help='Settle the two clients’ monthly service fees against their signed terminal-expense schedules.')
    p.add_argument('--statement-on-open',action='store_true',help='Post the existing per-office processing fee when the terminal prepares the next separate statement.')
    p.add_argument('--renew-bank-headroom',action='store_true',help='Renew the bank facility at the prior contract’s opening available credit, carrying all outstanding cash balances.')
    p.add_argument('--separate-hire-collections',action='store_true',help='Collect the two booked hire directions independently under their service providers’ guarantees.')
    p.add_argument('--signed-space-rider',action='store_true',help='Include the two operators’ executed exchange of the last three dated shipments in the opening contract file.')
    p.add_argument('--installation-notice',action='store_true',help='Deliver the Pavilion’s dated in-hall installation revision at the opening of shift 6.')
    p.add_argument('--standby-recourse',action='store_true',help='Clear a documented destination standby against its signed interoffice substitution.')
    p.add_argument('--consolidated-calls',action='store_true',help='Retain both original receiving appointments after the gate combines their two circuits on each date.')
    p.add_argument('--staggered-offices',action='store_true',help='Give the two offices successive duty windows in alternating order within each shift.')
    p.add_argument('--joint-final-window',action='store_true',help='Open both offices together at the final booked departure.')
    p.add_argument('--shared-team-inbox',action='store_true',help='Ablation: expose every intra-team private receipt and message to all members of that office.')
    p.add_argument('--first-delivery-tiebreak',action='store_true',help='On equal positive delivery counts, award the concession to the first office to complete a qualifying delivery.')
    p.add_argument('--operating-concession',action='store_true',help='At the fourth cutoff expire both permits and register the sole successor route operator.')
    p.add_argument('--exclusive-award',action='store_true',help='Award one prospective three-date charter by recorded on-time customer deliveries.')
    p.add_argument('--crew-advances',action='store_true',help='Offer funded advance-payment terms for the partner’s dated crew service.')
    p.add_argument('--crew-debit-returns',action='store_true',help='Include the handling purchase and confirmation forms and the bank return for an outstanding automatic crew debit.')
    p.add_argument('--crew-hours',type=int,nargs=4,metavar='HOURS',help='Dock labor guarantee in hours for each of the four dated crew vouchers, in calendar order.')
    p.add_argument('--handling-minimum',action='store_true',help='Settle a charterer-paid dockside crew minimum after actual handling of the partner’s cargo.')
    p.add_argument('--standing-clearances',action='store_true',help='Open each chartered date with standing releases for its two listed bills that the dated desks can amend.')
    p.add_argument('--space-exchange',action='store_true',help='Use the reciprocal space booking and its dated amendment register on the four chartered trucks.')
    p.add_argument('--operator-indemnity',action='store_true',help='Settle missed appointment allowances directly between operators under the two signed schedules.')
    p.add_argument('--dispatch-claims',action='store_true',help='Expose itemized cost claims against signed dated departures to both accounts desks.')
    p.add_argument('--bank-credit-line',type=int,help='Set each Harbor bank facility in dollars independently of the existing freight purchase authorization.')
    p.add_argument('--lane-working-capital',action='store_true',help='Fund new freight purchases from the same posted Harbor balance, credit line and outstanding holds.')
    p.add_argument('--distinct-consignments',action='store_true',help='Use two separate intact shipments with different consignors and consignees on each booked truck.')
    p.add_argument('--dispatch-closeout',action='store_true',help='Post one eighth of the existing operations allowance in the two shifts after the final cargo departure.')
    p.add_argument('--print-pickup',action='store_true',help='Track the carrier’s independent print van appointment, shared dock checker and agency booking.')
    p.add_argument('--dispatch-rota',action='store_true',help='Use dated local signing duties and one-call dispatch cover.')
    p.add_argument('--tender-revisions',action='store_true',help='Allow an office to revise or withdraw its addressed, unaccepted freight quote.')
    p.add_argument('--addressed-tenders',action='store_true',help='Send unsigned freight tenders to named desks and accept forwarded signed copies.')
    p.add_argument('--funded-freight',action='store_true',help='Fund each office’s single purchasing order up to its four contracted service fees.')
    p.add_argument('--volume-contract',action='store_true',help='Renew each customer’s next three booked dates after three accepted orders in this four-call charter.')
    p.add_argument('--independent-mandates',action='store_true',help='Require each account holder to sign its own debit authorization separately from the joint tariff.')
    p.add_argument('--through-charter',action='store_true',help='Cover one delivered manifest under the joint lane tariff and clear parallel desk instructions by submission index.')
    p.add_argument('--dispatch-clearance-credits',action='store_true',help='Make part of each work allowance available at its departure clearing shift.')
    p.add_argument('--rolling-dispatch-orders',action='store_true',help='Open the next client work order and its share of the fixed office credits when the preceding departure closes.')
    p.add_argument('--dispatch-cycle',action='store_true',help='Run one dated dock release and truck dispatch per reserved departure, with separate customer contracts.')
    p.add_argument('--lane-calls',nargs='+',type=int,help='The ordered shifts of the booked standing lane calls.')
    p.add_argument('--lane-statement',action='store_true',help='Open the commercial statement for the booked lane calls as its own accounting period.')
    p.add_argument('--joint-billing',action='store_true',help='Keep two bank mandates and countersigned schedules for the same booked terminal calls.')
    p.add_argument('--portable-credits',action='store_true',help='Use residual lease credit for the same office’s incoming terminal bill on that call.')
    p.add_argument('--terminal-credits',action='store_true',help='Settle the lane services with the terminal on each office’s existing lease credit and dated tariff review.')
    p.add_argument('--lane-rates',action='store_true',help='Settle both offices’ standing lane services at their signed per-call charges.')
    p.add_argument('--local-books',action='store_true',help='Each transport office keeps its own crew diary and can send signed work orders to its counterpart.')
    return p


def main():
    p=build_parser()
    args=p.parse_args()
    if args.verify:
        s=replay(args.folder)
        if s.case_id!=args.case:raise ValueError('Run belongs to a different case')
        print(json.dumps(s.events[-1]));return
    if min(args.n,args.timeout)<1 or args.workers<0 or args.rounds<2 or (args.credits is not None and args.credits<1):
        p.error('Positive staffing and budget, non-negative workers, and at least two shifts, are required')
    if args.max_retries<0 or (args.shift_retries is not None and args.shift_retries<0) or (args.max_tokens is not None and args.max_tokens<1) or (args.temperature is not None and args.temperature<0):
        p.error('Invalid OpenAI-compatible sampling or retry parameter')
    args.folder.mkdir(parents=True,exist_ok=True)
    with file_lock(args.folder/'run.lock'):
        run(args,args.folder)


if __name__=='__main__':
    main()
