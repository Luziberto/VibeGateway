"""Opt-in local integration test. Sends two short real prompts, then archives the test thread."""
import json, os, re, selectors, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
from contextlib import closing
import client_live as live

def archive_origin(home,tid):
    with closing(sqlite3.connect((home/'state_5.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        row=db.execute("select archived,first_user_message from threads where id=?",(tid,)).fetchone()
        if not row or row[0]:return
        assert row[1].startswith("Responda somente VG-")
    env=dict(os.environ,CODEX_HOME=str(home))
    for key in ("CODEX_THREAD_ID","CODEX_CLI_PATH","OPENAI_API_KEY","CODEX_ACCESS_TOKEN","CODEX_API_KEY","VIBEGATEWAY_LIBRARY"):
        env.pop(key,None)
    with subprocess.Popen([live.cli,"app-server","--listen","stdio://"],env=env,cwd="/",stdin=-1,stdout=-1,stderr=-3,text=True) as child:
        try:
            for i,method,params in [(1,"initialize",dict(clientInfo=dict(name="vibegateway",version="0.25.0"))),
                                    (None,"initialized",{}),(2,"thread/archive",dict(threadId=tid))]:
                msg=dict(method=method,params=params)
                if i:msg["id"]=i
                print(json.dumps(msg),file=child.stdin,flush=True)
                if i:
                    for line in child.stdout:
                        result=json.loads(line)
                        if result.get("id")==i:
                            assert "error" not in result,result.get("error")
                            break
        finally:
            child.stdin.close()

def audit(home,tid):
    context=None
    with closing(sqlite3.connect((home/'state_5.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        row=db.execute("select rollout_path,archived from threads where id=?",(tid,)).fetchone()
        if not row:
            return
        path=Path(row[0])
        print('archived',row[1],flush=True)
        if path.exists():
            for line in path.open():
                event=json.loads(line)
                p=event.get('payload',{})
                if event['type']=='turn_context':
                    context=(p.get('model'),p.get('effort'))
                    print('turn context',*context,flush=True)
                if p.get('type')=='thread_settings_applied':
                    r=p['thread_settings']
                    print('thread settings',r.get('model'),r.get('reasoning_effort'),r.get('service_tier'),flush=True)
    with closing(sqlite3.connect((home/'logs_2.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        rows=db.execute("select feedback_log_body from logs where target='feedback_tags' and thread_id=? order by id",(tid,))
        feedback=sorted({pair for (body,) in rows for pair in re.findall(r'"(model|service_tier|reasoning_effort)":"([^"]*)"',body)})
        print('Codex feedback',feedback,flush=True)
        return context,feedback

def run(tmp,a,b):
    live.a,live.b=a,b
    folder,env,_,accounts=live.setup(tmp)
    assert accounts[0]['quotaId']!=accounts[1]['quotaId']
    for key in ('CODEX_THREAD_ID','VIBEGATEWAY_EDITOR','VIBEGATEWAY_SERVER_PID'):
        env.pop(key,None)
    homes={k:h for k,_,h in live.runpy.run_path(str(live.src/'library.py'))['sources']() if k in (a,b)}
    env['CODEX_HOME']=str(homes[a])
    prefs=[dict(model='gpt-6.2-sol',effort='medium',speed='priority'),dict(model='gpt-6-luna',effort='low',speed='standard')]
    for key,values in zip((a,b),prefs):
        data=json.dumps(dict(id=key,values=values))
        r=subprocess.check_output(['/usr/bin/python3','-I','-B',str(live.src/'library.py'),'model-preferences'],input=data.encode(),env=env)
        assert json.loads(r)['values']==values
    code='\n'.join((live.src/(n+'.py')).read_text() for n in ('library','failover','desktop'))
    proc=subprocess.Popen(['/usr/bin/python3','-I','-B','-c',code,'desktop',live.cli,'app-server','--listen','stdio://'],env=env,cwd=tmp,stdin=-1,stdout=-1,stderr=-3,bufsize=0)
    poll=selectors.DefaultSelector()
    poll.register(proc.stdout,selectors.EVENT_READ)
    def receive(deadline):
        if not poll.select(max(0,deadline-time.monotonic())):raise TimeoutError()
        raw=proc.stdout.readline()
        if not raw:raise RuntimeError('bridge closed')
        m=json.loads(raw)
        if 'method' in m and 'id' in m:raise RuntimeError(m['method'])
        return m
    def call(i,method,**params):
        m=dict(method=method,params=params)
        if i:m['id']=i
        proc.stdin.write((json.dumps(m)+'\n').encode())
        if not i:return
        deadline=time.monotonic()+65
        while True:
            m=receive(deadline)
            if m.get('id')==i:
                if 'error' in m:raise RuntimeError(method+' '+m['error']['message'][:160])
                return m['result']
    tid=None
    try:
        call(1,'initialize',clientInfo=dict(name='vibegateway',version='0.25.0'),capabilities=dict(experimentalApi=True))
        call(None,'initialized')
        base='gpt-6.3-astra'
        thread=call(2,'thread/start',cwd=str(tmp),sandbox='read-only',approvalPolicy='never',model=base,ephemeral=False)['thread']
        tid=thread['id']
        marker='VG-'+os.urandom(4).hex()
        print('test',tid,flush=True)
        for j,key in enumerate((a,b)):
            if j:
                (folder/'failover.json').write_text(json.dumps({'*':[b,a]}))
            text=('Responda somente '+marker if not j else 'Repita somente o código da resposta anterior.')+' Não use ferramentas.'
            tier='priority' if j else 'default'
            result=call(3+j,'turn/start',threadId=tid,model=base,effort='high',serviceTierForTurn=tier,
                collaborationMode=dict(mode='default',settings=dict(model=base,reasoning_effort='high',developer_instructions=None)),
                input=[dict(type='text',text=text,text_elements=[])])
            deadline=time.monotonic()+100
            answer=''
            while True:
                m=receive(deadline)
                p=m.get('params',{})
                if p.get('threadId')!=tid:continue
                if m.get('method')=='item/completed' and p['item']['type']=='agentMessage':answer=p['item']['text'].strip()
                if m.get('method')=='turn/completed':
                    assert p['turn']['id']==result['turn']['id'] and p['turn']['status']=='completed',p['turn']['status']
                    break
            time.sleep(2)
            route=max(json.loads((folder/'routes.json').read_text())['projects'].values(),key=lambda r:r['at'])
            print('turn',j+1,'same marker',answer==marker,'profile match',route['profile']==key,'gateway',route['model'],route['effort'],route['serviceTier'],flush=True)
            result_context,_=audit(homes[key],tid)
            assert result_context==(prefs[j]["model"],prefs[j]["effort"])
            assert route['profile']==key and answer==marker
    finally:
        if tid:
            try:call(8,'thread/archive',threadId=tid)
            except Exception as e:print('archive',str(e)[:130])
        proc.stdin.close()
        proc.wait(timeout=15)
        if tid:
            archive_origin(homes[a],tid)
    for home,expected in zip(homes.values(),("priority","default")):
        _,feedback=audit(home,tid)
        assert ("service_tier",expected) in feedback

if __name__=='__main__':
    if len(sys.argv)!=3:sys.exit('Pass two distinct local profile IDs.')
    with tempfile.TemporaryDirectory() as root:run(Path(root),*sys.argv[1:])
