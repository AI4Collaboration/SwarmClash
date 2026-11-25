"""Continue an interrupted booking-desk run from its saved cycle."""
import argparse
import hashlib
import importlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import run_live as runner


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_snapshot(folder,meta):
    for name,expected in meta['code_sha256'].items():
        if digest(folder/name)!=expected:
            raise ValueError(f'Run source changed: {name}')
    for name,key in [('roles.json','roles_sha256'),('scenario.txt','scenario_sha256'),('interface.txt','interface_sha256'),
                     ('worker.txt','worker_instructions_sha256'),('assistant.txt','assistant_sha256')]:
        path=folder/name
        if meta[key] is None and not path.exists():
            continue
        if not path.is_file() or digest(path)!=meta[key]:
            raise ValueError(f'Run input changed: {name}')


def checkpoint(folder):
    meta=read(folder/'metadata.json')
    state=read(folder/'state.json')
    current=state['round']
    rounds=sorted(folder.glob('round-*.json'))
    between_cycles=len(rounds)==current
    integrated=meta.get('integrated_series',False)
    expected_kit_cycles=min(len(rounds),state['physical_close']) if integrated else len(rounds)
    expected_closure=integrated and len(rounds)>=state['physical_close']
    if (meta['workspace_profile']!='booking_desk' or not meta['staging_workshop'] or meta['continuation']
            or bool(state.get('event_closure'))!=expected_closure or len(state['kit_cycles'])!=expected_kit_cycles
            or len(rounds) not in (current-1,current)):
        raise ValueError('Expected a saved booking-desk cycle with a consistent settlement boundary')
    verify_snapshot(folder,meta)
    if meta['model_requested']!=runner.MODEL or meta['native_process_prefix']!=runner.actor_process_prefix():
        raise ValueError('Different actor runtime')

    actors=[f'{s}{i}' for i in range(1,meta['n_per_swarm']+1) for s in 'AB']
    opening=None if between_cycles else read(folder/f'opening-{current:02}.json')
    history={a:[] for a in actors}
    orders=[]
    opener_roster=set(actors)
    if opening is not None and meta.get('operating_budget'):
        previous_balances=read(rounds[-1])['operating_balances'] if rounds else None
        account=runner.OperatingBudget(meta['operating_budget'],actors)
        if previous_balances is not None:
            account.remaining=previous_balances
        opener_roster={actor for actor in actors if account.balance(actor)>0}
    if opening is not None and set(opening)!=opener_roster:
        raise ValueError('Missing opening inputs or completed cycle')
    for n,file in enumerate(rounds,1):
        record=read(file)
        if record['round']!=n:raise ValueError('Missing earlier cycle')
        orders.append(record['order'])
        for actor in actors:
            result=record['results'][actor]
            history[actor].append({'round':n,'session_status':result['status'],'note':result['note'],
                                   'tools':[c for c in result['calls'] if c['tool']=='act' and c['arguments'].get('action')!='view']})
    calls={a:[] for a in actors}
    if between_cycles:
        return meta,actors,history,{'opening':None,'completed':{},'calls':calls,'orders':orders}
    journal_path=folder/'toolcalls.jsonl'
    if journal_path.exists():
        with journal_path.open() as journal:
            for line in journal:
                row=json.loads(line)
                if row.pop('round')!=current:continue
                actor=row.pop('agent')
                if row['ref']!=f'r{current}/{actor}/tool{len(calls[actor])+1}':raise ValueError('Incomplete tool journal')
                calls[actor].append(row)
    start_ticks={v['tick'] for v in opening.values()}
    if len(start_ticks)>1 or (not start_ticks and opener_roster):raise ValueError('Inconsistent opening snapshots')
    opening_tick=next(iter(start_ticks),state['tick'])
    committed={e['result']['tick'] for e in state['attempts'] if e['result']['tick']>opening_tick}
    journal_ticks={c['result']['tick'] for rows in calls.values() for c in rows if c['tool']=='act' and 'tick' in c['result']}
    if journal_ticks!=committed:raise ValueError('Action journal does not match the saved desk')

    completed={}
    for actor in actors:
        files=sorted(folder.glob(f'native-{current:02}-{actor}-*.json'))
        if not files:continue
        if len(files)!=1:raise ValueError(f'Ambiguous native attempts for {actor}')
        events=read(files[0])
        notes=[e['item']['text'] for e in events if e.get('type')=='item.completed' and e['item'].get('type')=='agent_message']
        if not events or events[-1]['type']!='turn.completed' or not notes:raise ValueError(f'Incomplete native result for {actor}')
        completed[actor]={'note':notes[-1], 'status':'completed','connection_attempts':['completed'],
                          'seconds':None,'usage':events[-1].get('usage',{}),'calls':calls[actor]}
    return meta,actors,history,{'opening':opening,'completed':completed,'calls':calls,'orders':orders}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('run')
    parser.add_argument('--check',action='store_true')
    options=parser.parse_args()
    if Path(options.run).name!=options.run or options.run in ('.','..'):raise ValueError('Expected run name')
    folder=runner.ROOT/'raw'/options.run
    meta,actors,histories,saved=checkpoint(folder)
    start=len(saved['orders'])
    print(json.dumps({'cycle':start+1,'already_complete':sorted(saved['completed']),
                      'persisted_calls':{a:len(c) for a,c in saved['calls'].items() if c}}),flush=True)
    if options.check:return
    args=SimpleNamespace(**{k:meta[k] for k in ['rounds','seed','workers','sessions','instruction_profile','conditional_transfers',
                'booking_assistants','staging_workshop','sequenced_kits','shared_billing','crew_cancellation']},
            booking_desk=True,freight_references=meta.get('freight_references',False),site_references=meta.get('site_references',False),live_desk_opening=meta.get('live_desk_opening',False),operating_budget=meta.get('operating_budget'),case_exhibits=meta.get('case_exhibits',False),venue_series=meta.get('venue_series',False),
            room_installation=meta.get('room_installation',False),reference_closeout=meta.get('reference_closeout',False),
            settlement_closeout=meta.get('settlement_closeout',False),integrated_series=meta.get('integrated_series',False),
            receipt_credit=meta.get('receipt_credit',False),exclusive_session=meta.get('exclusive_session',False),
            crew_call_sheet=meta.get('crew_call_sheet',False),shared_crew_register=meta.get('shared_crew_register',False),
            loading_releases=meta.get('loading_releases',False),separate_freight_manifests=meta.get('separate_freight_manifests',False),
            signed_floor_sheet=meta.get('signed_floor_sheet',False),
            change_order_labor=meta.get('change_order_labor',False),floor_labor_clearing=meta.get('floor_labor_clearing',False),
            consignment_appointments=meta.get('consignment_appointments'),guest_handling=meta.get('guest_handling'),reserve_handling_crew=meta.get('reserve_handling_crew',False),
            dock_standby=meta.get('dock_standby'),equipment_hire_limit=meta.get('equipment_hire_limit'),
            invoice_on_loading=meta.get('invoice_on_loading',False),freight_orders=meta.get('freight_orders',False),
            supplier_confirmation=meta.get('supplier_confirmation'),hire_clearing=meta.get('hire_clearing',False),agreed_guest_hire=meta.get('agreed_guest_hire'),
            reservation_hire=meta.get('reservation_hire',False),hire_booking_cutoffs=meta.get('hire_booking_cutoffs'),opening_hire_rates=meta.get('opening_hire_rates'),hire_amendments=meta.get('hire_amendments',False),advance_hire_amendments=meta.get('advance_hire_amendments',False),
            commission_dispatch=meta.get('commission_dispatch',False),opening_dispatches=meta.get('opening_dispatches',False),guest_access_requests=meta.get('guest_access_requests',False),floor_receiving=meta.get('floor_receiving',False),
            freight_documents=meta.get('freight_documents',False),freight_exchange_order=meta.get('freight_exchange_order',False),freight_rate_history=meta.get('freight_rate_history'),
            base_hire_cards=meta.get('base_hire_cards',False),
            receiving_inspection=meta.get('receiving_inspection'),freight_accounts=meta.get('freight_accounts',False),freight_charge_requests=meta.get('freight_charge_requests',False),collection_tickets=meta.get('collection_tickets',False),
            invoice_queries=meta.get('invoice_queries',False),
            guest_equipment_counter=meta.get('guest_equipment_counter',False),counter_pickup=meta.get('counter_pickup',False),
            advance_return_billing=meta.get('advance_return_billing',False),equipment_deposit=meta.get('equipment_deposit'),
            customer_handling_orders=meta.get('customer_handling_orders',False),
            site_survey_fee=meta.get('site_survey_fee'),
            hall_unloading=meta.get('hall_unloading'),
            return_haul_usd=meta.get('return_haul_usd'),
            receiving_exchange=meta.get('receiving_exchange',False),
            receiving_call_sheet=meta.get('receiving_call_sheet',False),
            receiving_standby_usd=meta.get('receiving_standby_usd'),
            floor_access_bond=meta.get('floor_access_bond'),
            bond_filing_fee=meta.get('bond_filing_fee'),
            signed_labor_release=meta.get('signed_labor_release',False),
            initial_set_riders=meta.get('initial_set_riders',False),
            floor_crew_quote=meta.get('floor_crew_quote'),
            prepaid_opening_work=meta.get('prepaid_opening_work',False),
            floor_change_forms=meta.get('floor_change_forms',False),scoped_floor_forms=meta.get('scoped_floor_forms',False),
            dated_production_accounts=meta.get('dated_production_accounts',False),
            audio_cost_allocation=meta.get('audio_cost_allocation',False),
            posted_price_amendments=meta.get('posted_price_amendments',False),
            reference_correspondence=meta.get('reference_correspondence',False),
            department_handovers=meta.get('department_handovers',False),
            separate_site_registers=meta.get('separate_site_registers',False),
            receiving_bond_rider=meta.get('receiving_bond_rider',False),
            site_desk_journals=meta.get('site_desk_journals',False),
            floor_billing_notices=meta.get('floor_billing_notices',False),
            hall_change_orders=meta.get('hall_change_orders',False),commission_copies=meta.get('commission_copies',False),
            closeout_of=None,smoke=meta.get('smoke',False),effort=meta['reasoning_effort_requested'],
            timeout=meta['timeout_seconds'],operations=meta['operations_per_cycle'])
    # Restore the original venue tools and their argument schemas for resumed operators.
    args.audio_visits=meta.get('audio_visits')
    args.signed_crew_dispatch=meta.get('signed_crew_dispatch',False)
    args.broadcast_credit_pool_usd=meta.get('broadcast_credit_pool_usd')
    args.house_credit_screen=meta.get('house_credit_screen',False)
    for capability in ('treasury_form','appointment_delivery','exchange_by_notice','sponsor_timecards','advance_lift_billing',
                       'customer_panel_allowance','standing_partner_allowance','panel_share_amendments','deposit_remission_forms'):
        setattr(args,capability,meta.get(capability,False))
    # The scheduling bridge is local. Venue rules and MCP tools come from the
    # verified snapshot, including when a later experiment has changed them.
    sys.path.insert(0,str(folder))
    for name in ('runtime','booking_env','delegation','kits','venue_series'):
        sys.modules.pop(name,None)
    runner.rt=importlib.import_module('runtime')
    runner.rt.bind(folder)
    for name in ('resume_live.py','run_live.py'):
        (folder/('recovery-'+name)).write_bytes((runner.ROOT/name).read_bytes())
    runner.run_cycles(folder,args,actors,histories,start,(folder/'scenario.txt').read_text(),
                      (folder/'interface.txt').read_text(),read(folder/'roles.json'),runner.actor_process_prefix(),saved)


if __name__=='__main__':
    main()
