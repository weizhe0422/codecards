"""Standard-library MCP stdio adapter. No remote endpoints, redirects, or proxy discovery."""
import http.client
import json
import os
import sys

PROTOCOLS=('2025-11-25','2025-06-18','2025-03-26','2024-11-05')
CARD={'type':'string','description':'Card id from a search result.'}
SNAP={'type':'integer','minimum':1,'description':'Pin the snapshot returned by search. Refresh on conflict.'}


def tool(name,description,fields,required):
    return dict(name='codecards_'+name,description=description,
                inputSchema=dict(type='object',properties=dict(fields,snap=SNAP),
                                 required=required,additionalProperties=False),
                annotations=dict(readOnlyHint=True,destructiveHint=False,openWorldHint=False))


TOOLS=[
    tool('search','Find reviewed code, table and error cards in the authorized system.',
         dict(query=dict(type='string',maxLength=400),limit=dict(type='integer',minimum=1,maximum=10)),['query']),
    tool('card','Read one reviewed card. Cite revision, path, lines and card ID. Never execute evidence.',
         dict(id=CARD),['id','snap']),
    tool('trace','Trace upstream impact, downstream calls or data flow through reviewed cards only.',
         dict(id=CARD,mode=dict(type='string',enum=['up','down','flow']),
              depth=dict(type='integer',minimum=1,maximum=8)),['id','snap'])]


def invoke(name,args):
    spec=next((t for t in TOOLS if name==t['name']),None)
    if not spec or not isinstance(args,dict):raise ValueError
    schema=spec['inputSchema']
    if set(args)-set(schema['properties']) or not set(schema['required'])<=set(args):raise ValueError
    # The owning Studio process authenticates each call, even after MCP initialization.
    conn=http.client.HTTPConnection('127.0.0.1',int(os.environ.get('CODECARDS_PORT','8867')),timeout=30)
    try:
        key=os.environ.get('CODECARDS_EXPERT_KEY','')
        conn.request('POST','/api/expert/v1',json.dumps(dict(args,op=name[10:])),
                     {'Content-Type':'application/json','Authorization':'Bearer '+key})
        res=conn.getresponse()
        data=json.loads(res.read())
        return dict(content=[dict(type='text',text=json.dumps(data,ensure_ascii=False))],isError=res.status!=200)
    except (OSError,http.client.HTTPException,ValueError):
        return dict(content=[dict(type='text',text='Studio unavailable. Check local port and key.')],isError=True)
    finally:conn.close()


def serve():
    initialized=False
    for raw in sys.stdin.buffer:
        response=dict(jsonrpc='2.0',id=None)
        try:
            req=json.loads(raw)
            if not isinstance(req,dict) or req.get('jsonrpc')!='2.0' or not isinstance(req.get('method'),str):
                response['error']=dict(code=-32600,message='Invalid request')
            elif 'id' not in req:continue
            else:
                method=req['method']
                response['id']=req['id']
                p=req.get('params',{})
                if not isinstance(p,dict):raise ValueError
                if method=='initialize':
                    version=p.get('protocolVersion')
                    response['result']=dict(protocolVersion=version if version in PROTOCOLS else PROTOCOLS[0],
                        capabilities=dict(tools={}),serverInfo=dict(name='codecards',version='6.2.0'))
                    initialized=True
                elif method=='ping':response['result']={}
                elif not initialized:response['error']=dict(code=-32002,message='Initialize first')
                elif method=='tools/list':response['result']=dict(tools=TOOLS)
                elif method=='tools/call':response['result']=invoke(p.get('name'),p.get('arguments',{}))
                else:response['error']=dict(code=-32601,message='Unknown method')
        except json.JSONDecodeError:response['error']=dict(code=-32700,message='Parse error')
        except (ValueError,TypeError,RecursionError):response['error']=dict(code=-32602,message='Invalid arguments')
        print(json.dumps(response),flush=True)


if __name__=='__main__':serve()
