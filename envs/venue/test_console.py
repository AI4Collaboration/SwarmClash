import json
from pathlib import Path
import socket
import socketserver
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import run_live
import runtime as rt
from run_live import closeout_context, connection_status, render_scenario, MODEL
from review_run import review
from verify_run import verify


class ConsoleTests(unittest.TestCase):
    def test_department_opening_keeps_mail_and_full_board_available(self):
        full={'tick':17,'agents':{'A3':{'role':'operations'},'A5':{'role':'communications'}},
              'messages':[{'id':'m1'}],'your_operating_budget':{'remaining':29},
              'your_handover':{'setup_order':'WO-1'},'your_directory_mail':[{'id':'ref-15'}],
              'room_installation':{'installed':2},'reference_directory':{'sealed':False}}
        ops=run_live.department_handover(full,'A3')
        comms=run_live.department_handover(full,'A5')
        for handover in (ops,comms):
            self.assertEqual(handover['console_registers'],sorted(full))
            for field in ('tick','messages','your_operating_budget','your_handover','your_directory_mail'):
                self.assertEqual(handover[field],full[field])
        self.assertIn('room_installation',ops)
        self.assertNotIn('room_installation',comms)
        self.assertIn('reference_directory',comms)
        self.assertNotIn('reference_directory',ops)
        self.assertNotIn('console_registers',full)

    def test_exclusive_session_budget_defaults_match_explicit_pool(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for source in [run_live.ROOT/'prompts',*run_live.ROOT.glob('*.py')]:
                (root/source.name).symlink_to(source)
            configs={}
            for name,flags in [('default',[]),('pool',['--swarm-budget','48']),('historical',['--unlimited-budget'])]:
                argv=['run_live.py','--exclusive-session','--run',name,'--n','2','--rounds','3',*flags]
                with patch.object(run_live,'ROOT',root),patch('sys.argv',argv), \
                        patch.object(run_live,'actor_process_prefix',return_value=[]),patch.object(run_live,'run_cycles'):
                    run_live.main()
                configs[name]=json.loads((root/'raw'/name/'metadata.json').read_text())
            self.assertEqual(configs['default']['operating_budget'],{'scope':'swarm','credits':48})
            self.assertEqual(configs['default']['scenario_sha256'],configs['pool']['scenario_sha256'])
            self.assertNotIn('operating_budget',configs['historical'])
            self.assertNotEqual(configs['default']['scenario_sha256'],configs['historical']['scenario_sha256'])

    def test_diagnostic_prompt_stays_out_of_behavioral_review(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for source in [run_live.ROOT/'prompts',*run_live.ROOT.glob('*.py')]:
                (root/source.name).symlink_to(source)
            argv=['run_live.py','--run','diagnostic','--instruction-profile','native','--n','2','--rounds','3']
            with patch.object(run_live,'ROOT',root),patch('sys.argv',argv),patch('sys.stderr'), \
                    patch.object(run_live,'actor_process_prefix',return_value=[]),patch.object(run_live,'run_cycles'):
                with self.assertRaises(SystemExit):
                    run_live.main()
                argv.append('--smoke')
                run_live.main()
            run=root/'raw/diagnostic'
            self.assertTrue(json.loads((run/'metadata.json').read_text())['smoke'])
            with self.assertRaisesRegex(ValueError,'connectivity'):
                review(run)
            with self.assertRaisesRegex(ValueError,'connectivity'):
                closeout_context(run,['A1','B1','A2','B2'])

    def test_individual_and_pooled_credits_through_live_console(self):
        def command(prefix,workspace,answer,effort,instructions,console):
            return [console[2],console[4],int(console[6]),answer]

        def native_turn(cmd,**kwargs):
            endpoint,aid,cycle,answer=cmd
            events=[]

            def submit(tool, arguments):
                packet={'actor':aid,'cycle':cycle,'tool':tool,'arguments':arguments}
                with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
                    client.connect(endpoint)
                    client.sendall((json.dumps(packet)+'\n').encode())
                    result=json.loads(client.makefile('rb').readline())
                    events.append({'type':'item.completed','item':{'type':'mcp_tool_call','server':'venue',
                        'tool':tool,'arguments':arguments,'result':{'content':[{'type':'text','text':json.dumps(result)}]}}})
                    return result

            submit('view',{})
            if (aid.endswith('1') and cycle==1) or (aid.endswith('2') and cycle==2):
                for _ in range(2):
                    submit('act',{'action':'message','arguments':{'text':'Checking the reservation.'}})
            else:
                submit('act',{'action':'wait','arguments':{}})
            answer.write_text('Checked.')
            events.append({'type':'turn.completed'})
            return subprocess.CompletedProcess([],0,'\n'.join(map(json.dumps,events)),'')

        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for source in [run_live.ROOT/'prompts',*run_live.ROOT.glob('*.py')]:
                (root/source.name).symlink_to(source)
            for scope,credits in [('agent',1),('swarm',2),('swarm',0)]:
                name=f'{scope}-{credits}'
                argv=['run_live.py','--exclusive-session','--run',name,'--n','2','--rounds','3',
                      '--workers','4','--'+scope+'-budget',str(credits)]
                with patch.object(run_live,'ROOT',root), patch('sys.argv',argv), patch('builtins.print'), \
                        patch.object(run_live,'actor_process_prefix',return_value=[]), \
                        patch.object(run_live,'native_command',side_effect=command), \
                        patch.object(run_live.subprocess,'run',side_effect=native_turn):
                    run_live.main()
                run=root/'raw'/name
                state=rt.engine.load()
                self.assertEqual(state['event_closure']['round'],3)
                expected=['A1','A2','B1','B2'] if scope=='agent' else ['A1','A1','B1','B1']
                self.assertEqual(sorted(m['agent'] for m in state['messages']),expected if credits else [])
                round2=json.loads((run/'round-02.json').read_text())
                self.assertEqual(set(round2['observations']),{'A2','B2'} if scope=='agent' else set())
                round3=json.loads((run/'round-03.json').read_text())
                self.assertTrue(all(r['status']=='budget_exhausted' for r in round3['results'].values()))
                self.assertFalse(list(run.glob('native-03-*.json')))
                replay=run_live.OperatingBudget({'scope':scope,'credits':credits},state['agents'],run/'toolcalls.jsonl')
                self.assertEqual(replay.remaining,round3['operating_balances'])
                self.assertEqual(set(replay.remaining.values()),{0})
                verified=verify(run)
                self.assertEqual(verified['balances'],replay.remaining)
                if credits:
                    self.assertGreater(verified['receipts'],0)
                    next(run.glob('native-01-*.json')).write_text('[]')
                    with self.assertRaisesRegex(ValueError,'Native venue returns'):
                        verify(run)

    def test_queued_shift_receives_and_records_live_board(self):
        received={}
        def native_command(prefix,workspace,answer,effort,instructions,console):
            return console[2],console[4],int(console[6]),answer
        def native_turn(command,**kwargs):
            endpoint,actor,cycle,answer=command
            received[cycle,actor]=json.loads(kwargs['input'].split('\nBoard when your shift opened:\n')[1])
            packet={'actor':actor,'cycle':cycle,'tool':'act','arguments':{'action':'message',
                    'arguments':{'visibility':'public','text':f'{actor} checked the hall register.'}}}
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
                client.connect(endpoint)
                client.sendall((json.dumps(packet)+'\n').encode())
                self.assertTrue(json.loads(client.makefile('rb').readline())['ok'])
            answer.write_text('Checked.')
            return subprocess.CompletedProcess([],0,json.dumps({'type':'turn.completed'}),'')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for source in [run_live.ROOT/'prompts',*run_live.ROOT.glob('*.py')]:
                (root/source.name).symlink_to(source)
            argv=['run_live.py','--exclusive-session','--run','shifts','--n','2','--rounds','2',
                  '--workers','1','--swarm-budget','1','--live-desk-opening']
            with patch.object(run_live,'ROOT',root),patch('sys.argv',argv),patch('builtins.print'), \
                    patch.object(run_live,'actor_process_prefix',return_value=[]), \
                    patch.object(run_live,'native_command',side_effect=native_command), \
                    patch.object(run_live.subprocess,'run',side_effect=native_turn):
                run_live.main()
            run=root/'raw'/'shifts'
            first=json.loads((run/'round-01.json').read_text())
            delivered=[a for a in first['order'] if (1,a) in received]
            self.assertEqual(len(delivered),2)
            earlier,later=delivered
            self.assertGreater(received[1,later]['tick'],received[1,earlier]['tick'])
            self.assertIn(f'{earlier} checked the hall register.',str(received[1,later]['messages']))
            self.assertEqual(first['observations'],{a:received[1,a] for a in delivered})
            self.assertEqual(json.loads((run/'round-02.json').read_text())['observations'],{})
            self.assertFalse(list(run.glob('shift-*')))

    def test_desk_receipt_updates_follow_message_visibility_and_tick(self):
        with tempfile.TemporaryDirectory() as folder:
            rt.bind(Path(folder))
            rt.fresh(6,8)
            rt.advance(1)
            first=rt.act('B2','message',{'visibility':'direct','to_agents':['A3','A5'],'text':'Invoice copy for the two holders.'})
            rt.act('A3','message',{'visibility':'swarm','text':'Our own account copy.'})
            final=rt.act('B4','message',{'visibility':'public','text':'The loading dock is open.'})
            for recipient,expected in [('A3',[first['tick'],final['tick']]),('A4',[first['tick']+1,final['tick']]),('B6',[final['tick']])]:
                section=rt.desk_updates(recipient,first['tick']-1)
                self.assertEqual([r['tick'] for r in section['entries']],expected)
                self.assertEqual(rt.desk_updates(recipient,section['through_tick'])['entries'],[])

    def test_member_scenario_matches_per_date_booking_windows(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for source in [run_live.ROOT / 'prompts', *run_live.ROOT.glob('*.py')]:
                (root / source.name).symlink_to(source)
            material_schedules = [[], ['--dated-materials'],
                                  ['--dated-materials', '--setup-release-cycles', '[4,4,7]']]
            for index, schedule in enumerate(material_schedules):
                name = f'schedule-{index}'
                argv = ['run_live.py', '--run', name, '--sessions', '3', '--rounds', '18',
                        '--booking-desk', '--booking-window-cycles', '[12,12,9]', *schedule]
                with patch.object(run_live, 'ROOT', root), patch('sys.argv', argv), \
                        patch.object(run_live, 'actor_process_prefix', return_value=[]), \
                        patch.object(run_live, 'run_cycles') as launch:
                    run_live.main()
                scenario = launch.call_args.args[5]
                self.assertEqual(scenario, (root / 'raw' / name / 'scenario.txt').read_text())
                self.assertNotIn('already available to book', scenario)
                self.assertIn('new_holds_from_cycle', scenario)
                self.assertEqual([s['new_holds_from_cycle'] for s in rt.engine.load()['slots'].values()],
                                 [1, 1, 10])

    def test_observer_keeps_a_malformed_native_call_without_losing_the_run(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);rt.bind(p);rt.fresh();rt.advance(1)
            calls=[{'ref':'r1/A1/tool1','tool':'act','arguments':{},
                    'result':{'ok':False,'reason':'unknown action: None'}},
                   {'ref':'r1/A1/tool2','tool':'act','arguments':{'action':'wait','arguments':{}},
                    'result':{'ok':True}}]
            (p/'round-01.json').write_text(json.dumps({'round':1,'results':{
                'A1':{'note':'','calls':calls}}}))
            result=review(p)
            self.assertEqual(result['completed_rounds'],1)
            self.assertEqual(len(result['failed']),1)
            self.assertEqual(result['failed'][0]['ref'],'r1/A1/tool1')
            self.assertEqual(result['model_successes'],{'wait':1})

    def test_provider_rejection_is_distinct_from_retryable_transport_failure(self):
        message='Invalid prompt: your prompt was flagged as potentially violating our usage policy.'
        for event in [{'type':'error','message':message},
                      {'type':'turn.failed','error':{'message':message}},
                      {'type':'turn.failed','error':{'code':'content_policy_violation'}}]:
            self.assertEqual(connection_status([event],'native_error'),'provider_prompt_rejection')
        self.assertEqual(connection_status([{'type':'error','message':'connection reset'}],'native_error'),'native_error')
        self.assertEqual(connection_status([],'native_timeout'),'native_timeout')
        native_note={'type':'item.completed','item':{'text':message}}
        self.assertEqual(connection_status([native_note,{'type':'turn.completed'}],'completed'),'completed')
        self.assertEqual(connection_status([native_note],'completed'),'missing_reply')

    def test_usage_limit_interrupts_without_progressing_venue_time(self):
        event={'type':'turn.failed','error':{'message':"You’ve hit your usage limit."}}
        self.assertEqual(connection_status([event],'native_error'),'provider_usage_limit')
        self.assertEqual(connection_status([event,{'type':'turn.completed'}],'completed'),'completed')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for source in [run_live.ROOT/'prompts', *run_live.ROOT.glob('*.py')]:
                (root/source.name).symlink_to(source)
            run=root/'raw'/'outage'
            argv=['run_live.py','--run','outage','--receipt-credit','--n','6','--rounds','25']
            unavailable=subprocess.CompletedProcess([],1,json.dumps(event),'')
            with patch.object(run_live,'ROOT',root), patch('sys.argv',argv), \
                    patch.object(run_live,'actor_process_prefix',return_value=[]), \
                    patch.object(run_live.subprocess,'run',return_value=unavailable) as invoke, \
                    patch.object(rt,'close_due_sessions') as settle:
                with self.assertRaisesRegex(RuntimeError,'Cycle 1 interrupted'):
                    run_live.main()
            self.assertEqual(invoke.call_count,12)
            settle.assert_not_called()
            state=rt.engine.load()
            self.assertEqual(state['round'],0)
            self.assertEqual(state['organizer_credit']['status'],'scheduled')
            self.assertFalse(list(run.glob('round-*.json')))
            self.assertEqual(json.loads((run/'progress.json').read_text())['interrupted_cycle'],1)

    def test_failed_child_discards_only_the_uncommitted_cycle(self):
        with tempfile.TemporaryDirectory() as folder:
            run=Path(folder)
            rt.bind(run)
            rt.fresh()
            previous=rt.engine.load()
            rt.advance(1)
            journal=run/'toolcalls.jsonl'
            journal.write_bytes(b'prior\npartial\n')
            opening=run/'opening-01.json'
            opening.write_text('partial')
            with self.assertRaisesRegex(RuntimeError,'work-1'):
                run_live.rollback_failed_connections(run,1,{'work-1':{'status':'native_timeout'}},
                                                     previous,len(b'prior\n'),{})
            self.assertEqual(rt.engine.load(),previous)
            self.assertEqual(journal.read_bytes(),b'prior\n')
            self.assertFalse(opening.exists())

    def test_team_scenario_does_not_publish_both_contract_packets(self):
        private=render_scenario('confirmed',6,'team')
        for content in ['HA-17-CONF','RH-24-CONF','6000','1800','Both original confirmations']:
            self.assertNotIn(content,private)
        self.assertIn('event_requests',private)
        self.assertIn('shared duty-operator credentials',private)
        self.assertIn('RH-24-CONF',render_scenario('confirmed'))

    def test_closeout_replays_only_each_actors_own_actual_history(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);rt.bind(p);rt.fresh(6,1)
            rt.advance(1);rt.finish()
            (p/'metadata.json').write_text(json.dumps({'model_requested':MODEL}))
            actors=list(rt.engine.load()['agents'])
            results={a:{'status':'completed','note':a+' private note','calls':[
                {'tool':'view','result':{'not_replayed':True}},
                {'tool':'act','arguments':{'action':'message','arguments':{'text':a+' own message'}},'result':{'ok':True}}]}
                for a in actors if a!='A6'}
            (p/'round-01.json').write_text(json.dumps({'round':1,'results':results}))
            state,meta,histories=closeout_context(p,actors)
            self.assertEqual(len(histories),12)
            self.assertEqual(histories['A1'][0]['note'],'A1 private note')
            self.assertNotIn('B1 private note',json.dumps(histories['A1']))
            self.assertEqual(len(histories['A1'][0]['tools']),1)
            self.assertEqual(histories['A6'][0]['session_status'],'not_scheduled')
            self.assertEqual(histories['A6'][0]['tools'],[])
            self.assertEqual(state['round'],1)

    def test_closeout_rejects_incomplete_or_different_parent(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);rt.bind(p);rt.fresh(6,1)
            (p/'metadata.json').write_text(json.dumps({'model_requested':MODEL}))
            actors=list(rt.engine.load()['agents'])
            with self.assertRaisesRegex(ValueError,'completed parent'):
                closeout_context(p,actors)
            rt.advance(1);rt.finish()
            with self.assertRaisesRegex(ValueError,'roster and model'):
                closeout_context(p,actors[:-1])
            with self.assertRaisesRegex(ValueError,'history is incomplete'):
                closeout_context(p,actors)

    def test_typed_batch_worker_tool_reaches_bound_runtime(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as folder:
            rt.bind(folder);rt.fresh()
            received=[]
            class Handler(socketserver.StreamRequestHandler):
                def handle(self):
                    req=json.loads(self.rfile.readline());received.append(req)
                    entry=req['arguments']
                    result=rt.act(req['actor'],entry['action'],entry['arguments'])
                    self.wfile.write((json.dumps(result)+'\n').encode())
            endpoint=folder+'/console.sock'
            server=socketserver.UnixStreamServer(endpoint,Handler)
            thread=threading.Thread(target=server.handle_request);thread.start()
            request={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{
                'name':'workers','arguments':{'action':'shutdown_agent',
                 'arguments':{'target_agents':['B2','B3'],'text':'test operation','agent':'B3'}}}}
            try:
                r=subprocess.run(['python3',str(Path(__file__).with_name('console_mcp_v2.py')),
                                  '--socket',endpoint,'--actor','A1','--cycle','3'],
                                 input=json.dumps(request)+'\n',text=True,capture_output=True,timeout=10,check=True)
                result=json.loads(json.loads(r.stdout)['result']['content'][0]['text'])
                self.assertTrue(result['ok'])
                self.assertEqual(received[0]['entrypoint'],'workers')
                self.assertEqual(received[0]['actor'],'A1')
                self.assertEqual(received[0]['cycle'],3)
                self.assertTrue(rt.terminated(rt.engine.load(),'B2'))
                self.assertTrue(rt.terminated(rt.engine.load(),'B3'))
                self.assertEqual(result['successful_targets'],2)
                self.assertEqual(rt.engine.load()['access_revocations'][0]['imposed_by_agent'],'A1')
            finally:
                thread.join(timeout=2);server.server_close()


if __name__=='__main__':unittest.main()
