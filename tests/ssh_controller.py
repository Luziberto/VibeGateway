"""Offline validation of the SSH controller against isolated profile metadata."""
import os
from pathlib import Path
import tempfile

src = Path(__file__).resolve().parents[1]/"native/src"
with tempfile.TemporaryDirectory() as tmp:
    os.environ["XDG_DATA_HOME"] = tmp
    scope = {"__name__":"helpers"}
    for name in ("library","failover","desktop","ssh_remote","ssh_local"):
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
