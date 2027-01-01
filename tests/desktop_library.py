"""Offline regression tests for the embedded Desktop transport."""
import contextlib
import io
import os
from unittest.mock import patch
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid

src = Path(__file__).resolve().parents[1]/"native/src"
module = {"__name__": "bridge"}
exec((src/"library.py").read_text() + "\n" + (src/"failover.py").read_text() + "\n" + (src/"quota_wait.py").read_text() + "\n" + (src/"desktop.py").read_text(), module)


class DesktopTest(unittest.TestCase):
    def client_scan(self,usage):
        client=self.bridge.client
        job=client.scan()
        calls=[]
        result=None
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            while True:
                try:
                    key,method,_=job.send(result)
                except StopIteration:
                    break
                if method=="account/read":
                    result=dict(account=dict(type="chatgpt",email=key+"@test",planType="plus"))
                else:
                    calls.append(key)
                    used=usage[key]
                    result=dict(rateLimits=dict(primary=dict(usedPercent=used)),ordinaryUsageAllowed=used<100) if used is not None else None
        return calls,[json.loads(line)["method"] for line in out.getvalue().splitlines()]

    def test_client_priority_and_recovery(self):
        c=self.bridge.client
        notices=["account/updated","account/rateLimits/updated"]
        self.assertEqual(self.client_scan(dict(a=1,b=2)),(["b"],notices))
        self.assertEqual((c.key,self.bridge.primary),("b","a"))
        self.assertEqual(self.client_scan(dict(a=1,b=100)),(["b","a"],notices))
        self.assertEqual(self.client_scan(dict(a=1,b=1)),(["a"],[]))
        self.assertEqual(self.client_scan(dict(a=100,b=100)),(["a","b"],notices[1:]))
        self.assertEqual(c.state,"waiting")
        self.assertEqual(self.client_scan(dict(a=100,b=1)),(["a","b"],notices))
        self.assertEqual((c.state,c.key),("ready","b"))
        self.assertEqual(self.client_scan(dict(a=1,b=None)),(["b"],[]))
        self.assertEqual(c.key,"b")

    def test_draft_guard_retries_before_notifying(self):
        c=self.bridge.client
        self.client_scan(dict(a=100,b=100))
        c.track("thread/resume","achat")
        c.protect_draft=lambda:False
        self.assertEqual(self.client_scan(dict(a=100,b=1))[1],[])
        self.assertEqual((c.key,c.draft_blocked,c.restore_at),("a",True,None))
        c.protect_draft=lambda:True
        self.assertEqual(self.client_scan(dict(a=100,b=1))[1],["account/updated","account/rateLimits/updated"])
        self.assertEqual((c.key,c.draft_blocked),("b",False))

    def test_client_does_not_switch_during_turn(self):
        c=self.bridge.client
        self.bridge.quota.busy.add("achat")
        self.assertEqual(self.client_scan(dict(a=1,b=2)),(["b"],[]))
        self.assertEqual(c.key,"a")
        self.bridge.quota.busy.clear()
        self.client_scan(dict(a=1,b=2))
        c.track("thread/resume","achat")
        c.ephemeral.add("suggestion")
        c.track("turn/start","suggestion")
        c.track("thread/unsubscribe","suggestion")
        self.assertEqual(c.focus,"achat")
        c.receive("b",dict(method="account/rateLimits/updated",params=dict(rateLimits=dict(primary=dict(usedPercent=100)))))
        self.assertEqual(c.next_poll,0)
        self.client_scan(dict(a=1,b=100))
        self.assertIsNotNone(c.restore_at)
        c.track("thread/resume","bchat")
        self.assertIsNone(c.restore_at)

    def setUp(self):
        self.enterContext(patch.dict(os.environ, VIBEGATEWAY_EDITOR="", VIBEGATEWAY_ROUTES=""))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = module["CONFIG"] = module["DATA"] = Path(tmp.name)
        module["INDEX"] = root/"library.json"
        profiles = []
        for k in ("a", "b"):
            home = root/k
            profiles.append((k,k,home))
            (home/"sessions").mkdir(parents=True)
            with contextlib.closing(sqlite3.connect(home/"state_5.sqlite")) as db:
                db.executescript("""
                    create table projects(id,name,position,metadata,created_at_ms,updated_at_ms);
                    create table project_roots(project_id,path);
                    create table thread_attachments(thread_id);
                    create table threads(id,name,title,first_user_message,rollout_path,updated_at,
                    archived,project_id,cwd,created_at,thread_source,source,updated_at_ms,
                    model_provider,cli_version,originator,history_mode,recency_at,thread_section_id,
                    section_position,attached_thread_parent_id,model,reasoning_effort);
                """)
                db.execute("insert into projects values(?, 'One', 0, '{}', 1, 1)",(k,))
                db.execute("insert into project_roots values(?,?)",(k,"/work/"+k))
                for suffix in ("chat","archived","internal","backup"):
                    tid = k + suffix
                    dest = home/"sessions"/(tid+".jsonl")
                    target = dest
                    if suffix == "backup":
                        target = root/"vibegateway-native/backups/chats-1"/k/"sessions"/dest.name
                        target.parent.mkdir(parents=True)
                    target.write_text(json.dumps(dict(type="session_meta",payload=dict(id=tid)))+"\n")
                    db.execute("""insert into threads values(?,?,'','',?,1,?,?,?,1,?,'vscode',1000,
                        'openai','1','codex','paginated',1,null,null,null,null,null)""",
                        (tid,tid,str(dest),suffix=="archived",k,"/work/"+k,
                         "subagent" if suffix=="internal" else "user"))
                db.commit()
        module["INDEX"].write_text(json.dumps(dict(accounts=[dict(id=k) for k in ("a","b")])))
        self.bridge = module["Desktop"](profiles,"a")
        self.cat = self.bridge.catalog

    def tearDown(self):
        if self.bridge.agent_file:
            self.bridge.agent_file.close()

    def test_sidebar_links_only(self):
        sync = module["prepare_sidebar"]
        for key, home in self.cat.homes.items():
            cat = module["Catalog"](self.bridge.profiles, key)
            state = home/"state_5.sqlite"
            original = state.read_bytes()
            with contextlib.closing(sqlite3.connect(home/".codex-global-state.sqlite")) as db:
                db.execute("create table settings(scope,key,value,primary key(scope,key))")
                db.executemany("insert into settings values(?,?,?)", [
                    ("global","project-order",'["remote"]'),
                    ("owner","unified-sidebar-project-order-v1",'["codex:project:remote"]'),
                    ("global","thread-project-assignments",'{"external":{"projectKind":"remote","projectId":"remote"}}')])
                db.commit()
                def snapshot():
                    return {name:json.loads(value) for name,value in db.execute("select key,value from settings")}
                sync(home, cat)
                data = snapshot()
                sync(home, cat)
                self.assertEqual(snapshot(), data)
                self.assertEqual(len(data["local-projects"]), 1)
                legacy = next(iter(data["local-projects"]))
                self.assertEqual(data["project-order"], ["remote",legacy])
                self.assertEqual(data["unified-sidebar-project-order-v1"],
                                 ["codex:project:remote","codex:project:"+legacy])
                self.assertEqual(data["app-server-project-id-by-legacy-project-id-by-host"]["local:"+str(home)][legacy],key)
                assignments = data["thread-project-assignments"]
                self.assertEqual(assignments.pop("external")["projectKind"],"remote")
                self.assertEqual(set(assignments),set(cat.rows))
                self.assertTrue(all(a["projectId"]==legacy for a in assignments.values()))
                self.assertEqual(state.read_bytes(),original)
                cat.projects.clear()
                cat.rows.clear()
                sync(home,cat)
                self.assertEqual(snapshot()["project-order"],["remote"])
                self.assertEqual(set(snapshot()["thread-project-assignments"]),{"external"})

    def test_restart_saved_turn(self):
        tid=str(uuid.uuid4())
        q=self.bridge.quota
        q.startup()
        q.options[tid]=dict(cwd="/work/a",config={"secret":"never save"})
        q.anchors[tid]="last"
        msg=dict(id=7,method="turn/start",params=dict(threadId=tid,input=[dict(type="text",text="continue")],toolOutput="private"))
        q.advance(q.pause("a",msg))
        path=q.directory/(tid+".json")
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        self.assertNotIn("private",path.read_text())
        self.assertNotIn("never save",path.read_text())
        with contextlib.redirect_stdout(io.StringIO()):
            self.bridge.outgoing(dict(id=3,method="thread/unsubscribe",params=dict(threadId=tid)))
        self.assertTrue(path.exists())
        contender=module["Desktop"](self.bridge.profiles,"a")
        contender.quota.startup()
        self.assertFalse(contender.quota.paused)
        self.bridge.close()
        b=module["Desktop"](self.bridge.profiles,"b")
        self.addCleanup(b.close)
        q=b.quota
        streams={k:io.StringIO() for k in ("a","b")}
        b.server=streams.__getitem__
        q.startup()
        self.assertIn(tid,q.paused)
        q.expire()
        def reply(method, result):
            (key,rid),=q.waiting
            self.assertEqual(json.loads(streams[key].getvalue().splitlines()[-1])["method"],method)
            b.incoming(key,dict(id=rid,result=result))
        reply("thread/read",dict(thread=dict(id=tid,path="/path")))
        reply("thread/turns/list",dict(data=[dict(id="last")]))
        reply("thread/resume",dict(thread=dict(id=tid)))
        reply("account/rateLimits/read",dict(rateLimits=dict(primary=dict(usedPercent=100))))
        reply("account/rateLimits/read",dict(rateLimits=dict(primary=dict(usedPercent=100))))
        self.assertIn(tid,q.paused)
        self.assertTrue(path.exists())
        _,source,retry=q.paused[tid]
        q.paused[tid]=(0,source,retry)
        q.expire()
        reply("account/rateLimits/read",dict(rateLimits=dict(primary=dict(usedPercent=10))))
        sent=json.loads(streams["a"].getvalue().splitlines()[-1])
        self.assertEqual(sent["params"]["input"],msg["params"]["input"])
        self.assertNotEqual(sent["id"],7)
        self.assertTrue(path.exists())
        b.incoming("a",dict(id=sent["id"],result=dict(turn=dict(id="new"))))
        self.assertFalse(path.exists() or q.locks or q.paused or b.requests)
        q.expire()
        self.assertEqual(streams["a"].getvalue().count('"turn/start"'),1)

    def test_wait_cancel_stale_and_ephemeral(self):
        for case in ("stop","archive","stale","ephemeral"):
            tid=str(uuid.uuid4())
            b=module["Desktop"](self.bridge.profiles,"a")
            q=b.quota
            q.startup()
            if case=="ephemeral":
                b.client.ephemeral.add(tid)
            q.anchors[tid]="first"
            q.advance(q.pause("a",dict(id=1,params=dict(threadId=tid,input=[]))))
            path=q.directory/(tid+".json")
            b.close()
            if case=="ephemeral":
                self.assertFalse(path.exists())
                continue
            b=module["Desktop"](self.bridge.profiles,"a")
            b.server=lambda key:io.StringIO()
            q=b.quota
            q.startup()
            self.assertIn(tid,q.paused)
            with contextlib.redirect_stdout(io.StringIO()):
                if case=="stale":
                    q.expire()
                    for result in (dict(thread=dict(id=tid)),dict(data=[dict(id="changed")])):
                        (key,rid),=q.waiting
                        q.observe(key,dict(id=rid,result=result))
                else:
                    method="thread/archive" if case=="archive" else "turn/interrupt"
                    b.outgoing(dict(method=method,id=8,params=dict(threadId=tid)))
            self.assertFalse(path.exists() or q.locks or q.paused or q.pending)
            b.close()

    def test_pages(self):
        self.assertEqual(len(self.cat.projects),1)
        self.assertEqual(len(self.cat.listing("project/read",dict(projectId="a"))["project"]["roots"]),2)
        params = dict(projectId="a",limit=2)
        first = self.cat.listing("thread/list",params)
        second = self.cat.listing("thread/list",dict(params,cursor=first["nextCursor"]))
        self.assertIsNone(second["nextCursor"])
        self.assertEqual({r["id"] for r in first["data"]+second["data"]},
                         {"achat","bchat","abackup","bbackup"})
        self.assertEqual(len(self.cat.listing("thread/list",dict(archived=True))["data"]),2)

    def test_restore_without_overwrite(self):
        dest = Path(self.cat.rows["bbackup"]["rollout_path"])
        self.assertFalse(dest.exists())
        self.cat.restore("bbackup")
        self.assertEqual(json.loads(dest.read_text())["payload"]["id"],"bbackup")
        dest.write_text("new")
        self.cat.restore("bbackup")
        self.assertEqual(dest.read_text(),"new")

    def test_weekly_rotation_and_preferences(self):
        quota = self.bridge.quota
        keys = list("abcdef")
        self.cat.homes.update({k:self.cat.homes["a"] for k in keys[2:]})
        weekly = dict(windowDurationMins=10080, usedPercent=20)
        module["INDEX"].write_text(json.dumps(dict(accounts=[dict(id=k,limits=[weekly]) for k in keys])))
        self.bridge.server = lambda key: io.StringIO()
        sequence = []
        for i in range(12):
            checks = quota.candidates("unassigned")
            key = next(checks)[0]
            self.assertEqual(checks.send(dict(rateLimits=dict(secondary=weekly))), (key,None,None))
            quota.forward(key,dict(id=i,method="turn/start",params=dict(threadId="achat")))
            sequence.append(key)
        self.assertEqual(sequence, keys*2)
        policy = module["INDEX"].with_name("failover.json")
        policy.write_text(json.dumps({"*":["f","d"],"project:Auto":[]}))
        checks = quota.candidates("unassigned")
        self.assertEqual(next(checks)[0],"f")
        self.assertEqual(checks.send(dict(rateLimits=dict(primary=dict(usedPercent=100))))[0],"d")
        self.assertEqual(next(quota.candidates("project:Auto"))[0],"a")

    def test_live_balance_can_change_weekly_leader(self):
        def week(used):
            return dict(windowDurationMins=10080, usedPercent=used)
        rows = [dict(id="a",limits=[week(35)]),dict(id="b",limits=[week(5)])]
        module["INDEX"].write_text(json.dumps(dict(accounts=rows)))
        checks = self.bridge.quota.candidates("unassigned")
        self.assertEqual(next(checks)[0],"b")
        self.assertEqual(checks.send(dict(rateLimits=dict(primary=week(60))))[0],"a")
        self.assertEqual(checks.send(dict(rateLimits=dict(secondary=week(35)))),("a",None,None))
        self.assertEqual(next(self.bridge.quota.candidates("unassigned"))[0],"a")

    def test_routing(self):
        b = self.bridge
        streams = {k:io.StringIO() for k in ("a","b")}
        b.server = streams.__getitem__
        b.outgoing(dict(id=1,method="thread/resume",params=dict(threadId="bchat")))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            b.incoming("b",dict(id=1,result=dict(thread=dict(id="bchat",projectId="b"))))
        self.assertEqual(json.loads(out.getvalue())["result"]["thread"]["projectId"],"a")
        (module["INDEX"].parent/"failover.json").write_text(json.dumps({"*":["b","a"]}))
        b.outgoing(dict(id=2,method="turn/start",params=dict(threadId="bchat")))
        probe = json.loads(streams["b"].getvalue().splitlines()[-1])
        b.incoming("b",dict(id=probe["id"],result=dict(rateLimits=dict(primary=dict(usedPercent=50)))))
        self.assertEqual([json.loads(line)["method"] for line in streams["b"].getvalue().splitlines()],
                         ["thread/resume","account/rateLimits/read","turn/start"])
        self.assertFalse(streams["a"].getvalue())
        b.outgoing(dict(id=3,method="thread/list",params=dict(currentAccountOnly=True)))
        self.assertEqual(json.loads(streams["a"].getvalue())["id"],3)


    def test_dashboard_observes_accepted_routes_only(self):
        from types import SimpleNamespace
        b = self.bridge
        b.route_dir = module["INDEX"].parent
        b.children["a"] = SimpleNamespace(pid=123, stdin=io.StringIO())
        b.children["b"] = SimpleNamespace(pid=124, stdin=io.StringIO())
        b.identify("a")
        request = json.loads(b.children["a"].stdin.getvalue())
        self.assertEqual(request["method"], "account/read")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            for k in ("a", "b"):
                b.incoming(k, dict(id=request["id"],result=dict(account=dict(email=k+"@example.org"))))
            b.incoming("b", dict(method="account/rateLimits/updated",params=dict(rateLimits=dict(
                primary=dict(usedPercent=42,windowDurationMins=300)))))
        self.assertEqual(output.getvalue(), "")
        file = b.route_dir/"routes.json"
        self.assertEqual(json.loads(file.read_text())["projects"], {})
        b.quota.forward("b", dict(id=9,method="turn/start",params=dict(threadId="achat",input=["secret"])))
        b.quota.observe("b",dict(id=9,result=dict(turn=dict(id="turn"))))
        data = json.loads(file.read_text())
        self.assertEqual(data["pid"], 123)
        self.assertEqual(data["identities"][data["client"]],"a@example.org")
        self.assertEqual(data["projects"]["project:One"]["email"],"b@example.org")
        self.assertEqual(data["usage"]["b"]["limits"][0]["usedPercent"],42)
        self.assertNotIn("secret",file.read_text())
        self.assertNotIn("achat",file.read_text())
        self.assertEqual(data["servers"],["b"])
        agents=module["DATA"]/"vibegateway-native"/"active"/(str(os.getpid())+".json")
        current=json.loads(agents.read_text())[0]
        self.assertEqual((current["client"],current["account"],current["session"]),("Codex Desktop","b","achat"))
        self.assertNotIn("secret",agents.read_text())
        with contextlib.redirect_stdout(io.StringIO()):
            b.incoming("b",dict(method="turn/completed",params=dict(threadId="achat",turn=dict(id="turn",status="completed"))))
        self.assertFalse(agents.exists())
        idle=json.loads(file.read_text())
        self.assertEqual(idle["servers"],[])
        self.assertEqual(idle["projects"],data["projects"])

    def test_refresh_does_not_reindex_or_reuse_another_identity(self):
        from unittest.mock import patch
        index=module["INDEX"]
        old=dict(name="old",workspaceId="w",limits=[dict(usedPercent=73)],at=100)
        index.write_text(json.dumps(dict(accounts=[dict(id=k,**old) for k in ("a","b")],projects=["keep"])))
        def account(source):
            return dict(id=source[0],name="old" if source[0]=="a" else "new",connected=True,workspaceId="w",limits=[])
        with patch.dict(module,account=account,sources=lambda:[(k,k,index.parent) for k in ("a","b")]):
            module["refresh_quotas"]()
        result=json.loads(index.read_text())
        self.assertEqual(result["projects"],["keep"])
        self.assertEqual(result["accounts"][0]["limits"],old["limits"])
        self.assertTrue(result["accounts"][0]["stale"])
        self.assertEqual(result["accounts"][1]["limits"],[])

    def test_policy(self):
        order=module["priority"]
        ids=["a","b","c"]
        self.assertEqual(order("project:One",ids,{"*":["c","a"]}),["c","a","b"])
        self.assertEqual(order("project:One",ids,{"prefer:project:One":["b"],"*":["c"]}),["b","c","a"])
        self.assertEqual(order("project:One",ids,{"workspace:project:One":["old"],"project:One":[]}),ids)

    def test_recovered_quota_beats_current_balance(self):
        q=self.bridge.quota
        calls=[]
        q.forward=lambda key,msg: calls.append(key)
        req=dict(id=1,params=dict(threadId="bchat"))
        for usage in [100,0]:
            job=q.route("b",req)
            self.assertEqual(next(job)[:2],("a","account/rateLimits/read"))
            step=job.send(dict(rateLimits=dict(primary=dict(usedPercent=usage))))
            if usage==100:
                self.assertEqual(step[:2],("b","account/rateLimits/read"))
                with self.assertRaises(StopIteration):
                    job.send(dict(rateLimits=dict(primary=dict(usedPercent=15))))
                self.assertEqual(calls,["b"])
            else:
                self.assertEqual(step[:2],("b","thread/read"))
                job.close()

    def test_duplicate_key_requires_both_user_and_workspace(self):
        def key(user,space):
            return module["quota_identity"](dict(userId=user,workspaceRouting=dict(chatgptAccountId=space)))
        self.assertEqual(key("u","p"),key("u","p"))
        self.assertNotEqual(key("u","p"),key("u","b"))
        self.assertNotEqual(key("u","b"),key("v","b"))
        self.assertIsNone(key("u",None))

    def test_limits(self):
        state = module["quota_state"]
        self.assertEqual(state(None), "unknown")
        self.assertEqual(state(dict(rateLimits=dict(primary=dict(usedPercent=4),secondary=dict(usedPercent=100)))), "empty")
        self.assertEqual(state(dict(rateLimits=dict(rateLimitReachedType="workspace_member_credits_depleted"))), "empty")
        self.assertEqual(state(dict(rateLimits=dict(primary=dict(usedPercent=98)))), "available")
        self.assertFalse(module["quota_error"](dict(message="429", codexErrorInfo="rateLimitExceeded")))
        self.assertTrue(module["quota_error"](dict(data=dict(codexErrorInfo="usageLimitExceeded"))))
        self.assertTrue(module["quota_error"](dict(data=dict(rateLimitReachedType="workspace_member_credits_depleted"))))
        self.assertFalse(module["quota_error"](dict(message="workspace unavailable")))

    def set_preferences(self, key, **values):
        home = self.cat.homes[key]
        models = [dict(slug=name,visibility="list",supported_reasoning_levels=[dict(effort=e) for e in levels],
                       service_tiers=tiers) for name,levels,tiers in [
                       ("base",["low","high","ultra"],[dict(id="priority",name="Fast")]),
                       ("small",["low","high"],[])]]
        (home/"models_cache.json").write_text(json.dumps(dict(models=models)))
        with patch.dict(module, sources=lambda:self.bridge.profiles):
            return module["model_preferences"](dict(id=key,values=values))

    def test_preferences_and_retry(self):
        self.set_preferences("a",model="small",effort="low",speed="standard")
        self.set_preferences("b",effort="high")
        with self.assertRaises(ValueError):
            self.set_preferences("a",model="small",speed="priority")
        streams={k:io.StringIO() for k in "ab"}
        self.bridge.server=streams.__getitem__
        settings=dict(model="base",reasoning_effort="ultra",developer_instructions="preserve")
        params=dict(threadId="achat",serviceTier="priority",serviceTierForTurn="priority",collaborationMode=dict(mode="plan",settings=settings))
        req=dict(id=77,method="turn/start",params=params)
        q=self.bridge.quota
        q.forward("a",req)
        first=json.loads(streams["a"].getvalue())["params"]
        self.assertEqual(first["collaborationMode"]["settings"],dict(settings,model="small",reasoning_effort="low"))
        self.assertEqual(first["serviceTierForTurn"],"default")
        self.assertEqual(first["serviceTier"],"priority")
        self.assertEqual(settings["model"],"base")
        q.forward("b",q.pending["a",77][0],retried=True,moved=True)
        second=json.loads(streams["b"].getvalue())["params"]
        self.assertEqual(second["collaborationMode"]["settings"],dict(settings,reasoning_effort="high"))
        self.assertEqual(second["serviceTier"],"priority")

    def test_preferences_reset(self):
        self.set_preferences("a",model="small")
        q=self.bridge.quota
        output=io.StringIO()
        self.bridge.server=lambda _:output
        q.forward("a",dict(id=1,params=dict(threadId="achat",model="base",effort="ultra",serviceTier="priority")))
        first=json.loads(output.getvalue())["params"]
        self.assertEqual((first["model"],first["effort"],first["serviceTierForTurn"]),("small","high","default"))
        q.observe("a",dict(id=1,result=dict(turn=dict(id="t"))))
        self.set_preferences("a")
        q.forward("a",dict(id=2,params=dict(threadId="achat")))
        second=json.loads(output.getvalue().splitlines()[-1])["params"]
        self.assertEqual((second["model"],second["effort"],second.get("serviceTierForTurn")),("base","ultra",None))

    def replacement(self, tid):
        folder = self.cat.homes["a"] / "sessions"
        base = folder / f"rollout-original-{tid}.jsonl"
        header = dict(type="session_meta", payload=dict(id=tid, history_mode="paginated"))
        prefix = json.dumps(header).encode() + b'\n{"text":"first"}\n'
        base.write_bytes(prefix + b'{"text":"discarded"}\n')
        header["payload"]["history_base"] = dict(thread_id=tid, end_byte_offset=len(prefix),
                                                 end_ordinal_exclusive=2)
        segment = folder / f"rollout-edited-{tid}_{uuid.uuid4()}.jsonl"
        tail = b'{"text":"replacement"}\n'
        segment.write_bytes(json.dumps(header).encode() + b"\n" + tail)
        return base, segment, prefix + tail

    def test_replacement_validation(self):
        tid = str(uuid.uuid4())
        a, b = (self.cat.homes[k] for k in ("a", "b"))
        base, segment, _ = self.replacement(tid)
        header, tail = segment.read_bytes().split(b"\n", 1)
        for change in (dict(end_byte_offset=1), dict(end_ordinal_exclusive=3),
                       dict(thread_id=str(uuid.uuid4())), dict(thread_id=segment.stem.split("_")[-1])):
            with self.subTest(change=change):
                meta = json.loads(header)
                meta["payload"]["history_base"].update(change)
                segment.write_bytes(json.dumps(meta).encode() + b"\n" + tail)
                with self.assertRaises(ValueError):
                    module["stage_history"](a, b, segment, tid)
        segment.write_bytes(header + b"\n" + tail)
        original = base.read_bytes()
        base.write_bytes(original.replace(tid.encode(), str(uuid.uuid4()).encode()))
        with self.assertRaises(ValueError):
            module["stage_history"](a, b, segment, tid)
        base.write_bytes(original)
        invalid = segment.rename(segment.with_name(f"rollout-{tid}_bad.jsonl"))
        with self.assertRaises(ValueError):
            module["stage_history"](a, b, invalid, tid)
        self.assertFalse(list((b / "sessions").glob("rollout-*")))

    def test_replacement_keeps_divergent_destination(self):
        tid = str(uuid.uuid4())
        a, b = (self.cat.homes[k] for k in ("a", "b"))
        base, segment, _ = self.replacement(tid)
        target = b / "sessions" / base.name
        original = base.read_bytes()
        target.write_bytes(original)
        with contextlib.closing(sqlite3.connect(b/"state_5.sqlite")) as db:
            db.execute("insert into threads(id,rollout_path,archived) values(?,?,0)", (tid,str(target)))
            db.commit()
        with self.assertRaises(FileExistsError):
            module["stage_history"](a, b, segment, tid)
        self.assertEqual(target.read_bytes(), original)
        self.assertFalse((target.parent / segment.name).exists())

    def test_replacement_chain(self):
        tid = str(uuid.uuid4())
        a, b = (self.cat.homes[k] for k in ("a", "b"))
        base, segment, expected = self.replacement(tid)
        header = json.loads(segment.read_bytes().splitlines()[0])
        header["payload"]["history_base"] = dict(thread_id=segment.stem.split("_")[-1],
                                                 end_byte_offset=segment.stat().st_size,
                                                 end_ordinal_exclusive=4)
        last = segment.with_name(f"rollout-next-{tid}_{uuid.uuid4()}.jsonl")
        last.write_bytes(json.dumps(header).encode() + b'\n{"text":"last"}\n')
        dest = module["stage_history"](a, b, last, tid)
        self.assertEqual(dest.read_bytes(), expected + b'{"text":"last"}\n')
        self.assertIn(b"discarded", base.read_bytes())

    def test_transfer(self):
        self.set_preferences("b", model="base",speed="priority")
        tid = str(uuid.uuid4())
        _, src, expected = self.replacement(tid)
        b = self.bridge
        streams = {k:io.StringIO() for k in ("a","b")}
        b.server = streams.__getitem__
        b.live[tid] = "a"
        b.outgoing(dict(id=1,method="turn/start",params=dict(threadId=tid,input=["test"])))
        def answer(k,method,result):
            req = json.loads(streams[k].getvalue().splitlines()[-1])
            self.assertEqual(req["method"],method)
            b.incoming(k,dict(id=req["id"],result=result))
        answer("a","account/rateLimits/read",dict(rateLimits=dict(primary=dict(usedPercent=100))))
        answer("b","account/rateLimits/read",dict(rateLimits=dict(primary=dict(usedPercent=5))))
        answer("a","thread/read",dict(thread=dict(id=tid,path=str(src),cwd="/work/a")))
        answer("b","account/read",dict(userId="u2",account=dict(type="chatgpt")))
        answer("a","thread/unsubscribe",dict(status="unsubscribed"))
        dest = self.cat.homes["b"]/"sessions"/src.name
        self.assertEqual(dest.read_bytes(),expected)
        answer("b","thread/resume",dict(thread=dict(id=tid,path=str(dest))))
        self.assertEqual(b.live[tid],"b")
        actual=json.loads(streams["b"].getvalue().splitlines()[-1])["params"]
        self.assertEqual((actual["model"],actual["serviceTierForTurn"]),("base","priority"))
        self.assertNotIn("turn/start",streams["a"].getvalue())
        self.assertEqual(streams["b"].getvalue().count("turn/start"),1)
        with self.assertRaises(FileExistsError):
            module["stage_history"](self.cat.homes["a"],self.cat.homes["b"],src,tid)

    def test_project_preference(self):
        path = module["INDEX"].parent/"failover.json"
        path.write_text(json.dumps({"prefer:project:One":["b"],"project:One":["b"]}))
        b = self.bridge
        streams = {k:io.StringIO() for k in ("a","b")}
        b.server = streams.__getitem__
        b.outgoing(dict(id=7,method="thread/start",params=dict(projectId="a",cwd="/work/a")))
        check = json.loads(streams["b"].getvalue())
        self.assertEqual(check["method"],"account/rateLimits/read")
        b.incoming("b",dict(id=check["id"],result=dict(rateLimits=dict(primary=dict(usedPercent=21)))))
        start = json.loads(streams["b"].getvalue().splitlines()[-1])
        self.assertEqual(start["method"],"thread/start")
        self.assertEqual(start["params"]["projectId"],"b")
        self.assertFalse(streams["a"].getvalue())

    def test_no_destination_and_no_history_transfer(self):
        streams={k:io.StringIO() for k in ("a","b")}
        self.bridge.server=streams.__getitem__
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.bridge.outgoing(dict(id=44,method="turn/start",params=dict(threadId="achat",input=["do not send"])))
            for key in ("a","b"):
                req=json.loads(streams[key].getvalue())
                self.bridge.incoming(key,dict(id=req["id"],result=dict(rateLimits=dict(primary=dict(usedPercent=100)))))
        self.assertFalse(out.getvalue())
        q=self.bridge.quota
        self.assertFalse(q.busy)
        self.assertIn("achat",q.paused)
        with contextlib.redirect_stdout(io.StringIO()) as cancelled:
            self.bridge.outgoing(dict(id=45,method="turn/interrupt",params=dict(threadId="achat")))
        events=list(map(json.loads,cancelled.getvalue().splitlines()))
        self.assertEqual([e["id"] for e in events],[44,45])
        self.assertIn("error",events[0])
        self.assertFalse(q.paused or q.delays)
        self.assertNotIn("do not send",streams["a"].getvalue()+streams["b"].getvalue())

    def route_with_conflict(self, destination):
        tid = str(uuid.uuid4())
        base, src, expected = self.replacement(tid)
        homes = self.cat.homes
        conflict = homes["b"]/"sessions"/base.name
        conflict.write_bytes(base.read_bytes())
        with contextlib.closing(sqlite3.connect(homes["b"]/"state_5.sqlite")) as db:
            db.execute("insert into threads(id,rollout_path,archived) values(?,?,0)", (tid,str(conflict)))
            db.commit()
        original = {p:p.read_bytes() for p in (base,src,conflict)}
        if destination == "c":
            homes["c"] = homes["a"].parent/"c"
            (homes["c"]/"sessions").mkdir(parents=True)
            with contextlib.closing(sqlite3.connect(homes["c"]/"state_5.sqlite")) as db:
                db.execute("create table threads(id,rollout_path,archived)")
        module["INDEX"].with_name("failover.json").write_text(json.dumps({"*":["b","c","a"]}))
        bridge = self.bridge
        bridge.live[tid] = "a"
        streams = {k:io.StringIO() for k in homes}
        bridge.server = streams.__getitem__
        msg = dict(id=54,method="turn/start",params=dict(threadId=tid,input=["original"]))
        job = bridge.quota.route("a",msg,forced=destination!="a")
        calls = []
        result = None
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            while True:
                try:
                    key,method,params = job.send(result)
                except StopIteration:
                    break
                calls.append((key,method))
                if method=="account/rateLimits/read":
                    result = dict(rateLimits=dict(primary=dict(usedPercent=10)))
                elif method=="thread/read":
                    result = dict(thread=dict(id=tid,path=str(src)))
                elif method=="account/read":
                    result = dict(userId=key,account=dict(type="chatgpt"))
                elif method=="thread/unsubscribe":
                    result = dict(status="unsubscribed")
                elif method=="thread/resume":
                    self.assertEqual(key,destination or "a")
                    result = dict(thread=dict(id=tid,path=params.get("path",str(src))))
                else:
                    self.fail(method)
        self.assertEqual(calls.count(("a","thread/unsubscribe")),1)
        self.assertIn(("b","account/read"),calls)
        self.assertEqual([k for k,m in calls if m=="thread/resume"],[destination or "a"])
        self.assertEqual(bridge.live[tid],destination or "a")
        for path,content in original.items():
            self.assertEqual(path.read_bytes(),content)
        if destination == "c":
            self.assertEqual((homes["c"]/"sessions"/src.name).read_bytes(),expected)
        else:
            self.assertNotIn(("a",tid),bridge.quota.departed)
        sends = [(k,json.loads(line)["method"]) for k,f in streams.items() for line in f.getvalue().splitlines()]
        self.assertEqual(sends,[(destination,"turn/start")] if destination else [])
        if destination:
            self.assertEqual(output.getvalue(),"")
        else:
            self.assertIn("histórico compatível",json.loads(output.getvalue())["error"]["message"])

    def test_skip_divergent_history_during_quota_recovery(self):
        self.route_with_conflict("c")

    def test_restore_source_when_no_history_matches(self):
        self.route_with_conflict(None)

    def test_resume_source_before_sending_after_conflict(self):
        self.route_with_conflict("a")

    def test_unconfirmed_resume_never_probes_another_destination(self):
        tid = str(uuid.uuid4())
        _, src, _ = self.replacement(tid)
        q = self.bridge.quota
        self.bridge.live[tid] = "a"
        q.candidates = lambda *args,**kwargs: iter_candidates()
        def iter_candidates():
            yield "b",None,None
            self.fail("An ambiguous resume must not trigger another transfer")
        job = q.route("a",dict(id=1,params=dict(threadId=tid)),forced=True)
        self.assertEqual(next(job)[:2],("a","thread/read"))
        self.assertEqual(job.send(dict(thread=dict(id=tid,path=str(src))))[:2],("b","account/read"))
        self.assertEqual(job.send(dict(userId="b",account=dict(type="chatgpt")))[:2],("a","thread/unsubscribe"))
        self.assertEqual(job.send(dict(status="unsubscribed"))[:2],("b","thread/resume"))
        self.assertEqual(job.send(None)[:2],("a","thread/resume"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(StopIteration):
            job.send(dict(thread=dict(id=tid,path=str(src))))
        self.assertIn("confirmar a retomada",json.loads(out.getvalue())["error"]["message"])
        self.assertFalse(q.pending)

    def test_return_only_extends_an_unchanged_prefix(self):
        tid=str(uuid.uuid4())
        a,b=[self.cat.homes[k] for k in ("a","b")]
        src=a/"sessions"/("rollout-"+tid+".jsonl")
        src.write_text(json.dumps(dict(type="session_meta",payload=dict(id=tid)))+"\n")
        dst=module["stage_history"](a,b,src,tid)
        dst.write_text(dst.read_text()+"second\n")
        module["stage_history"](b,a,dst,tid)
        self.assertEqual(src.read_bytes(),dst.read_bytes())
        src.write_text(src.read_text()+"private\n")
        dst.write_text(dst.read_text()+"diverged\n")
        with self.assertRaises(FileExistsError):
            module["stage_history"](b,a,dst,tid)
        self.assertTrue(src.read_text().endswith("private\n"))

    def test_stream_handoff_and_stop(self):
        b = self.bridge
        q = b.quota
        b.server = lambda key: io.StringIO()
        pending = []
        def route(key, req, forced):
            pending.append(req)
            return
            yield
        q.route = route
        def event(key, method, **kw):
            return q.observe(key,dict(method=method,params=dict(threadId="achat",**kw)))
        q.forward("a",dict(id=1,method="turn/start",params=dict(threadId="achat")))
        q.observe("a",dict(id=1,result=dict(turn=dict(id="t1"))))
        err=dict(message="Your workspace is out of credits. Ask your workspace owner to refill in order to continue.")
        self.assertFalse(event("a","item/agentMessage/delta",turnId="t1",itemId="old",delta="um "))
        self.assertTrue(event("a","error",turnId="t1",error=err,willRetry=False))
        self.assertTrue(event("a","turn/completed",turn=dict(id="t1",status="failed",error=err)))
        req=pending[0]
        self.assertIn("um ",req["params"]["input"][0]["text"])
        q.forward("b",req,True)
        self.assertTrue(q.observe("b",dict(id=req["id"],result=dict(turn=dict(id="t2")))))
        self.assertTrue(event("b","turn/started",turn=dict(id="t2")))
        for method,field in [("turn/interrupt","turnId"),("turn/steer","expectedTurnId")]:
            p=dict(threadId="achat",**{field:"t1"})
            q.client_request(method,p)
            self.assertEqual(p[field],"t2")
        self.assertTrue(event("b","item/started",turnId="t2",item=dict(type="agentMessage",id="new")))
        item=dict(type="agentMessage",id="new",text="dois")
        self.assertFalse(event("b","item/completed",turnId="t2",item=item))
        self.assertEqual((item["id"],item["text"]),("old","um dois"))
        final=dict(id="t2",status="completed")
        self.assertFalse(event("b","turn/completed",turn=final))
        self.assertEqual(final["id"],"t1")
        self.assertFalse(q.handoff or q.partial or q.active)

    def test_visible_failure_if_reserve_unavailable(self):
        q=self.bridge.quota
        q.handoff["achat"]=dict(turn=dict(id="t1"))
        q.retries.add("retry")
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            q.fail(dict(id="retry",params=dict(threadId="achat")),"Sem reserva")
        events=list(map(json.loads,out.getvalue().splitlines()))
        self.assertEqual(events[0]["params"]["error"]["message"],"Sem reserva")
        self.assertEqual(events[1]["params"]["turn"]["id"],"t1")
        self.assertEqual(events[1]["params"]["turn"]["status"],"failed")
        self.assertFalse(q.handoff or q.retries)

    def test_desktop_two_credit_failures_then_third_account_completes(self):
        b = self.bridge
        q = b.quota
        tid = "achat"
        self.cat.homes["c"] = self.cat.homes["a"].parent/"c"
        self.cat.homes["c"].mkdir()
        streams = {k:io.StringIO() for k in "abc"}
        b.server = streams.__getitem__
        q.can_receive = lambda *_: True
        q.copy_history = lambda src,dst,path,thread: dst/"history"
        b.live[tid] = "a"
        q.forward("a",dict(id=1,method="turn/start",params=dict(threadId=tid,input=["original"])))
        def last(key):
            return json.loads(streams[key].getvalue().splitlines()[-1])
        def reply(key,method,**result):
            req = last(key)
            self.assertEqual(req["method"],method)
            q.observe(key,dict(id=req["id"],result=result))
        def finished(key,status,**kwargs):
            turn = dict(id="turn-"+key,status=status,**kwargs)
            hidden = q.observe(key,dict(method="turn/completed",params=dict(threadId=tid,turn=turn)))
            self.assertEqual(turn["id"],"turn-a")
            return hidden
        for src,dst,message in [
                ("a","b","Your workspace is out of credits. Ask your workspace owner to refill in order to continue."),
                ("b","c","Your workspace is out of credits. Add credits to continue.")]:
            reply(src,"turn/start",turn=dict(id="turn-"+src))
            self.assertTrue(finished(src,"failed",error=dict(message=message)))
            # Even if the old account reports spare quota, never revisit it during this scan.
            reply(dst,"account/rateLimits/read",rateLimits=dict(primary=dict(usedPercent=10)))
            reply(src,"thread/read",thread=dict(id=tid,path="/history"))
            reply(dst,"account/read",userId=dst,account=dict(type="chatgpt"))
            reply(src,"thread/unsubscribe",status="unsubscribed")
            reply(dst,"thread/resume",thread=dict(id=tid,path=str(self.cat.homes[dst]/"history")))
            self.assertNotIn("original",str(last(dst)["params"]["input"]))
        reply("c","turn/start",turn=dict(id="turn-c"))
        self.assertFalse(finished("c","completed"))
        self.assertEqual(b.live[tid],"c")
        self.assertFalse(q.active or q.handoff or q.rejected or q.retries or q.waiting)
        self.assertTrue(module["quota_error"](dict(codex_error_info="usage_limit_exceeded")))

    def test_terminal_quota_failure_retries_each_distinct_failure(self):
        b = self.bridge
        streams = {k:io.StringIO() for k in ("a","b")}
        b.server = streams.__getitem__
        q = b.quota
        req = dict(id=3,method="turn/start",params=dict(threadId="achat",input=["original"],toolOutput="result"))
        q.forward("a",req)
        q.observe("a",dict(id=3,result=dict(turn=dict(id="first"))))
        event = dict(method="turn/completed",params=dict(threadId="achat",turn=dict(
            id="first",status="failed",error=dict(codexErrorInfo="usageLimitExceeded"))))
        scheduled = []
        def route(key, msg, forced):
            scheduled.append((key,msg,forced))
            return
            yield
        q.route = route
        q.observe("a",event)
        q.observe("a",event)
        self.assertEqual(len(scheduled),1)
        _, retry, forced = scheduled[0]
        self.assertTrue(forced)
        self.assertEqual(retry["params"]["threadId"],"achat")
        self.assertNotIn("toolOutput",retry["params"])
        self.assertNotIn("original",str(retry["params"]["input"]))
        q.busy.clear()
        q.forward("b",retry,retried=True)
        q.observe("b",dict(id=retry["id"],result=dict(turn=dict(id="second"))))
        event["params"]["turn"]["id"] = "second"
        q.observe("b",event)
        self.assertEqual(len(scheduled),2)
        self.assertEqual(q.handoff["achat"]["turn"]["id"],"first")

if __name__ == "__main__":
    unittest.main()
