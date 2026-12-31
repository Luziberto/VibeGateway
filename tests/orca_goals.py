"""Local tests for the durable controller without starting Orca."""
import importlib.util
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

spec=importlib.util.spec_from_file_location("goals",Path(__file__).resolve().parents[1]/"native/src/orca_goals.py")
g=importlib.util.module_from_spec(spec)
exec(Path(spec.origin).with_name("orca_plan.py").read_text(),vars(g))
spec.loader.exec_module(g)


class Goals(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.folder=self.root/"workflow"
        self.tickets=self.root/"tickets"
        for name,value in (("BASE",self.root),("TICKETS",self.tickets)):
            mock=patch.object(g,name,value)
            mock.start()
            self.addCleanup(mock.stop)
        g.save(self.folder/"state.json",dict(status="running",root=str(self.root),
               objective="build",memory={},pending={},done=[],history=[],round=1,stage=0,
               sessions=dict(coord="one",worker="two",review="three"),parallel=2,
               timeout=600,deadline=time.time()+120,turns=12,rounds=2))
        self.flow=g.Workflow(self.folder)
        self.s=self.flow.s

    def test_approval_requires_both_conditions(self):
        for result,response,ok in [(True,"APROVADO",True),(True,"CORRIGIR",False),
                                   (False,"APROVADO",False),(True,"NÃO APROVADO",False)]:
            self.s["memory"]=dict(check=dict(ok=result),review=dict(text=response))
            self.assertEqual(g.approved(self.s),ok)

    def test_correction_round_and_limit(self):
        self.s.update(stage=6,done=["review"],memory=dict(check=dict(ok=False),review=dict(text="APROVADO")))
        self.flow.step()
        self.assertEqual((self.s["stage"],self.s["round"]),(0,2))
        self.s.update(stage=6,done=["review"])
        self.flow.step()
        self.assertEqual(self.s["status"],"limit")

    def test_checkpoint_recovery_never_resends_claimed_job(self):
        now=time.time()
        self.s["pending"]["coord"]=dict(time=now-130,token="a",session="one")
        g.save(self.tickets/"a/started",dict(at=now-120))
        self.flow.persist()
        with patch.object(g,"orca",side_effect=AssertionError("duplicate")):
            f=g.Workflow(self.folder)
            f.step()
            self.assertIn("coord",f.s["pending"])
            g.save(self.tickets/"a/result",dict(status="completed",at=now,text="plan"))
            f.step()
            self.assertEqual(f.s["stage"],1)
            self.assertEqual(len(f.s["history"]),1)

    def test_pause_and_intervention(self):
        g.save(self.folder/"pause",True)
        self.flow.step()
        self.assertEqual(self.s["status"],"paused")
        (self.folder/"pause").unlink()
        g.save(self.folder/"note","keep README")
        self.s.update(status="running",turns=0)
        self.flow.step()
        self.assertIn("keep README",g.prompt(self.s,"worker"))
        self.assertEqual(self.s["status"],"limit")

    def test_busy_account_does_not_consume_a_turn(self):
        self.s["pending"]["coord"]=dict(time=time.time(),token="a",session="one")
        g.save(self.tickets/"a/busy",True)
        self.flow.step()
        self.assertFalse(self.s["pending"])
        self.assertFalse(self.s["history"])
        self.assertEqual(self.s["stage"],0)

    def test_recover_running_only(self):
        with patch.object(g,"launch") as launch:
            g.recover()
            launch.assert_called_once_with(self.folder)
            g.save(self.folder/"pause",True)
            g.recover()
            self.assertEqual(launch.call_count,1)

    def test_only_one_account(self):
        self.s.update(stage=1,parallel=1)
        self.s["sessions"].update(research="four",architecture="five")
        with patch.object(g,"orca",return_value=dict(status="accepted",receipt=dict(requestId="r"))):
            self.flow.step()
            self.assertEqual(list(self.s["pending"]),["research"])

    def test_legacy_settings_do_not_pin_workers(self):
        legacy=dict(model="old",effort="medium",rounds=5)
        g.save(g.project_file(self.root,self.root),legacy)
        self.assertEqual(g.policy_for(self.root,self.root),dict(rounds=5))
        self.assertEqual(g.validate(legacy),g.validate(dict(rounds=5)))
        self.s.update(legacy)
        outcome=dict(kind="chat",sessionId=str(g.uuid.uuid4()))
        with patch.object(g,"orca",return_value=dict(outcome=outcome)) as launch:
            self.flow.worker()
            launch.assert_called_once_with("agent","launch","--agent","codex","--surface","chat",
                                           "--worktree","path:"+str(self.root))

    def test_modes_and_manual_override(self):
        p=g.validate({})
        opts=dict(maximum=8,automatic=False)
        self.assertIsNone(g.team_plan("Como funciona a API?",opts,p))
        self.assertIsNone(g.team_plan("Corrija o título",opts,p))
        self.assertFalse(g.team_plan("Implemente API e testes",opts,p)["squads"])
        self.assertTrue(g.team_plan("Implemente API, interface e testes",opts,p)["squads"])
        self.assertTrue(g.team_plan("Monitore continuamente as falhas",opts,p)["goal"])
        self.assertFalse(g.team_plan("/multiagent 2 API e testes",opts,dict(p,strategy="bots"))["squads"])
        self.assertIsNone(g.team_plan("Monitore continuamente as falhas",opts))

    def test_project_policy_and_memory_isolation(self):
        owner=g.validate(dict(check=["/bin/true"]))
        g.save(g.project_file(self.root,self.root),owner)
        self.assertIsNone(g.policy_for(self.root,self.root/"other"))
        self.s.update(status="completed",memory=dict(summary=dict(text="last decision")))
        self.flow.persist()
        path=g.create_goal(self.root,"exercise",owner,"panel")
        self.assertEqual(g.read(path/"state.json")["memory"]["previous"]["text"],"last decision")
        other=g.create_goal(self.root/"other","exercise",owner,"start")
        self.assertFalse(g.read(other/"state.json")["memory"])
        self.assertEqual(len(g.dashboard(self.root/"other")["goals"]),1)

    def test_validation_and_discovery(self):
        for invalid in (dict(cycles=2),dict(check="sh"),dict(names=dict(qa="test")),dict(turns=-1),dict(parallel=True)):
            with self.assertRaises(ValueError):
                g.validate(invalid)
        with self.assertRaises(ValueError):
            g.create_goal(self.root,"--check echo untrusted",{},"from-chat")
        with patch.object(g,"orca",return_value=dict(bots=[dict(name=n,agent="codex",paused=False)
              for n in ("VG Coordenação","VG Revisão","unrelated")])):
            self.assertEqual(set(g.discover()),{"coord","review"})

    def test_recurrence_budget(self):
        self.s.update(stage=7,cycle=1,cycles=2,interval=1,done=["summary"],memory=dict(summary=dict(text="ok")))
        self.flow.step()
        self.assertEqual(self.s["cycle"],2)
        self.assertGreater(self.s["next_at"],time.time())
        with patch.object(self.flow,"submit") as submit:
            self.flow.step()
            submit.assert_not_called()
        self.s["deadline"]=0
        self.flow.step()
        self.assertEqual(self.s["status"],"limit")

if __name__=="__main__":
    unittest.main()
