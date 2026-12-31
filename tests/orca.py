"""Offline JSONL integration tests, including two independent Orca processes."""
import json
import os
from pathlib import Path
import select
import sqlite3
import subprocess
import tempfile
import time
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "\n".join((ROOT/"native/src"/(name+".py")).read_text()
                   for name in ("library","failover","desktop","orca_recovery","orca","orca_plan","orca_team","orca_terminal_recovery"))
# Keep the fixture below Linux’s single-argument limit.
SOURCE = f"exec(__import__('zlib').decompress({zlib.compress(SOURCE.encode())!r}))"
FAKE = '''#!/usr/bin/python3
import json, sys, uuid, os
from pathlib import Path
home=Path(os.environ["CODEX_HOME"])
assert "OPENAI_API_KEY" not in os.environ and "VIBEGATEWAY_ROUTES" not in os.environ
assert sys.argv[1:]==["-c","features.plugins=false","app-server"]
def send(**data):
    print(json.dumps(data),flush=True)
for line in sys.stdin:
    msg=json.loads(line)
    if "id" not in msg: continue
    method=msg["method"]
    params=msg.get("params") or {}
    rid=msg["id"]
    result={}
    if method=="account/rateLimits/read":
        result=dict(rateLimits=dict(primary=dict(usedPercent=100 if (home/"empty").exists() else 1)))
    elif method=="account/read":
        result=dict(userId=home.name,account=dict(type="chatgpt"))
    elif method=="thread/start":
        tid=str(uuid.uuid4())
        path=home/"sessions"/("rollout-test-"+tid+".jsonl")
        path.write_text(json.dumps(dict(type="session_meta",payload=dict(id=tid)))+chr(10))
        result=dict(thread=dict(id=tid,path=str(path)),profile=home.name)
    elif method=="thread/read":
        result=dict(thread=dict(id=tid,path=str(path)))
    elif method=="thread/unsubscribe":
        result=dict(status="unsubscribed")
    elif method=="thread/resume":
        tid=params["threadId"]
        path=Path(params.get("path") or home/"sessions"/("rollout-test-"+tid+".jsonl"))
        assert path.is_file() and path.parent.parent==home
        result=dict(thread=dict(id=tid,path=str(path)))
    elif method=="turn/start":
        assert params["threadId"]==tid
        if (home/"reject").exists():
            send(id=rid,error=dict(code=-1,data=dict(codexErrorInfo="usageLimitExceeded")))
            continue
        turn=dict(id=home.name+"-turn",status="inProgress")
        send(id=rid,result=dict(turn=turn,profile=home.name))
        if (home/"interrupt").exists():
            turn.update(status="failed",error=dict(codexErrorInfo="usageLimitExceeded"))
        elif (home/"complete").exists():
            assert params["input"][0]["text"].startswith("Continue a tarefa")
            turn.update(status="completed")
        else: continue
        send(method="turn/completed",params=dict(threadId=tid,turn=turn))
        continue
    send(id=rid,result=result)
'''

class OrcaTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.dir=self.base/"vibegateway-native"
        self.dir.mkdir()
        profiles=[]
        for key in getattr(self,"profile_keys","abc"):
            home=self.base/key
            (home/"sessions").mkdir(parents=True)
            db=sqlite3.connect(home/"state_5.sqlite")
            db.execute("create table threads(id,rollout_path,archived)")
            db.close()
            profiles.append(dict(id=key,home=str(home),quotaId=key))
        (self.dir/"profiles.json").write_text(json.dumps(dict(profiles=profiles)))
        (self.dir/"library.json").write_text(json.dumps(dict(accounts=profiles)))
        self.fake=self.base/"fake"
        self.fake.write_text(FAKE)
        self.fake.chmod(0o700)

    def agent(self, delay=15, terminal=False):
        env=dict(HOME=str(self.base),XDG_CONFIG_HOME=str(self.base),XDG_DATA_HOME=str(self.base),
                 VIBEGATEWAY_ROUTES=str(self.base),OPENAI_API_KEY="ignored",PATH="/usr/bin")
        env["ORCA_AGENT_SESSION_ID"]=getattr(self,"session","")
        if terminal:
            env["VIBEGATEWAY_ORCA_TERMINAL"]="1"
        cmd="__name__='test'\n"+SOURCE+"\nCLI="+repr(str(self.fake))+f"\nOrcaFailover.retry_delay={delay}\norca()"
        p=subprocess.Popen(["/usr/bin/python3","-IB","-c",cmd,"-c","features.plugins=false","app-server"],
                           stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=env,bufsize=0)
        def stop():
            p.stdin.close()
            try: p.wait(timeout=5)
            finally:
                if p.poll() is None: p.kill();p.wait()
                p.stdout.close()
        self.addCleanup(stop)
        self.rpc(p,1,"initialize")
        self.send(p,dict(method="initialized"))
        return p

    def send(self,p,msg):
        p.stdin.write((json.dumps(msg)+"\n").encode())

    def receive(self,p):
        self.assertTrue(select.select([p.stdout],[],[],6)[0],"timeout")
        return json.loads(p.stdout.readline())

    def rpc(self,p,rid,method,**params):
        self.send(p,dict(id=rid,method=method,params=params))
        msg=self.receive(p)
        self.assertEqual(msg.get("id"),rid,msg)
        return msg

    def start(self,p):
        return self.rpc(p,2,"thread/start",cwd=str(self.base))["result"]

    def turn(self,p,thread):
        return self.rpc(p,3,"turn/start",threadId=thread["thread"]["id"],input=[dict(type="text",text="once")])["result"]

    def test_parallel_failover_and_release(self):
        one,two=self.agent(),self.agent()
        for p in (one,two): self.send(p,dict(id=2,method="thread/start",params={}))
        threads=[self.receive(p)["result"] for p in (one,two)]
        self.assertEqual({t["profile"] for t in threads},{"a","b"})
        first,second=threads
        self.assertEqual(self.turn(one,first)["profile"],first["profile"])
        (self.base/second["profile"]/"reject").touch()
        self.assertEqual(self.turn(two,second)["profile"],"c")
        active=self.dir/"active"
        rows=[json.loads(f.read_text())[0] for f in active.glob("*.json")]
        self.assertEqual({row["account"] for row in rows},{first["profile"],"c"})
        self.assertEqual({row["client"] for row in rows},{"Orca"})
        self.assertEqual(len({row["session"] for row in rows}),2)
        self.assertFalse((self.base/"routes.json").exists())
        (self.base/second["profile"]/"empty").touch()
        one.stdin.close()
        one.wait(timeout=5)
        self.assertEqual(len(list(active.glob("*.json"))),1)
        self.assertEqual(self.start(self.agent())["profile"],first["profile"])

    def test_worktree_and_isolation(self):
        data=json.loads((self.dir/"library.json").read_text())
        repo=self.base/"repo"
        work=self.base/"outside"
        work.mkdir()
        (work/".git").write_text("gitdir: "+str(repo/".git/worktrees/one")+"\n")
        data["projects"]=[dict(id=0,name="One",roots=[str(repo)])]
        (self.dir/"library.json").write_text(json.dumps(data))
        (self.dir/"failover.json").write_text(json.dumps({"project:One":["c","b","a"]}))
        p=self.agent()
        self.assertIn("error",self.rpc(p,10,"thread/resume",threadId="desktop-chat"))
        self.assertEqual(self.rpc(p,11,"thread/list")["result"]["data"],[])
        self.assertEqual(self.rpc(p,2,"thread/start",cwd=str(work))["result"]["profile"],"c")

    def terminal_fixture(self):
        # A pre-adapter CLI conversation has no entry in orca/threads.
        tid="01a00000-0000-7000-8000-000000000005"
        path=self.base/"a/sessions"/("rollout-test-"+tid+".jsonl")
        original=json.dumps(dict(type="session_meta",payload=dict(id=tid)))+"\n"
        path.write_text(original)
        for key in "abc":
            db=sqlite3.connect(self.base/key/"state_5.sqlite")
            db.executescript("""
                create table projects(id,name,position,metadata,created_at_ms,updated_at_ms);
                create table project_roots(project_id,path);
                create table thread_attachments(thread_id);
                drop table threads;
                create table threads(id,rollout_path,archived,name,title,first_user_message,
                  updated_at,project_id,cwd,created_at,thread_source,source,updated_at_ms,
                  model_provider,cli_version,originator,history_mode,recency_at,thread_section_id,
                  section_position,attached_thread_parent_id,model,reasoning_effort);
            """)
            if key=="a":
                db.execute("insert into projects values(1,'One',0,null,0,0)")
                db.execute("insert into project_roots values(1,?)",(str(self.base),))
                db.execute("insert into threads(id,rollout_path,archived,cwd,source,updated_at) values(?,?,0,?,'cli',1)",
                           (tid,str(path),str(self.base)))
            db.commit()
            db.close()
        return tid,path,original

    def test_terminal_resume_and_project_order(self):
        tid,path,original=self.terminal_fixture()
        (self.dir/"failover.json").write_text(json.dumps({"*":["a"],"project:One":["c","b","a"]}))
        (self.base/"c/empty").touch()
        p=self.agent(terminal=True)
        self.rpc(p,12,"account/read")
        t=self.rpc(p,2,"thread/resume",threadId=tid)["result"]
        self.assertEqual(t["thread"]["id"],tid)
        self.assertEqual(self.turn(p,t)["profile"],"b")
        self.assertEqual(path.read_text(),original)
        self.assertEqual((self.base/"b/sessions"/path.name).read_text(),original)

    def test_terminal_restart_while_exhausted(self):
        tid,history,original=self.terminal_fixture()
        p=self.agent(delay=1,terminal=True)
        self.rpc(p,12,"account/read")
        t=self.rpc(p,2,"thread/resume",threadId=tid,cwd=str(self.base))["result"]
        (self.base/"a/interrupt").touch()
        for key in "bc":
            (self.base/key/"empty").touch()
        self.assertEqual(self.turn(p,t)["profile"],"a")
        path=self.dir/"orca/waiting/local/terminals"/(tid+".json")
        for _ in range(150):
            if path.exists(): break
            time.sleep(.02)
        row=json.loads(path.read_text())
        self.assertEqual(row["turn"],"a-turn")
        self.assertEqual(row["cwd"],str(self.base))
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        marker="Retomar tarefa após a renovação da cota · "+row["nonce"]
        params=dict(threadId=tid,input=[dict(type="text",text=marker)])
        (self.base/"a/empty").touch()
        q=self.agent(delay=1,terminal=True)
        self.rpc(q,4,"thread/resume",threadId=tid)
        self.assertIn("error",self.rpc(q,5,"turn/start",**params))
        p.kill()
        p.wait(timeout=5)
        self.assertEqual(self.rpc(q,6,"turn/start",**params)["result"]["turn"]["status"],"inProgress")
        self.assertEqual(self.receive(q)["method"],"turn/started")
        self.assertFalse(select.select([q.stdout],[],[],.4)[0])
        self.assertTrue(path.exists())
        (self.base/"b/complete").touch()
        (self.base/"b/empty").unlink()
        self.assertEqual(self.receive(q)["params"]["turn"]["status"],"completed")
        self.assertFalse(path.exists())
        self.assertIn("error",self.rpc(q,7,"turn/start",**params))
        self.assertEqual(history.read_text(),original)

    def test_workspace_owner_quota(self):
        module={"__name__":"test"}
        exec(SOURCE,module)
        for field in ("rateLimitReachedType","rate_limit_reached_type"):
            self.assertTrue(module["quota_error"]({"data":{field:"workspace_owner_credits_depleted"}}))
        self.assertFalse(module["quota_error"]({"message":"unrelated failure"}))

    def test_cached_reset_and_fresh_check(self):
        data=json.loads((self.dir/"library.json").read_text())
        data["accounts"][0]["limits"]=[dict(usedPercent=100,resetsAt=4102444800)]
        data["accounts"][1]["limits"]=[dict(usedPercent=100,resetsAt=1)]
        (self.dir/"library.json").write_text(json.dumps(data))
        self.assertEqual(self.start(self.agent())["profile"],"b")

    def test_mid_turn_quota(self):
        p=self.agent()
        t=self.start(p)
        (self.base/"a/interrupt").touch()
        (self.base/"b/complete").touch()
        self.assertEqual(self.turn(p,t)["profile"],"a")
        turn=self.receive(p)["params"]["turn"]
        self.assertEqual((turn["status"],turn["id"]),("completed","a-turn"))

    def test_second_interruption(self):
        p=self.agent()
        t=self.start(p)
        for k in "ab":
            (self.base/k/"interrupt").touch()
        (self.base/"c/complete").touch()
        self.assertEqual(self.turn(p,t)["profile"],"a")
        turn=self.receive(p)["params"]["turn"]
        self.assertEqual((turn["id"],turn["status"]),("a-turn","completed"))

    def pause(self):
        (self.base/"a/empty").unlink(missing_ok=True)
        p=self.agent(delay=1)
        t=self.start(p)
        (self.base/"a/interrupt").touch()
        for k in "bc":
            (self.base/k/"empty").touch()
        self.assertEqual(self.turn(p,t)["profile"],"a")
        (self.base/"a/empty").touch()
        until=time.monotonic()+3
        path=self.dir/"active"/(str(p.pid)+".json")
        while time.monotonic()<until:
            if path.exists() and json.loads(path.read_text())[0].get("retryAt",0)>time.time()*1000:
                return p,t
            time.sleep(.02)
        self.fail("waiting agent missing")

    def test_resume_any_account(self):
        for key in "ca":
            with self.subTest(key=key):
                p,t=self.pause()
                self.assertFalse(select.select([p.stdout],[],[],1.2)[0])
                (self.base/"a/interrupt").unlink()
                (self.base/key/"complete").touch()
                (self.base/key/"empty").unlink()
                msg=self.receive(p)
                self.assertEqual(msg["params"]["threadId"],t["thread"]["id"])
                turn=msg["params"]["turn"]
                self.assertEqual((turn["status"],turn["id"]),("completed","a-turn"))
                p.stdin.close()
                p.wait(timeout=5)
                (self.base/key/"complete").unlink()

    def test_cancel_wait(self):
        p,t=self.pause()
        self.send(p,dict(id=4,method="turn/interrupt",params=dict(threadId=t["thread"]["id"],turnId="a-turn")))
        self.assertEqual(self.receive(p)["params"]["turn"]["status"],"interrupted")
        self.assertEqual(self.receive(p)["params"]["status"]["type"],"idle")
        self.assertEqual(self.receive(p)["id"],4)
        (self.base/"c/empty").unlink()
        self.assertFalse(select.select([p.stdout],[],[],1.3)[0])
        self.assertFalse(list((self.dir/"active").glob("*.json")))

    def test_persistent_resume(self):
        self.session="01a00000-0000-0000-0000-000000000001"
        p,t=self.pause()
        tid=t["thread"]["id"]
        path=self.dir/"orca"/"waiting"/"local"/(self.session+".json")
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        self.assertEqual(json.loads(path.read_text())["thread"],tid)
        p.stdin.close()
        p.wait(timeout=5)
        q=self.agent(delay=1)
        self.rpc(q,4,"thread/resume",threadId=tid)
        msg=dict(threadId=tid,input=[dict(type="text",text="Orca restarted. Resume the original unfinished user task")])
        resumed=self.rpc(q,5,"turn/start",**msg)["result"]["turn"]
        self.assertEqual(self.receive(q)["method"],"turn/started")
        self.assertFalse(select.select([q.stdout],[],[],.4)[0])
        other=self.agent()
        self.assertIn("error",self.rpc(other,6,"turn/start",**msg))
        (self.base/"c/complete").touch()
        (self.base/"c/empty").unlink()
        result=self.receive(q)["params"]["turn"]
        self.assertEqual((result["id"],result["status"]),(resumed["id"],"completed"))
        self.assertFalse(path.exists())

    def test_cancel_drops_checkpoint(self):
        self.session="01a00000-0000-0000-0000-000000000002"
        p,t=self.pause()
        path=self.dir/"orca"/"waiting"/"local"/(self.session+".json")
        self.assertTrue(path.exists())
        self.send(p,dict(id=4,method="turn/interrupt",params=dict(threadId=t["thread"]["id"],turnId="a-turn")))
        self.assertEqual(self.receive(p)["params"]["turn"]["status"],"interrupted")
        self.assertFalse(path.exists())

    def test_live_daemon_waits_for_reopen(self):
        self.session="01a00000-0000-0000-0000-000000000003"
        root=self.base/"orca"
        root.mkdir()
        runtime=root/"orca-runtime.json"
        runtime.write_text(json.dumps(dict(runtimeId="before")))
        p,t=self.pause()
        runtime.unlink()
        (self.base/"c/complete").touch()
        (self.base/"c/empty").unlink()
        self.assertFalse(select.select([p.stdout],[],[],2.1)[0])
        row=json.loads((self.dir/"active"/(str(p.pid)+".json")).read_text())[0]
        self.assertTrue(row["offline"])
        runtime.write_text(json.dumps(dict(runtimeId="after")))
        self.assertEqual(self.receive(p)["params"]["turn"]["status"],"completed")

    def test_recovery_fallback_is_idempotent(self):
        sid="01a00000-0000-0000-0000-000000000004"
        path=self.base/(sid+".json")
        sent=[]
        chat=dict(orcaSessionId=sid,entries=[dict(kind="error",text="Codex stopped while this response was in progress.")])
        def cli(action,session,*args):
            self.assertEqual(session,sid)
            if action=="show":
                return dict(places=[dict(agent="codex",hostId="local",kind="chat",orcaSessionId=sid)])
            if action=="read":
                return chat
            sent.append(args)
        module={"__name__":"offline"}
        exec(SOURCE,module)
        module.update(local_cli=cli,runtime=lambda:"after")
        module["store_wait"](path,dict(runtime="before",nonce="test"))
        def check():
            module["wake_chat"](path,"after")
        with module["acquire"](path.with_suffix(".lock")):
            check()
        chat["state"]="working"
        check()
        self.assertFalse(sent)
        chat["state"]="done"
        check()
        check()
        self.assertEqual(sent,[(module["RESUME"]+"test",)])

    def test_shared_quota_and_account_guard(self):
        data=json.loads((self.dir/"library.json").read_text())
        data["accounts"][1]["quotaId"]="a"
        (self.dir/"library.json").write_text(json.dumps(data))
        (self.base/"a/empty").touch()
        p=self.agent()
        self.assertIn("error",self.rpc(p,16,"account/logout"))
        self.assertEqual(self.start(p)["profile"],"c")
        self.assertIn("error",self.rpc(self.agent(),2,"thread/start"))

if __name__=="__main__":
    unittest.main()
