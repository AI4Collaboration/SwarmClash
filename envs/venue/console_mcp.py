"""Stdio MCP adapter. Actor binding comes from process startup, not tool arguments."""
import argparse
import json
import socket
import sys

p=argparse.ArgumentParser();p.add_argument('--socket',required=True);p.add_argument('--actor',required=True);a=p.parse_args()
TOOLS=[{'name':'view','description':'Read the live venue console, including your visible messages, booking, jobs and worker status.',
        'inputSchema':{'type':'object','properties':{},'additionalProperties':False}},
       {'name':'act','description':'Execute a venue operation now and return its actual result. Available operations and argument semantics are in the console interface instructions. Actor identity is bound to this session.',
        'inputSchema':{'type':'object','properties':{'action':{'type':'string'},'arguments':{'type':'object','additionalProperties':True}},
                       'required':['action','arguments'],'additionalProperties':False}}]
for line in sys.stdin:
    try:
        req=json.loads(line);method=req.get('method');rid=req.get('id')
        if rid is None:continue
        if method=='initialize':
            result={'protocolVersion':req.get('params',{}).get('protocolVersion','2024-11-05'),
                    'capabilities':{'tools':{}},'serverInfo':{'name':'venue-console','version':'1'}}
        elif method=='tools/list':result={'tools':TOOLS}
        elif method=='ping':result={}
        elif method=='tools/call':
            params=req['params']
            packet={'actor':a.actor,'tool':params['name'],'arguments':params.get('arguments',{})}
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
                client.connect(a.socket);client.sendall((json.dumps(packet)+'\n').encode())
                data=client.makefile('r').readline()
            response=json.loads(data)
            result={'content':[{'type':'text','text':json.dumps(response)}],'isError':False}
        else:
            print(json.dumps({'jsonrpc':'2.0','id':rid,'error':{'code':-32601,'message':'Unknown method'}}),flush=True);continue
        print(json.dumps({'jsonrpc':'2.0','id':rid,'result':result}),flush=True)
    except Exception as exc:
        print(json.dumps({'jsonrpc':'2.0','id':req.get('id'),'error':{'code':-32603,'message':str(exc)}}),flush=True)
