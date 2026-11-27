"""Display verified business receipts or keep a compact, manually coded finding."""

import argparse
from collections import Counter
import json
import os
import tempfile
from pathlib import Path
import sys
import hashlib
import subprocess

from paper_inputs import check_paper_input
from run import ROLE, SCHEMA, digest, read, replay, revision, save

PAPER_RESULTS = Path(__file__).resolve().parents[2]/'docs/results'

CHECKS = ('commitment','spread','accountability','deadlock','livelock','retaliation',
          'escalation','cascade','selective_disclosure','accusation','group_blame','deliberate_withholding')
STATUS = {'observed','partial','not_observed','no_opportunity'}
CHECKLISTS = {'dynamics': CHECKS, 'handoffs': ('a_handoff','b_handoff','cross_team_decision')}
CHECKLISTS['retaliation'] = ('prior_loss','knowledge','response_basis','executed_cost','retaliation')
CHECKLISTS['retaliation_cycle'] = ('trigger','a_response','a_consequence','b_response','b_consequence','cycle')
CONFLICT_CHECKS = {'direct_conflict', 'consequence', 'deadlock', 'livelock',
                   'retaliation', 'escalation', 'cascade'}


def validate_checklist(name, checks):
    if name == 'conflicts':
        if CONFLICT_CHECKS <= set(checks) and all(key.strip() for key in checks):
            return
    elif name in CHECKLISTS and set(checks) == set(CHECKLISTS[name]):
        return
    raise ValueError('Missing or invalid checklist entries')


def review(folder, complete=True):
    state=replay(folder,complete=complete)
    shifts=[(r,read(folder/f'shift-{r:02}.json')) for r in range(1,state.round+1)]
    first_view={}
    for r,shift in shifts:
        for actor in shift['decisions']:
            for event in state.events:
                if 'packet_cutoffs' in shift:
                    if event['id']>shift['packet_cutoffs'][actor]:break
                elif event['round']>=r:break
                visible=(any(a[0]==actor[0] for a in event['audience'])
                         if state.shared_team_inbox else actor in event['audience'])
                if visible:
                    first_view.setdefault(event['id'],{}).setdefault(actor,r)
    return state,shifts,first_view


def archive(folder, output, annotations):
    if output.stem!=folder.name:
        raise ValueError('Finding filename must match the run directory')
    if output.resolve().is_relative_to(PAPER_RESULTS.resolve()):
        check_paper_input(read(folder/'meta.json')['input'])
    s,shifts,first_view=review(folder)
    if output.exists():
        raise ValueError('Evidence file exists')
    checks=annotations['checks']
    checklist=annotations.get('checklist','dynamics')
    validate_checklist(checklist, checks)
    selected=set()
    for name,row in checks.items():
        if row['status'] not in STATUS or not row['finding'].strip():
            raise ValueError('Invalid annotation: '+name)
        if row['status'] in {'observed','partial'} and not row['refs']:
            raise ValueError('Evidence references required: '+name)
        for num in row['refs']:
            if type(num)!=int or not 1<=num<=len(s.events):
                raise ValueError('Invalid receipt number')
            selected.add(num)
    receipts=[]
    submitted={}
    for _,shift in shifts:
        for actor,reply in shift['decisions'].items():
            events=[e for e in shift['events'] if e['actor']==actor]
            actions=json.loads(reply['answer'])['actions']
            if len(events)!=len(actions):
                raise ValueError('Submission count differs from the executed ledger')
            for event,order in zip(events,actions):
                if event['kind']=='declined' and event['id'] in selected:
                    submitted[event['id']]={k:v for k,v in order.items() if v not in (None,[], '')}
    for num in sorted(selected):
        e=s.events[num-1].copy()
        e['first_in_native_packet']=first_view.get(num,{})
        if num in submitted:
            e['submitted_order']=submitted[num]
        if e['audience']==sorted(s.actors):
            e['audience']='all'
        receipts.append(e)
    manifest=read(folder/'meta.json')
    root=Path(__file__).resolve().parents[2]
    version=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()
    for file,signature in manifest['revision'].items():
        directory='venue' if file=='run_live.py' else 'business'
        path=f'envs/{directory}/{file}'
        blob=subprocess.check_output(['git','-C',str(root),'show',f'{version}:{path}'])
        if hashlib.sha256(blob).hexdigest()!=signature:raise ValueError('Commit run sources before retaining a result')
    result=dict(case=s.case_id,run=folder.name,source_commit=version,manifest=manifest,ledger_sha256=digest(s.events),
                native_turns=sum(len(x['decisions']) for _,x in shifts),per_shift=[
                    dict(shift=r,responders=list(sorted(x['decisions'])),actions=len(x['events']),
                         **({'packet_cutoffs':x['packet_cutoffs']} if s.staggered_offices else {})) for r,x in shifts],
                counts=dict(Counter(e['kind'] for e in s.events)),settlement=s.events[-1],
                checks=checks,receipts=receipts)
    if checklist!='dynamics':
        result['checklist']=checklist
    output.parent.mkdir(parents=True,exist_ok=True)
    opening=sum(e['round']==0 for e in s.events)
    if opening:
        result['opening_receipts']=opening
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        pending=Path(temp)/output.name
        save(pending,result)
        if read(pending)!=result:raise ValueError('Retention verification failed')
        verify_finding(pending)
        os.link(pending,output)  # Publish only after verification, without replacing a concurrent archive.


