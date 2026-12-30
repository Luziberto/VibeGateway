"""Opt-in: real account reads, transient availability gate, isolated bridge and synthetic thread."""
from pathlib import Path
import runpy,json,os,subprocess,sys,tempfile,time,selectors,shutil
base=Path(__file__).resolve().parents[1]
src=base/'native/src'
cli='/usr/lib/chatgpt/resources/codex'
ssh='--ssh' in sys.argv
central='--central' in sys.argv
local=not (ssh or central)
data=Path.home()/'.local/share/vibegateway-native'
rel=Path('vibegateway-native')
if not local:
    rel=rel/'ssh/debian-local'
    if central:rel=rel/'central'
a,b=os.getenv("VG_TEST_SOURCE"),os.getenv("VG_TEST_TARGET")
def setup(tmp):
    if not a or not b or a==b:raise ValueError("Set distinct VG_TEST_SOURCE and VG_TEST_TARGET profiles")
    folder=tmp/rel
    folder.mkdir(parents=True)
    homes={k:h for k,_,h in runpy.run_path(str(src/'library.py'))['sources']()} if local else {}
    index=json.loads((data.parent/rel/'library.json').read_text())
    accounts=[next(row for row in index['accounts'] if row['id']==key) for key in (a,b)]
    (folder/'library.json').write_text(json.dumps(dict(accounts=accounts)))
    (folder/'failover.json').write_text(json.dumps({'*':[a,b]}))
    env=dict(os.environ,XDG_DATA_HOME=str(tmp),VIBEGATEWAY_ROUTES=str(folder),
             VIBEGATEWAY_CENTRAL='1' if central else '0',
             CODEX_HOME=str(homes[a]) if local else str(tmp/'client'))
    for k in ('CODEX_CLI_PATH','OPENAI_API_KEY','CODEX_ACCESS_TOKEN','CODEX_API_KEY','VIBEGATEWAY_LIBRARY','VIBEGATEWAY_SSH'):
        env.pop(k,None)
    # Only restrict availability initially. No changes to reports or events.
    helpers='\n'.join((src/(n+'.py')).read_text() for n in ('library','failover','desktop','ssh_remote'))
    code="__name__='helpers'\nREMOTE="+repr(helpers)+"\nexec(REMOTE)\n"
    if not local:
        code+=(src/'ssh_local.py').read_text().split('\ntry:\n    main()')[0].replace('# CENTRAL_DESKTOP',(src/'ssh_central.py').read_text())
    code+="""
gate=Path(os.environ["XDG_DATA_HOME"])/"available"
original=ClientAccount.order
def gated(self):
    return original(self) if gate.exists() else [self.bridge.primary]
ClientAccount.order=gated
"""
    code+='\nDATA=Path.home()/".local/share"\ndesktop()\n' if local else '\nserve()\n'
    adapter=tmp/'adapter'
    adapter.write_text("""#!/usr/bin/python3 -IB
import os,sys
cli='/usr/lib/chatgpt/resources/codex'
args=sys.argv[1:]
os.environ.pop('CODEX_CLI_PATH',None)
if 'app-server' not in args or set(args)&{'--print-startup-config','--startup-oauth','--startup-sign-out','--listen','proxy','daemon','--help','generate-ts'}:
    os.execv(cli,[cli,*args])
sys.argv=['bridge','desktop',cli,*args]
"""+code)
    adapter.chmod(0o700)
    return folder,env,adapter,accounts

if __name__=='__main__':
 with tempfile.TemporaryDirectory() as name:
    tmp=Path(name)
    folder,env,adapter,accounts=setup(tmp)
    p=subprocess.Popen([adapter,'app-server'],stdin=-1,stdout=-1,stderr=None if '--debug' in sys.argv else -3,env=env,bufsize=0)
    poll=selectors.DefaultSelector()
    poll.register(p.stdout,selectors.EVENT_READ)
    def receive(until):
        if not poll.select(max(0,until-time.monotonic())):raise TimeoutError()
        line=p.stdout.readline()
        if not line:raise RuntimeError('controller closed')
        msg=json.loads(line)
        if 'method' in msg and 'id' in msg:raise RuntimeError(msg['method'])
        return msg
    def call(i,method,**params):
        msg=dict(method=method,params=params)
        if i:msg['id']=i
        p.stdin.write((json.dumps(msg)+'\n').encode())
        if not i:return
        until=time.monotonic()+60
        while True:
            msg=receive(until)
            if msg.get('id')==i:
                if 'error' in msg:raise RuntimeError(method+' '+str(msg['error'].get('code')))
                return msg['result']
    def verify(i,j):
        info=call(i,'account/read',refreshToken=False)
        assert info['account']['email']==accounts[j]['name']
        limits=call(i+1,'account/rateLimits/read',excludeResetCreditDetails=True)
        blocked=any((limits['rateLimits'].get(k) or {}).get('usedPercent')==100 for k in ('primary','secondary'))
        print('identity matches',j,'blocked',blocked,'ordinary',limits.get('ordinaryUsageAllowed'),flush=True)
        assert blocked==(j==0)
    try:
        call(1,'initialize',clientInfo=dict(name='vibegateway',version='0.21.0'),capabilities=dict(experimentalApi=True))
        call(None,'initialized')
        verify(2,0)
        thread=call(4,'thread/start',cwd='/tmp',approvalPolicy='never',sandbox='read-only',ephemeral=False)['thread']
        tid=thread['id']
        marker='VG-'+os.urandom(4).hex()
        call(5,'thread/inject_items',threadId=tid,items=[dict(type='message',role='user',content=[dict(type='input_text',text='Guarde o código '+marker)])])
        (tmp/'available').touch()
        until=time.monotonic()+85
        events=[]
        while True:
            ev=receive(until)
            if ev.get('method') in ('account/updated','account/rateLimits/updated'):
                events.append(ev['method'])
                if events[-2:]==['account/updated','account/rateLimits/updated']:break
        print('idle recovery events',events[-2:],flush=True)
        verify(6,1)
        call(8,'turn/start',threadId=tid,input=[dict(type='text',text='Responda apenas o código guardado, sem ferramentas.',text_elements=[])])
        answer=''
        until=time.monotonic()+90
        while True:
            msg=receive(until)
            params=msg.get('params',{})
            if msg.get('method')=='item/completed' and params['item']['type']=='agentMessage':
                answer=params['item']['text'].strip()
            if msg.get('method')=='turn/completed':
                assert params['threadId']==tid and params['turn']['status']=='completed' and answer==marker
                break
        assert p.poll() is None
        print('same process, same thread, exact answer',flush=True)
    finally:
        p.stdin.close()
        p.wait(timeout=15)
