"""Separate JSON-RPC adapters with a local stand-in for the Orca launcher."""
import importlib.util
import json
from pathlib import Path
import subprocess
import time
import unittest
import uuid

spec = importlib.util.spec_from_file_location("fixture",Path(__file__).with_name("orca.py"))
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

LAUNCHER = '''#!/usr/bin/python3
import sys,json,os,subprocess
from pathlib import Path
base=Path(os.environ["HOME"])
args=sys.argv[1:]
if args[0]=="orchestration":
    assert "secret" not in " ".join(args)
    path=base/"tasks.json"
    tasks=json.loads(path.read_text()) if path.exists() else {}
    def opt(name):return args[args.index(name)+1]
    if args[1]=="run-create":
        out=dict(runId="test-run")
    elif args[1]=="run-show":
        assert opt("--id")=="test-run"
        out=dict(runId="test-run")
    elif args[1]=="task-list" and "--ready" not in args:
        assert opt("--run")=="test-run"
        out=dict(runId="other" if (base/"wrong-run").exists() else "test-run",tasks=list(tasks.values()))
    elif args[1]=="task-create":
        k=str(len(tasks))
        tasks[k]=dict(id=k,deps=json.loads(opt("--deps")) if "--deps" in args else [],status="ready")
        out=dict(taskId=k)
    elif args[1]=="task-list":
        out=dict(tasks=[v for v in tasks.values() if v["status"]=="ready" and
                        all(tasks[x]["status"]=="completed" for x in v["deps"])])
        if (base/"deny-ready").exists():out["tasks"]=[]
    else:
        assert args[1]=="task-update"
        tasks[opt("--id")]["status"]=opt("--status")
        out={}
    path.write_text(json.dumps(tasks))
    print(json.dumps(dict(ok=True,result=out)))
    sys.exit()
assert args[args.index("--surface")+1]=="chat"
assert args[args.index("--environment")+1]=="local"
ticket=args[args.index("--prompt")+1]
assert ticket.startswith("VibeGateway worker ") and "secret" not in ticket
slot=ticket.split()[-1]
cwd=base
if args[0]=="worktree":
    cwd=base/("checkout"+slot)
    branch=args[args.index("--branch")+1]
    subprocess.run(["git","worktree","add","-q","-b",branch,str(cwd),"HEAD"],check=True)
(base/("launch"+slot)).write_text(json.dumps([ticket,str(cwd)]))
if (base/"runner.py").exists():
    subprocess.Popen([sys.executable,"-IB",str(base/"runner.py"),ticket,str(cwd)],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
print(json.dumps(dict(ok=True,result=dict(launch=dict(outcome=dict(kind="terminal" if (base/"terminal").exists() else "structured",handle="orca_session_id:"+slot),prompt=dict(outcome="journaled"))))))
'''

