"""Opt-in. Real inference on the selected central reserve, no login files on Debian."""
from pathlib import Path
import os, json, subprocess, time, selectors, secrets, tempfile, shutil
gateway=Path(__file__).resolve().parents[1]
binary=os.environ.get("VIBE_TEST_BRIDGE",gateway/"native/target/release/vibegateway-bridge")
relative=Path("vibegateway-native/ssh/debian-local/central")
root=Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")/relative
central="--central" in os.sys.argv
if not central:
    relative=relative.parent
    root=root.parent
source,target=os.environ["VG_TEST_SOURCE"],os.environ["VG_TEST_TARGET"]
with tempfile.TemporaryDirectory() as tmp:
    dest=Path(tmp)/relative
    dest.mkdir(parents=True)
    index=json.loads((root/"library.json").read_text())
    index["accounts"]=[a for a in index["accounts"] if a["id"] in (source,target)]
    assert len(index["accounts"])==2
    (dest/"library.json").write_text(json.dumps(index))
    env=dict(os.environ,VIBEGATEWAY_CENTRAL="1" if central else "0",XDG_DATA_HOME=tmp)
    def order(first,path):
        ids=[first,target if first==source else source]
        subprocess.run([binary,"--ssh-rules"],input=json.dumps(dict(path=path,order=ids)),env=env,text=True,stdout=-3,check=True)
    order(source,"*")
    p=subprocess.Popen([binary,"--ssh-stdio"],stdin=-1,stdout=-1,bufsize=0,env=env)
    poll=selectors.DefaultSelector()
    poll.register(p.stdout,selectors.EVENT_READ)
    def read(deadline):
        if not poll.select(max(0,deadline-time.monotonic())):raise TimeoutError()
        line=p.stdout.readline()
        if not line:raise RuntimeError("bridge disconnected")
        msg=json.loads(line)
        if "method" in msg and "id" in msg:raise RuntimeError("Unexpected request "+msg["method"])
        if msg.get("method")=="error":raise RuntimeError(str(msg["params"]["error"].get("codexErrorInfo")))
        return msg
    def call(i,method,**params):
        msg=dict(method=method,params=params)
        if i:msg["id"]=i
        p.stdin.write((json.dumps(msg)+"\n").encode())
        if not i:return
        until=time.monotonic()+65
        while True:
            msg=read(until)
            if msg.get("id")==i:
                if "error" in msg:raise RuntimeError(method+" "+str(msg["error"].get("message"))[:180])
                return msg["result"]
    try:
        call(1,"initialize",clientInfo=dict(name="vibegateway",version="0.17.0"),capabilities=dict(experimentalApi=True))
        call(None,"initialized")
        if central:
            assert call(3,"getAuthStatus",includeToken=True,refreshToken=False)["authToken"] is None
        thread=call(5,"thread/start",cwd="/tmp",approvalPolicy="never",sandbox="read-only",ephemeral=False)["thread"]
        print("thread",thread["id"])
        one,two=secrets.token_hex(4),secrets.token_hex(4)
        def turn(i,first,prompt,expected):
            order(first,"/tmp")
            call(i,"turn/start",threadId=thread["id"],input=[dict(type="text",text=prompt+" Sem ferramentas.",text_elements=[])])
            until=time.monotonic()+90
            answer=""
            while True:
                msg=read(until)
                params=msg.get("params",{})
                if msg.get("method")=="item/completed" and params["item"]["type"]=="agentMessage":
                    answer=params["item"]["text"].strip()
                if msg.get("method")=="turn/completed":
                    assert params["threadId"]==thread["id"] and params["turn"]["status"]=="completed"
                    break
            route=json.loads((dest/"routes.json").read_text())["projects"]["/tmp"]["profile"]
            print("profile",route,"context",answer==expected)
            assert route==first and answer==expected
        if not central:
            turn(6,source,"Primeiro código "+one+". Responda apenas com esse código.",one)
            turn(7,target,"Segundo código "+two+". Responda apenas com esse código.",two)
            turn(8,source,"Responda apenas com o primeiro e segundo códigos separados por / sem espaços.",one+"/"+two)
        else:
            turn(6,target,"Responda apenas "+one,one)
    finally:
        p.stdin.close()
        p.wait(timeout=15)