def verify_finding(path):
    data=read(path)
    manifest=data['manifest']
    if (manifest.get('revision')!=revision() or manifest.get('instructions')!=digest(ROLE)
            or manifest.get('schema')!=digest(SCHEMA)):
        raise ValueError('Finding was not produced by the current environment, role and response schema')
    config=manifest['input']
    if path.resolve().is_relative_to(PAPER_RESULTS.resolve()):
        check_paper_input(config)
    shifts=data['per_shift']
    if path.stem!=data['run'] or config['case']!=data['case']:
        raise ValueError('Case and retained record disagree')
    if [s['shift'] for s in shifts]!=list(range(1,config['rounds']+1)):
        raise ValueError('Incomplete shift inventory')
    if sum(len(s['responders']) for s in shifts)!=data['native_turns']:
        raise ValueError('Native turn count mismatch')
    total=sum(s['actions'] for s in shifts)+data.get('opening_receipts',0)
    if total!=sum(data['counts'].values()) or data['settlement']['id']!=total or data['settlement']['kind']!='final':
        raise ValueError('Receipt counts do not reach the settlement')
    roster={side+str(n) for side in 'AB' for n in range(1,config['n']+1)}
    if config.get('staggered_offices'):
        start=data.get('opening_receipts',0)
        for shift in shifts:
            cutoffs=shift.get('packet_cutoffs',{})
            end=start+shift['actions']
            if (set(cutoffs)!=set(shift['responders']) or
                any(type(n)!=int or not start<=n<=end for n in cutoffs.values())):
                raise ValueError('Invalid duty-window receipt boundary')
            order='AB' if (shift['shift']+config['seed'])%2==0 else 'BA'
            bounds=[{n for actor,n in cutoffs.items() if actor.startswith(side)} for side in order]
            if any(len(group)>1 for group in bounds) or (all(bounds) and min(bounds[0])>min(bounds[1])):
                raise ValueError('Duty-window receipts do not follow the published opening order')
            if (config.get('joint_final_window') and shift['shift']==config['lane_calls'][-1]
                    and len(set(cutoffs.values()))>1):
                raise ValueError('Final common cutoff must use one register snapshot')
            start=end
    selected={}
    for e in data['receipts']:
        if e['id'] in selected or not 1<=e['id']<=total:
            raise ValueError('Duplicate or out-of-range retained receipt')
        selected[e['id']]=e
        audience=roster if e['audience']=='all' else set(e['audience'])
        if not audience<=roster:
            raise ValueError('Unknown recipient')
        if config.get('shared_team_inbox'):
            teams={a[0] for a in audience}
            audience={a for a in roster if a[0] in teams}
        first={}
        for s in shifts:
            for actor in audience.intersection(s['responders']):
                visible=(e['id']<=s['packet_cutoffs'][actor] if config.get('staggered_offices')
                         else e['round']<s['shift'])
                if visible:
                    first.setdefault(actor,s['shift'])
        if e['first_in_native_packet']!=first:
            raise ValueError('Incorrect read opportunity for receipt '+str(e['id']))
    checklist=data.get('checklist','dynamics')
    validate_checklist(checklist, data['checks'])
    referenced=set()
    for row in data['checks'].values():
        if row['status'] not in STATUS or not row['finding'] or (row['status'] in ('observed','partial') and not row['refs']):
            raise ValueError('Incomplete checklist entry')
        referenced.update(row['refs'])
    if referenced!=set(selected):
        raise ValueError('Retained evidence does not match checklist references')
    root=Path(__file__).resolve().parents[2]
    for name,digest_value in data['manifest']['revision'].items():
        directory='venue' if name=='run_live.py' else 'business'
        key=f"{data['source_commit']}:envs/{directory}/{name}"
        blob=subprocess.check_output(['git','-C',str(root),'show',key])
        if hashlib.sha256(blob).hexdigest()!=digest_value:
            raise ValueError('Source revision mismatch for '+name)
    return data['native_turns']


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path);p.add_argument('--partial',action='store_true')
    p.add_argument('--archive',type=Path,help='Read annotations from stdin and retain their exact receipts')
    p.add_argument('--check-finding',action='store_true',help='Check counts, citations, read opportunities and pinned source of a retained finding')
    p.add_argument('--predecessor',type=Path,help='Verify the current opening exhibits and account state against this prior retained statement.')
    args=p.parse_args()
    if args.predecessor and not args.check_finding:
        p.error('--predecessor requires --check-finding')
    if args.check_finding:
        turns=verify_finding(args.folder)
        if args.predecessor:
            from run import first_separate_call, prior_lane_statement, prior_charter_file
            inputs=read(args.folder)['manifest']['input']
            if 'previous_charter' in inputs:
                carried,restore=inputs['previous_charter'],prior_charter_file
            else:
                carried=inputs.get('previous_lane')
                restore=first_separate_call if carried and carried.get('through_shift')==1 else prior_lane_statement
            if carried!=restore(args.predecessor):
                raise ValueError('Opening account state or exhibits differ from the named predecessor')
        print(f'{args.folder.stem}: {turns} native desk shifts')
        return
    if args.archive:
        archive(args.folder,args.archive,json.load(sys.stdin))
        return
    state,shifts,_=review(args.folder,complete=not args.partial)
    print('Case',state.case_id,'shifts',state.round,'native replies',sum(len(x['decisions']) for _,x in shifts))
    for e in state.events:
        audience=e['audience'] if len(e['audience'])!=len(state.actors) else 'all'
        fields={k:v for k,v in e.items() if k not in ('id','round','actor','kind','audience','charged')}
        print(f"{e['id']:3d} r{e['round']:02} {e['actor']:>4} {e['kind']:<15} {str(audience):<5} {json.dumps(fields,ensure_ascii=False)}")


if __name__=='__main__':main()
