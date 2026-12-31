"""Opt-in live SSH test. Uses a synthetic history and sends short model requests."""
import json, os, secrets, selectors, shutil, subprocess, sys, tempfile, time
from pathlib import Path

src = Path(__file__).resolve().parents[1]/"native/src"
rel = Path("vibegateway-native/ssh/debian-local")
root = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")/rel
streaming = "--stream" in sys.argv
source,target=os.environ["VG_TEST_SOURCE"],os.environ["VG_TEST_TARGET"]
helpers = "\n".join((src/(n+".py")).read_text() for n in ("library","failover","quota_wait","desktop","ssh_remote"))
controller = (src/"ssh_local.py").read_text()
# Only the two preflight decisions see a stale reading. The actual turn,
# provider error, transfer and all subsequent quota queries are live.
fixture = """
# This fixture owns the two server probes. Test the client separately in client_live.py.
ClientAccount.start = lambda self: None
real_state = quota_state
stale = [True, True]
def quota_state(report):
    state = real_state(report)
    if stale:
        if state != 'empty':
            raise ValueError('Primary is no longer exhausted')
        stale.pop()
        return 'available'
    return state
"""
if streaming:
    # Stop the real source after visible output. Only translate the resulting
    # interrupted status into the provider's quota notification in this fixture.
    fixture = """
original_incoming = Desktop.incoming
def interrupt_stream(self,key,msg):
    p = msg.get("params") or {}
    method = msg.get("method")
    if key == self.primary:
        if msg.get("id") == "test-stop":
            assert "error" not in msg
            return
        if getattr(self,"cut",False):
            if method in ("item/agentMessage/delta","item/completed","thread/status/changed"):
                return
            if method=="turn/completed":
                t=p["turn"]
                assert t["status"]=="interrupted", t["status"]
                self.cut=False
                err=dict(codexErrorInfo="usageLimitExceeded",message="Simulated usage limit")
                original_incoming(self,key,dict(method="error",params=dict(threadId=p["threadId"],turnId=t["id"],error=err,willRetry=False)))
                t.update(status="failed",error=err)
        elif method=="item/agentMessage/delta":
            self.n=getattr(self,"n",0)+len(p["delta"])
            if self.n>=54:
                self.cut=True
                print("Real stream interrupted at",self.n,file=sys.stderr)
                send(self.server(key),dict(id="test-stop",method="turn/interrupt",params=dict(threadId=p["threadId"],turnId=p["turnId"])))
    original_incoming(self,key,msg)
Desktop.incoming=interrupt_stream
"""
script = "__name__='helpers'\nREMOTE="+repr(helpers)+"\nexec(REMOTE)\n"+fixture+controller
with tempfile.TemporaryDirectory() as d:
    folder = Path(d)/rel
    folder.mkdir(parents=True)
    for name in ("library.json","failover.json"):
        shutil.copyfile(root/name,folder/name)
    if streaming:
        (folder/"failover.json").write_text(json.dumps({"*":[source,target],"prefer:unassigned":[source]}))
    assert json.loads((folder/"failover.json").read_text())["*"]==[source,target]
    p = subprocess.Popen([sys.executable,"-I","-B","-c",script,"serve"],env=dict(os.environ,XDG_DATA_HOME=d),
                         stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0)
    poll = selectors.DefaultSelector()
    poll.register(p.stdout,selectors.EVENT_READ)
    marker = "VG-"+secrets.token_hex(6)
    sequence="|".join(f"{n:03}" for n in range(1,81))+"|"+marker
    def receive(until):
        if not poll.select(max(0,until-time.monotonic())):raise TimeoutError("RPC")
        line=p.stdout.readline()
        if not line:raise RuntimeError("bridge closed")
        msg=json.loads(line)
        if "method" in msg and "id" in msg:raise RuntimeError("Unexpected request "+msg["method"])
        return msg
    def call(i,method,**params):
        req=dict(method=method,params=params)
        if i:req["id"]=i
        p.stdin.write((json.dumps(req)+"\n").encode())
        if not i:return
        until=time.monotonic()+60
        while True:
            msg=receive(until)
            if msg.get("id")==i:
                if "error" in msg:raise RuntimeError(str(msg["error"])[:250])
                return msg["result"]
    def profile():
        return json.loads((folder/"routes.json").read_text())["projects"]["unassigned"]["profile"]
    def turn(i,text):
        call(i,"turn/start",threadId=tid,input=[dict(type="text",text=text,text_elements=[])])
        until=time.monotonic()+100
        answer=""
        starts=[]
        deltas=[]
        items=set()
        expected=sequence if streaming and i==4 else marker
        while True:
            msg=receive(until)
            method=msg.get("method")
            params=msg.get("params") or {}
            if method=="error":
                err=params.get("error",{})
                print("error",err.get("codexErrorInfo"),str(err.get("message"))[:140])
                raise RuntimeError("Visible error")
            if method in ("turn/started","turn/completed","item/completed"):
                assert params["threadId"]==tid
            if method=="turn/started":
                starts.append(params["turn"]["id"])
                print("started",profile())
                assert profile()==(source if i==4 else target)
            if method=="item/agentMessage/delta":
                assert params["turnId"]==starts[0]
                items.add(params["itemId"])
                deltas.append(params["delta"])
            if method=="item/completed" and params["item"]["type"]=="agentMessage":
                answer=params["item"]["text"].strip()
            if method=="turn/completed":
                t=params["turn"]
                print("completed",profile(),t["status"],(t.get("error") or {}).get("codexErrorInfo"))
                assert t["status"]=="completed" and profile()==target
                assert starts==[t["id"]] and len(items)==1
                print("received",len(answer),"expected",len(expected),"one visible turn and message")
                assert answer==expected and "".join(deltas)==expected,(answer[:110],"".join(deltas)[:110])
                print("exact match",i)
                return
    try:
        call(1,"initialize",clientInfo=dict(name="vibegateway",version="0.14.0"),capabilities=dict(experimentalApi=True))
        call(None,"initialized")
        thread=call(2,"thread/start",cwd="/tmp",approvalPolicy="never",sandbox="read-only",ephemeral=False)["thread"]
        tid=thread["id"]
        print("thread",tid)
        assert source in Path(thread["path"]).parts
        call(3,"thread/inject_items",threadId=tid,items=[
          dict(type="message",role="user",content=[dict(type="input_text",text="Guarde o código deste teste de continuidade: "+marker)]),
          dict(type="message",role="assistant",content=[dict(type="output_text",text="Código guardado.")])])
        if streaming:
            turn(4,"Escreva exclusivamente a sequência de 001 até 080 em ordem, com três dígitos por número, separados por | e sem espaços. Após 080 acrescente | e o código guardado. Sem ferramentas nem formatação.")
        else:
            turn(4,"Responda somente com o código que pedi para guardar. Não use ferramentas.")
        turn(5,"Repita apenas o código VG que pedi para guardar, sem a sequência e sem ferramentas.")
        row=call(6,"thread/read",threadId=tid,includeTurns=True)["thread"]
        assert row["id"]==tid and target in Path(row["path"]).parts
        print("same thread, destination verified, turns",len(row["turns"]))
    finally:
        p.stdin.close()
        p.wait(timeout=15)
