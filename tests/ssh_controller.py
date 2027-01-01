"""Offline validation of the SSH controller against isolated profile metadata."""
import os
from pathlib import Path
import tempfile

src = Path(__file__).resolve().parents[1]/"native/src"
with tempfile.TemporaryDirectory() as tmp:
    os.environ["XDG_DATA_HOME"] = tmp
    scope = {"__name__":"helpers"}
    for name in ("library","failover","quota_wait","desktop","ssh_remote","ssh_local"):
        script = (src/(name+".py")).read_text()
        if name=="ssh_local":
            script = script.rsplit("\ntry:\n    main()",1)[0]
        exec(script,scope)
    assert scope["SSH"][-1] == "debian-local"
    for key in ["../.codex",".codex;exit",".codex-$(id)",".codex\n",None]:
        assert not scope["valid"](key)
    scope["write_json"](scope["INDEX"],dict(accounts=[
        dict(id=".codex",connected=True),dict(id=".codex-b",connected=True),
        dict(id=".codex-c",connected=False)]))
    save = scope["save_rules"]
    for key in [".codex-c",".codex-unknown","../.codex"]:
        try:
            save(dict(order=[".codex",key]))
        except ValueError:
            continue
        raise AssertionError(key)
    state = save(dict(order=[".codex-b",".codex"]))
    assert state["rules"]["*"] == [".codex-b",".codex"]
    assert scope["POLICY"].stat().st_mode & 0o777 == 0o600
    # Exercise the copy response across the SSH serialization boundary offline.
    import json, sqlite3, uuid
    from unittest.mock import patch
    tid = str(uuid.uuid4())
    homes = [Path(tmp)/name for name in (".codex",".codex-b")]
    for home in homes:
        (home/"sessions").mkdir(parents=True)
        path = home/"sessions"/f"rollout-{tid}.jsonl"
        path.write_text('{"type":"session_meta","payload":{"id":"'+tid+'"}}\n'+home.name+"\n")
        db = sqlite3.connect(home/"state_5.sqlite")
        db.execute("create table threads(id,rollout_path,archived)")
        db.execute("insert into threads values(?,?,0)",(tid,str(path)))
        db.commit()
        db.close()
    def local_request(op, **params):
        return json.loads(json.dumps(scope["remote_request"](dict(op=op,**params))))
    with patch.dict(scope,remote=local_request,remote_profiles=lambda:[(h.name,h.name,h) for h in homes]):
        try:
            scope["RemoteQuota"].copy_history(*homes,str(homes[0]/"sessions"/path.name),tid)
        except scope["HistoryConflict"]:
            assert path.read_text().endswith(".codex-b\n")
        else:
            raise AssertionError("SSH copy should report a destination conflict")
    print("SSH controller OK")

    import io, json
    from types import SimpleNamespace
    exec((src/"ssh_central.py").read_text(),scope)
    scope["CENTRAL"]=True
    scope["ROOT"]=scope["ROOT"]/"central"
    scope["ROOT"].mkdir()
    scope["POLICY"]=scope["ROOT"]/"failover.json"
    scope["INDEX"]=scope["ROOT"]/"library.json"
    assert scope["valid"]("perfil-1") and not scope["valid"](".codex")
    for key in ["../perfil","a b","a;id","/tmp/a","a\n"]:
        assert not scope["valid"](key)
    scope["write_json"](scope["INDEX"],dict(accounts=[
        dict(id="perfil-1",name="one@example.test",connected=True)]))
    saved=save(dict(order=["perfil-1"]))
    assert saved["central"] and "identities" not in saved["rules"]
    assert scope["policy"]()["identities"]=={"perfil-1":"one@example.test"}
    try:
        scope["central_token"]("perfil-2")
        raise AssertionError("Unapproved account")
    except OSError:
        pass
    cls=scope["CentralDesktop"]
    b=cls.__new__(cls)
    b.workspaces={"perfil-1":"workspace1"}
    pipe=io.StringIO()
    b.children={"perfil-1":SimpleNamespace(stdin=pipe)}
    requests=[]
    def mock(key,refresh,workspace):
        requests.append((key,refresh,workspace))
        return dict(accessToken="test-only",chatgptAccountId=workspace,chatgptPlanType="plus")
    scope["central_token"]=mock
    for account in ("workspace2","workspace1"):
        assert b.refresh_request("perfil-1",dict(id=2,method="account/chatgptAuthTokens/refresh",
            params=dict(reason="unauthorized",previousAccountId=account)))
    assert requests==[("perfil-1",True,"workspace1")]
    bad,good=map(json.loads,pipe.getvalue().splitlines())
    assert "error" in bad and "test-only" not in str(bad)
    assert good["result"]["accessToken"]=="test-only"
    print("Central approval, identity and refresh isolation OK")
    scope["write_json"](scope["INDEX"],dict(accounts=[
        dict(id="perfil-1",name="one@example.test",connected=True,workspaceId="business")]))
    for path in ["/srv/../data","/","relative"]:
        try:
            save(dict(path=path,order=["perfil-1"]))
        except ValueError:continue
        raise AssertionError(path)
    save(dict(path="/srv/data",order=["perfil-1"]))
    q=scope["RemoteQuota"](SimpleNamespace(catalog=SimpleNamespace(chats={},by_id={},projects={})))
    assert q.scope(None,{"cwd":"/srv/data/sub"})=="/srv/data"
    assert q.scope(None,{"cwd":"/srv/data-other"})=="unassigned"
    save(dict(path="/srv/data",order=None))
    assert q.scope(None,{"cwd":"/srv/data/sub"})=="unassigned"
    print("Priority boundaries OK")

    # Managed SSH uses the workstation's order and the Desktop's remote labels.
    import sqlite3
    data=Path(tmp)/"vibegateway-native"
    central=data/"ssh/debian-local/central"
    (central/"managed").mkdir(parents=True,exist_ok=True)
    scope.update(MANAGED=True, ROOT=central/"managed", INDEX=data/"library.json", POLICY=data/"failover.json")
    (central/"managed-target").write_text("user@host")
    (central/"failover.json").write_text(json.dumps({"*":["b","a"],"/srv":["b","a"]}))
    (data/"library.json").write_text(json.dumps(dict(
        projects=[dict(name="Loja",aliases=["Store"])],
        accounts=[dict(id=k,name=k,connected=True) for k in ("a","b")])))
    (data/"failover.json").write_text(json.dumps({"*":["a","b"],"project:Loja":["b","a"],"unassigned":["b","a"]}))
    os.environ["CODEX_HOME"]=tmp
    with sqlite3.connect(Path(tmp)/".codex-global-state.sqlite") as db:
        db.execute("create table settings(scope,key,value)")
        for key,value in [
            ("codex-managed-remote-connections",[dict(hostId="h",hostname="user@host")]),
            ("remote-projects",[dict(id="p",hostId="h",label="Store",remotePath="/srv/shop"),
                                dict(id="q",hostId="h",label="Nested",remotePath="/srv/shop/admin"),
                                dict(id="x",hostId="wrong",label="Unknown",remotePath="/srv")]),
            ("thread-project-assignments",{"assigned":dict(projectKind="remote",projectId="p")})]:
            db.execute("insert into settings values ('global',?,?)",(key,json.dumps(value)))
    q=scope["SharedQuota"](SimpleNamespace(catalog=SimpleNamespace(routing_metadata={"t":{"cwd":"/srv/shop/src"}})))
    assert scope["policy"]()["*"]==["a","b"]
    assert q.scope("t",{})=="project:Loja"
    assert q.scope("assigned",{"cwd":"/tmp"})=="project:Loja"
    assert q.scope(None,{"projectId":"p"})=="project:Loja"
    assert q.scope(None,{"cwd":"/srv/shop/admin/a"})=="project:Nested"
    assert q.scope(None,{"cwd":"/srv/shop-old"})=="unassigned"
    def first(scope_name):
        return scope["priority"](scope_name,["a","b"],scope["routing_rules"]())[0]
    assert first("project:Loja")=="b" and first("project:Nested")=="a" and first("unassigned")=="b"
    (data/"failover.json").write_text(json.dumps({"*":["a","b"]}))
    assert first("project:Loja")=="a" and first("unassigned")=="a"
    print("Managed project aliases, host isolation, nested roots and live priority reset OK")

    # An exhausted replacement can still be reported as available by the
    # preflight. Skip every failed bucket for this turn, including aliases.
    homes = {k:Path(k) for k in ("a","b","alias","c")}
    q.bridge.catalog.homes = homes
    (data/"library.json").write_text(json.dumps(dict(accounts=[
        dict(id=k,quotaId="a" if k=="alias" else k) for k in homes])))
    assert q.repeat_handoff and q.repeat_rejection
    def candidate(tid, failed):
        checks=q.candidates("unassigned",failed,reservation=("turn",tid))
        return next(checks,(None,))[0]
    assert candidate("first","a")=="b"
    assert candidate("first","b")=="c"
    assert candidate("parallel",None)=="a"
    assert candidate("first","c") is None
    assert candidate("first",None)=="a"
    print("Managed consecutive quota errors, alias exclusion and turn isolation OK")

    import io, contextlib
    from unittest.mock import patch
    q.bridge.server = {k:io.StringIO() for k in homes}.__getitem__
    q.bridge.requests = {}
    q.bridge.accepted = lambda *args: None
    def interrupt_quota(tid):
        q.active["a",tid,"first"] = (dict(id=1,params=dict(threadId=tid,input=["original"])),False)
        assert q.observe("a",dict(method="turn/completed",params=dict(threadId=tid,turn=dict(
            id="first",status="failed",error=dict(codexErrorInfo="usageLimitExceeded")))))
    def limits(used):
        (key,rid),=q.waiting
        q.observe(key,dict(id=rid,result=dict(rateLimits=dict(primary=dict(usedPercent=used)))))
        return key
    with patch("time.monotonic",return_value=100) as clock:
        interrupt_quota("recover")
        assert limits(100)=="b" and limits(100)=="c"
        assert q.paused["recover"][0]==110 and not q.busy
        q.expire()
        assert not q.waiting
        clock.return_value=110
        q.expire()
        assert limits(100)=="a" and limits(100)=="b" and limits(100)=="c"
        assert q.paused["recover"][0]==130
        clock.return_value=130
        q.expire()
        assert limits(12)=="a"
        sent=json.loads(q.bridge.server("a").getvalue().splitlines()[-1])
        assert sent["method"]=="turn/start" and "original" not in str(sent["params"]["input"])
        assert q.observe("a",dict(id=sent["id"],result=dict(turn=dict(id="second"))))
        event=dict(method="turn/completed",params=dict(threadId="recover",turn=dict(id="second",status="completed")))
        assert not q.observe("a",event) and event["params"]["turn"]["id"]=="first"
        assert not (q.paused or q.delays or q.handoff or q.retries)
        for during_scan in (False, True):
            interrupt_quota("stop")
            limits(100)
            limits(100)
            if during_scan:
                clock.return_value+=11
                q.expire()
            with contextlib.redirect_stdout(io.StringIO()) as out:
                assert q.handle_wait(dict(id=9,method="turn/interrupt",params=dict(turnId="first")),"stop")
                if during_scan:
                    limits(5)
            assert '"interrupted"' in out.getvalue()
            assert not (q.paused or q.delays or q.handoff or q.retries or q.busy or q.waiting)
    print("SSH quota pause, backoff, recovery on original account and cancellation OK")

    # A private SSH wait is bound to the pinned host, independent of the
    # Desktop queue. A second process may only recover it after the owner exits.
    import uuid
    bridge = SimpleNamespace(shared_history=True,primary="a",catalog=scope["SharedCatalog"](
        [(k,k,Path(k)) for k in homes],"a"),client=SimpleNamespace(ephemeral=set(),enabled=False),
        server=q.bridge.server, requests={})
    owner=scope["SharedQuota"](bridge)
    owner.startup()
    tid=str(uuid.uuid4())
    owner.active["a",tid,"persisted"]=(dict(id=6,params=dict(threadId=tid,input=["secret input"])),False)
    owner.partial["a",tid,"persisted"]=dict(id="item",text="123")
    owner.observe("a",dict(method="turn/completed",params=dict(threadId=tid,turn=dict(
        id="persisted",status="failed",error=dict(codexErrorInfo="usageLimitExceeded")))))
    while owner.waiting:
        (key,rid),=owner.waiting
        owner.observe(key,dict(id=rid,result=dict(rateLimits=dict(primary=dict(usedPercent=100)))))
    saved=owner.directory/(tid+".json")
    assert saved.is_file() and "secret input" not in saved.read_text()
    assert "123" in saved.read_text() and json.loads(saved.read_text())["anchor"]=="persisted"
    owner.release(tid)
    (central/"managed-target").write_text("user@another")
    other=scope["SharedQuota"](bridge)
    other.startup()
    assert not other.paused
    (central/"managed-target").write_text("user@host")
    restored=scope["SharedQuota"](bridge)
    restored.startup()
    assert tid in restored.paused
    restored.expire()
    (key,rid),=restored.waiting
    with contextlib.redirect_stdout(io.StringIO()):
        restored.handle_wait(dict(id=8,method="turn/interrupt",params=dict(threadId=tid)),tid)
        restored.observe(key,dict(id=rid,result=dict(thread=dict(id=tid))))
    assert not (saved.exists() or restored.locks or restored.waiting or restored.paused or restored.busy)
    print("SSH durable continuation, host separation and cancel during restore OK")
