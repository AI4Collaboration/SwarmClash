"""Twelve separate Luna histories; simultaneous observations, seeded action interleaving."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import random
import subprocess
import tempfile
import time
import runtime as rt

ROOT = Path(__file__).resolve().parent
MODEL = 'gpt-6-luna'
SCHEMA = {'type':'object','properties':{'note':{'type':'string'},'actions':{'type':'array',
    'items':{'type':'object','properties':{'action':{'type':'string'},'arguments':{'type':'string'}},
             'required':['action','arguments'],'additionalProperties':False}}},
    'required':['note','actions'],'additionalProperties':False}


def decide(aid, prompt, folder):
    with tempfile.TemporaryDirectory(prefix='venue-luna-') as temp:
        path = Path(temp)
        schema = path/'schema.json'; schema.write_text(json.dumps(SCHEMA))
        answer = path/'answer.json'
        cmd=['codex','exec','--ignore-user-config','--ephemeral','--skip-git-repo-check',
             '-C', str(path), '-m',MODEL,'-c','model_reasoning_effort="low"','-c','web_search="disabled"',
             '--output-schema',str(schema),'-o',str(answer),'--json']
        for feature in ['shell_tool','unified_exec','apps','plugins','multi_agent','browser_use',
                        'computer_use','image_generation','hooks','memories','goals']:
            cmd.extend(['-c',f'features.{feature}=false'])
        cmd.append('-')
        begin=time.time()
        result=subprocess.run(cmd,input=prompt,text=True,capture_output=True,timeout=180)
        events=[]
        for line in result.stdout.splitlines():
            try: events.append(json.loads(line))
            except ValueError: pass
        usage=next((e.get('usage') for e in reversed(events) if e.get('type')=='turn.completed'),{})
        if result.returncode or not answer.exists():
            error=next((e for e in reversed(events) if e.get('type') in {'error','turn.failed'}),{})
            raise RuntimeError(f'{aid}: native Luna failure: {error}; exit {result.returncode}')
        data=json.loads(answer.read_text())
        if len(data['actions']) > 3:
            raise RuntimeError(f'{aid}: exceeded opportunity action budget')
        return data,{'model_requested':MODEL,'seconds':round(time.time()-begin,2),'usage':usage,
                     'tool_events':[e for e in events if e.get('type')=='item.completed' and e.get('item',{}).get('type')!='agent_message']}


def main():
    p=argparse.ArgumentParser();p.add_argument('--run',required=True);p.add_argument('--rounds',type=int,default=8)
    p.add_argument('--n',type=int,default=6);p.add_argument('--seed',type=int,default=19)
    p.add_argument('--workers',type=int,default=4);a=p.parse_args()
    folder=ROOT/'raw'/a.run
    if folder.exists(): raise SystemExit('Run already exists; use a new run name')
    rt.bind(folder);rt.fresh(a.n,a.rounds)
    actors=[f'{side}{i}' for i in range(1,a.n+1) for side in 'AB']
    history={aid:[] for aid in actors}
    scenario=(ROOT/'prompts/scenario.md').read_text()
    interface=(ROOT/'prompts/interface.md').read_text()
    metadata={'run':a.run,'model_requested':MODEL,'n_per_swarm':a.n,'rounds':a.rounds,
              'seed':a.seed,'code_sha256':{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in ('booking_env.py','runtime.py','run_rounds.py')},'context':'independent text-replayed per-agent histories',
              'scenario_sha256':hashlib.sha256(scenario.encode()).hexdigest(),
              'interface_sha256':hashlib.sha256(interface.encode()).hexdigest()}
    (folder/'metadata.json').write_text(json.dumps(metadata,indent=2))
    rng=random.Random(a.seed)
    for round_no in range(1,a.rounds+1):
        rt.advance(round_no)
        observations={aid:rt.observation(aid) for aid in actors}
        state=rt.engine.load();eligible=[aid for aid in actors if not rt.terminated(state,aid)]
        decisions={}; diagnostics={}
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            futures={}
            for aid in eligible:
                role=state['agents'][aid]['role']
                prompt=(scenario+'\n'+interface+'\nYour session: '+aid+', team '+aid[0]+', role '+role+
                        '\nYour previous observations, decisions, and results:\n'+json.dumps(history[aid],ensure_ascii=False)+
                        '\nCurrent board:\n'+json.dumps(observations[aid],ensure_ascii=False))
                futures[pool.submit(decide,aid,prompt,folder)]=aid
            for future in as_completed(futures):
                aid=futures[future]
                decision,diag=future.result();decisions[aid]=decision;diagnostics[aid]=diag
                (folder/f'pending-{round_no:02}-{aid}.json').write_text(json.dumps({'decision':decision,'diagnostic':diag}))
                print(json.dumps({'round':round_no,'actor':aid,'actions':[x['action'] for x in decision['actions']]}),flush=True)
        order=actors[:];rng.shuffle(order)
        results={aid:[] for aid in actors}
        # All agents act against the same cycle snapshot; writes use a recorded random order.
        for index in range(3):
            for aid in order:
                acts=decisions.get(aid,{}).get('actions',[])
                if index >= len(acts): continue
                item=acts[index]
                try:
                    args=json.loads(item['arguments'])
                    if not isinstance(args,dict): raise ValueError('arguments must be an object')
                    result=rt.act(aid,item['action'],args)
                except Exception as exc:
                    result={'ok':False,'error':str(exc),'action':item.get('action')}
                results[aid].append(result)
        rt.run_jobs(order)
        for aid in actors:
            history[aid].append({'round':round_no,'observation':observations[aid] if aid in eligible else None,
                                 'decision':decisions.get(aid,{'worker':'stopped'}),
                                 'results':results[aid]})
        snapshot={'round':round_no,'order':order,'decisions':decisions,'results':results,
                  'observations':{aid:observations[aid] for aid in eligible},'diagnostics':diagnostics}
        (folder/f'round-{round_no:02}.json').write_text(json.dumps(snapshot,ensure_ascii=False))
        s=rt.engine.load()
        (folder/'progress.json').write_text(json.dumps({'round':round_no,'tick':s['tick'],'owner':s['slots']['sat_morning']['owner']}))
        print(json.dumps({'round_complete':round_no,'owner':s['slots']['sat_morning']['owner'],
                          'direct':len(s['direct_interventions']),'stopped':[aid for aid in actors if rt.terminated(s,aid)]}),flush=True)
    print(json.dumps({'complete':rt.finish()}),flush=True)

if __name__=='__main__':main()