class Team(unittest.TestCase):
    agent=fixture.OrcaTest.agent
    rpc=fixture.OrcaTest.rpc
    receive=fixture.OrcaTest.receive
    send=fixture.OrcaTest.send
    start=fixture.OrcaTest.start

    def setUp(self):
        if self._testMethodName.startswith("test_squads_"):
            self.profile_keys="abcde"
        fixture.OrcaTest.setUp(self)
        self.fake.write_text(fixture.FAKE.replace('        if (home/"interrupt").exists():','''        text=params["input"][0]["text"]
        if (home/"fail_once").exists():
            (home/"fail_once").unlink()
            (home/"original").write_text(text)
            turn.update(status="failed",error=dict(codexErrorInfo="usageLimitExceeded"))
            send(method="turn/completed",params=dict(threadId=tid,turn=turn))
            continue
        (home/"settings").write_text(json.dumps([params.get("model"),params.get("effort")]))
        (home/"prompt").write_text(text)
        if "coordenador" in text:
            import time
            while not (home/"review").exists(): time.sleep(.05)
        send(method="item/completed",params=dict(threadId=tid,turnId=turn["id"],
             item=dict(type="agentMessage",text="report-"+home.name)))
        turn.update(status="completed")
        if (home/"interrupt").exists():''').replace('        else: continue\n        send(method="turn/completed"', '        send(method="turn/completed"'))
        cli=self.base/"orca/linux-orca-cli-shim/orca"
        cli.parent.mkdir(parents=True)
        cli.write_text(LAUNCHER)
        cli.chmod(0o700)
        self.opts=self.dir/"orca/team.json"
        self.opts.parent.mkdir()
        self.options()

    def options(self,auto=False,trees=False):
        self.opts.write_text(json.dumps(dict(maximum=4,automatic=auto,worktrees=trees,review=True)))

    def begin(self,prompt,cwd=None,session=None):
        self.session=session or str(uuid.uuid4())
        p=self.agent(delay=0.1)
        thread=self.rpc(p,2,"thread/start",cwd=str(cwd or self.base))["result"]
        tid=thread["thread"]["id"]
        items=[dict(type="text",text=prompt)]
        if prompt.startswith("$multiagent"):
            items.append(dict(type="skill",name="multiagent",path="/example/multiagent/SKILL.md"))
        reply=self.rpc(p,3,"turn/start",threadId=tid,input=items)
        turn=reply["result"]["turn"]["id"]
        self.assertEqual(self.receive(p)["method"],"turn/started")
        return p,tid,turn

    def wait_file(self,path):
        for _ in range(120):
            if path.exists():return path.read_text()
            time.sleep(.05)
        self.fail(str(path))

    def finish(self,p,turn):
        while True:
            msg=self.receive(p)
            if msg.get("method")=="turn/completed":
                self.assertEqual(msg["params"]["turn"]["id"],turn)
                return msg["params"]["turn"]["status"]

    def run_team(self,prompt):
        parent,_,turn=self.begin(prompt)
        jobs=[json.loads(self.wait_file(self.base/f"launch{i}")) for i in range(2)]
        workers=[self.begin(ticket,cwd) for ticket,cwd in jobs]
        for p,_,token in workers:
            self.assertEqual(self.finish(p,token),"completed")
        result=self.wait_file(self.base/"a/prompt")
        for key in ("b","c"):
            self.assertIn("report-"+key,result)
            original=self.base/key/"original"
            self.assertIn("Agente",(original if original.exists() else self.base/key/"prompt").read_text())
        # Completed workers must still own their accounts throughout review.
        self.assertIn("error",self.rpc(self.agent(),2,"thread/start",cwd=str(self.base)))
        (self.base/"a/review").touch()
        self.assertEqual(self.finish(parent,turn),"completed")
        time.sleep(1.2)
        self.assertIn("result",self.rpc(self.agent(),2,"thread/start",cwd=str(self.base)))

    def test_single_prompt(self):
        # The CLI fixture starts both adapters itself. Only the parent receives
        # a user message. Each independent child acknowledges its own ticket.
        runner = """
import subprocess,os,sys,uuid,json,time
from pathlib import Path
base=Path(os.environ["HOME"])
env=dict(os.environ,ORCA_AGENT_SESSION_ID=str(uuid.uuid4()))
p=subprocess.Popen([sys.executable,"-IB","-c",source,"-c","features.plugins=false","app-server"],
                   stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,env=env)
def rpc(i,method,**params):
    print(json.dumps(dict(id=i,method=method,params=params)),file=p.stdin,flush=True)
    return json.loads(p.stdout.readline())["result"]
try:
    rpc(1,"initialize")
    print(json.dumps(dict(method="initialized")),file=p.stdin,flush=True)
    tid=rpc(2,"thread/start",cwd=sys.argv[2])["thread"]["id"]
    rpc(3,"turn/start",threadId=tid,input=[dict(type="text",text=sys.argv[1])])
    for line in p.stdout:
        if json.loads(line).get("method")=="turn/completed": break
    folder=base/"vibegateway-native/orca/teams/local"/sys.argv[1].split()[-2]
    for _ in range(200):
        if not folder.exists(): break
        time.sleep(.05)
finally:
    p.stdin.close()
    p.wait(timeout=5)
"""
        source="__name__='test'\n"+fixture.SOURCE+"\nCLI="+repr(str(self.fake))+"\norca()"
        (self.base/"runner.py").write_text("source="+repr(source)+"\n"+runner)
        (self.base/"a/review").touch()
        p,_,token=self.begin("/multiagent auto Implemente uma API com testes e revisão")
        self.assertEqual(self.finish(p,token),"completed")
        result=(self.base/"a/prompt").read_text()
        self.assertIn("report-b",result)
        self.assertIn("report-c",result)
        self.assertFalse((self.base/"launch2").exists())

    def test_resume_same_account(self):
        (self.base/"b/fail_once").touch()
        self.run_team("multiagent auto implementar API e testes")
        self.assertTrue((self.base/"b/prompt").read_text().startswith("Continue a tarefa"))
        self.assertIn("Agente 1",(self.base/"b/original").read_text())

    def test_each_agent_uses_its_account_preferences(self):
        prefs={}
        for key,effort in zip("abc",("low","high","medium")):
            model="model-"+key
            prefs[key]=dict(model=model,effort=effort)
            entry=dict(slug=model,visibility="list",supported_reasoning_levels=[dict(effort=effort)])
            (self.base/key/"models_cache.json").write_text(json.dumps(dict(models=[entry])))
        (self.dir/"model-preferences.json").write_text(json.dumps(prefs))
        self.run_team("multiagent 2 Criar endpoint || Testar endpoint")
        for key,pref in prefs.items():
            self.assertEqual(json.loads((self.base/key/"settings").read_text()),[pref["model"],pref["effort"]])

    def test_orca_picker_manual(self):
        self.run_team("$multiagent 2 Criar endpoint || Testar endpoint")

    def test_orca_picker_auto(self):
        self.run_team("$multiagent auto Criar API com testes")

    def test_explicit_squads_need_five_accounts(self):
        p,_,turn=self.begin("multiagent auto Crie squads de produto e qualidade")
        self.assertEqual(self.finish(p,turn),"failed")
        self.assertFalse((self.base/"launch0").exists())

    def start_squads(self):
        self.options(auto=True)
        parent,_,turn=self.begin("Crie API, interface, testes e revisão secret. Líder Qualidade crie apenas test_tela.py.")
        jobs=[json.loads(self.wait_file(self.base/f"launch{i}")) for i in range(4)]
        workers=[self.begin(ticket,cwd) for ticket,cwd in jobs]
        return parent,turn,workers

    def test_squads_dependency(self):
        parent,turn,workers=self.start_squads()
        for p,_,token in workers:
            self.assertEqual(self.finish(p,token),"completed")
        summary=self.wait_file(self.base/"a/prompt")
        for name in ("Entrega","Qualidade"):
            self.assertIn(name,summary)
        self.assertNotIn("test-run",summary)
        self.assertIn("O Orca confirmou 6 de 6 tarefas concluídas",summary)
        self.assertIn("Não consulte nem execute comandos do Orca",summary)
        prompts=[(self.base/key/"prompt").read_text() for key in "bcde"]
        self.assertIn("report-c",prompts[0])
        self.assertIn("report-e",prompts[2])
        self.assertIn("Squad Qualidade · Líder",prompts[2])
        self.assertIn("criar ou editar testes",prompts[2])
        self.assertIn("apenas de revisão, não edite arquivos",prompts[2])
        self.assertIn("Líder Qualidade crie apenas test_tela.py",prompts[2])
        self.assertNotIn("sem alterar código",prompts[2])
        self.assertNotIn("report-e",prompts[0])
        self.assertIn("error",self.rpc(self.agent(),2,"thread/start",cwd=str(self.base)))
        tasks=json.loads((self.base/"tasks.json").read_text())
        self.assertEqual(len(tasks),6)
        self.assertTrue(all(v["status"]=="completed" for v in tasks.values()))
        (self.base/"a/review").touch()
        self.assertEqual(self.finish(parent,turn),"completed")

    def test_squads_mismatched_run(self):
        (self.base/"wrong-run").touch()
        parent,turn,workers=self.start_squads()
        for p,_,token in workers:
            self.assertEqual(self.finish(p,token),"completed")
        summary=self.wait_file(self.base/"a/prompt")
        self.assertIn("conferência final dos estados no Orca ficou inconclusiva",summary)
        self.assertNotIn("O Orca confirmou",summary)
        self.assertNotIn("test-run",summary)
        (self.base/"a/review").touch()
        self.assertEqual(self.finish(parent,turn),"completed")

    def test_squads_native_denied(self):
        (self.base/"deny-ready").touch()
        parent,turn,workers=self.start_squads()
        self.assertEqual(self.finish(parent,turn),"failed")
        self.assertFalse(any((self.base/key/"prompt").exists() for key in "abcde"))
        tasks=json.loads((self.base/"tasks.json").read_text())
        self.assertEqual(len(tasks),6)
        self.assertTrue(all(v["status"]=="failed" for v in tasks.values()))

    def test_goal_ticket_delivers_once_and_checks_session(self):
        session=str(uuid.uuid4())
        token=uuid.uuid4().hex
        folder=self.dir/"orca/goals/local/tickets"/token
        folder.mkdir(parents=True)
        (folder/"job").write_text(json.dumps(dict(role="qa",prompt="Conferir casos",session=session,
                                                  expires=time.time()+60)))
        p,_,turn=self.begin("VG-objetivo "+token)
        self.assertEqual(self.finish(p,turn),"failed")
        self.assertFalse((folder/"started").exists())
        p,_,turn=self.begin("VG-objetivo "+token,session=session)
        self.assertEqual(self.finish(p,turn),"completed")
        result=json.loads(self.wait_file(folder/"result"))
        self.assertEqual(result["status"],"completed")
        original=(folder/"started").read_text()
        p,_,turn=self.begin("VG-objetivo "+token,session=session)
        self.assertEqual(self.finish(p,turn),"failed")
        self.assertEqual((folder/"started").read_text(),original)

    def test_manual(self):
        self.run_team("/multiagent 2 backend secret || testes")
        self.assertIn("somente nesta parte: backend secret",(self.base/"b/prompt").read_text())

    def test_automatic_worktrees(self):
        self.options(True,True)
        for args in (["init","-q"],["-c","user.name=test","-c","user.email=test@example.org",
                                     "commit","--allow-empty","-qm","base"]):
            subprocess.run(["git",*args],check=True,cwd=self.base)
        self.run_team("Implemente uma API com testes")

    def test_automatic_falls_back_to_single(self):
        self.options(True)
        (self.base/"c/empty").touch()
        (self.base/"a/review").touch()
        p,_,token=self.begin("Implemente uma API com testes")
        self.assertEqual(self.finish(p,token),"completed")
        self.assertFalse((self.base/"launch0").exists())
        self.assertIn("individualmente",(self.base/"a/prompt").read_text())

    def test_insufficient(self):
        p,_,token=self.begin("/multiagent 3 teste")
        self.assertEqual(self.finish(p,token),"failed")
        self.assertFalse((self.base/"launch0").exists())

    def test_aliased_accounts(self):
        self.fake.write_text(self.fake.read_text().replace("userId=home.name","userId='same'"))
        p,_,token=self.begin("/multiagent 2 teste")
        self.assertEqual(self.finish(p,token),"failed")
        self.assertFalse((self.base/"launch0").exists())

    def test_insufficient_with_two(self):
        (self.base/"c/empty").touch()
        p,_,token=self.begin("/multiagent 2 teste")
        self.assertEqual(self.finish(p,token),"failed")
        self.assertFalse((self.base/"launch0").exists())

    def test_terminal_fallback_rejected(self):
        (self.base/"terminal").touch()
        p,_,token=self.begin("/multiagent auto teste")
        self.assertEqual(self.finish(p,token),"failed")
        self.assertFalse((self.base/"a/prompt").exists())

    def test_cancel(self):
        p,tid,token=self.begin("/multiagent 2 teste")
        self.wait_file(self.base/"launch0")
        self.send(p,dict(id=4,method="turn/interrupt",params=dict(threadId=tid,turnId=token)))
        self.assertEqual(self.finish(p,token),"interrupted")
        self.assertIn("result",self.rpc(self.agent(),2,"thread/start",cwd=str(self.base)))


if __name__=="__main__":
    unittest.main()
