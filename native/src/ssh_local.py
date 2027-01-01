"""Local controller for the debian-local OpenSSH alias. Only Codex owns remote sessions."""
import json, os, re, subprocess, sys, tempfile, threading, time
from pathlib import Path

HOST = "debian-local"
SSH = ["/usr/bin/ssh","-T","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
       "-o","ForwardAgent=no","-o","ClearAllForwardings=yes","-o","ConnectTimeout=7",
       "-o","ServerAliveInterval=15","-o","ServerAliveCountMax=3", HOST]
ROOT = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")/"vibegateway-native"/"ssh"/HOST
CENTRAL = os.environ.get("VIBEGATEWAY_CENTRAL") == "1"
MANAGED = sys.argv[1:2] == ["managed"]
if CENTRAL:
    ROOT = ROOT/"central"
ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
INDEX = ROOT/"library.json"
POLICY = ROOT/"failover.json"
if MANAGED:
    INDEX = DATA/"vibegateway-native/library.json"
    POLICY = INDEX.with_name("failover.json")
    ROOT = ROOT/"managed"
    ROOT.mkdir(mode=0o700,exist_ok=True)

def write_json(path, data):
    with tempfile.NamedTemporaryFile("w",dir=ROOT,delete=False) as f:
        json.dump(data,f)
    os.replace(f.name,path)

def remote(op, **params):
    if CENTRAL:
        params["central"] = policy()["*"]
    # Send code through stdin. No profile, path or UI input becomes a shell command.
    payload = "import json\n__name__='remote_helper'\n"+REMOTE+"\nprint(json.dumps(remote_request("+repr(dict(op=op,**params))+")))"
    try:
        output = subprocess.run(SSH+["python3 -I -B -"],input=payload,text=True,stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,timeout=75 if op=="scan" else 15,check=True)
        return json.loads(output.stdout)
    except (subprocess.SubprocessError, ValueError) as exc:
        raise OSError("Falha no SSH debian-local. Verifique a conexão, o Codex e a chave do host.") from exc

def valid(key):
    if CENTRAL:
        return isinstance(key,str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}",key))
    return isinstance(key,str) and bool(re.fullmatch(r"\.codex(?:-[A-Za-z0-9_-]+)?",key))

def profiles():
    return [a for a in json.loads(INDEX.read_text())["accounts"] if valid(a["id"]) and a.get("connected")]

def policy():
    rules = json.loads(POLICY.read_text()) if POLICY.exists() else {}
    if MANAGED:
        # Priority comes exclusively from Accounts and quotas. Retain identity
        # checks separately from the obsolete per-host ordering.
        pins = ROOT.parent/"failover.json"
        prior = json.loads(pins.read_text()) if pins.exists() else {}
        for field in ("identities","workspacePins"):
            rules[field] = prior.get(field,{})
    rows = profiles() if INDEX.exists() else []
    keys = [a["id"] for a in rows]
    order = priority("*",keys,rules)
    result = {"*":order}
    for scope in rules:
        if scope.startswith("/") and isinstance(rules[scope],list):
            result[scope] = priority(scope,keys,rules)
    if CENTRAL:
        # Bind existing profiles to the identity that was originally confirmed.
        result["identities"] = {a["id"]:rules.get("identities",{}).get(a["id"],a.get("name")) for a in rows}
        result["workspacePins"] = {a["id"]:rules.get("workspacePins",{}).get(a["id"],a["workspaceId"])
                                  for a in rows if a.get("workspaceId")}
    return result

def routing_rules():
    if MANAGED:
        return json.loads(POLICY.read_text()) if POLICY.exists() else {}
    return policy()

def snapshot():
    data = json.loads(INDEX.read_text()) if INDEX.exists() else dict(accounts=[])
    data["rules"] = {k:v for k,v in policy().items() if k not in ("identities","workspacePins")}
    data["central"] = CENTRAL
    data["connected"] = False
    if CENTRAL:
        data["managedEnabled"] = (ROOT/"managed-target").is_file()
        try:
            state = json.loads((ROOT/"managed/routes.json").read_text())
            if (Path("/proc")/str(state["pid"])/"cmdline").read_bytes().split(b"\0")[-2:] == [b"managed",b""]:
                data.update(connected=True,managedConnected=True,routes=state)
                return data
        except (OSError,ValueError,KeyError):
            pass
    try:
        state = json.loads((ROOT/"routes.json").read_text())
        if (Path("/proc")/str(state["pid"])/"cmdline").read_bytes().split(b"\0")[-2:] == [b"serve",b""]:
            data.update(connected=True, routes=state)
    except (OSError,ValueError,KeyError):
        pass
    return data

def scan():
    data = central_scan() if CENTRAL else remote("scan")
    if CENTRAL:
        data["projects"] = remote("projects")
    if not all(valid(a["id"]) for a in data["accounts"]):
        raise ValueError("Lista de perfis inválida.")
    data["at"] = int(time.time()*1000)
    write_json(INDEX,data)
    return snapshot()

def save_rules(data):
    path = data.get("path") or "*"
    if path!="*":
        if (not isinstance(path,str) or not path.startswith("/") or path.startswith("//")
            or ".." in Path(path).parts or str(Path(path))=="/" or "\0" in path):
            raise ValueError("Informe a pasta absoluta do projeto no Debian.")
        path = str(Path(path))
    rules = policy()
    order = data["order"]
    if order is None and path!="*":
        rules.pop(path,None)
    elif (not isinstance(order,list) or not order or not all(valid(k) for k in order)
          or sorted(order)!=sorted(rules["*"])):
        raise ValueError("Inclua todos os perfis conectados uma vez.")
    else:
        rules[path]=order
    write_json(POLICY,rules)
    return snapshot()

class RemoteCatalog(Catalog):
    def __init__(self, profiles, primary):
        self.homes = {k:h for k,_,h in profiles}
        self.primary = primary
        data = remote("catalog",profiles=list(self.homes),primary=primary)
        self.chats,self.rows,self.owners = data["chats"],data["rows"],data["owners"]
        self.attachments = set(data["attachments"])
        self.projects = {int(i):v for i,v in data["projects"].items()}
        self.members = {int(i):v for i,v in data["members"].items()}
        self.by_id = {p["id"]:i for i,p in self.projects.items()}
        self.canonical = {(key,pid):self.projects[i]["id"] for i,m in self.members.items() for key,pid in m.items()}

    def restore(self,tid):
        raise ValueError("Restaure o backup na origem.")

class RemoteQuota(Failover):
    def scope(self,tid,row):
        cat = self.bridge.catalog
        chat = cat.chats.get(tid) or {}
        cwd = row.get("cwd") or chat.get("cwd")
        group = cat.by_id.get(row.get("projectId"),chat.get("project"))
        paths = [cwd] if cwd else [r["path"] for r in cat.projects.get(group,{}).get("roots",[])]
        if not paths:
            return self.scopes.get(tid,"unassigned")
        rules = routing_rules()
        matched = set()
        for path in paths:
            folder = Path(os.path.normpath(path))
            for parent in (folder,*folder.parents):
                if str(parent) in rules:
                    matched.add(str(parent))
                    break
        if len(matched)>1:
            raise ValueError("Selecione a pasta do projeto para determinar a ordem dos perfis.")
        return next(iter(matched),"unassigned")

    @staticmethod
    def available_home(home):
        return True

    def can_receive(self,home,tid):
        return remote("eligible",target=home.name,id=tid)

    @staticmethod
    def copy_history(source,target,path,tid):
        result = remote("copy",source=source.name,target=target.name,path=path,id=tid)
        if result == {"historyConflict": True}:
            raise HistoryConflict("Histórico de destino incompatível")
        return result

class RemoteDesktop(Desktop):
    agent_client = "Codex Desktop · SSH"
    catalog_type = RemoteCatalog
    failover_type = RemoteQuota

    def spawn_server(self,key):
        if not valid(key) or key not in self.catalog.homes:
            raise OSError("Perfil SSH inválido.")
        command = ('export CODEX_HOME="$HOME/'+key+'"; unset OPENAI_API_KEY CODEX_API_KEY CODEX_ACCESS_TOKEN CODEX_CLI_PATH; '
                   'exec "$HOME/.local/bin/codex" app-server --stdio')
        return subprocess.Popen(SSH+[command],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)

    def publish_routes(self):
        write_json(ROOT/"routes.json",dict(pid=os.getpid(),client=self.client.key,clientState="draft" if self.client.draft_blocked else self.client.state,
                   servers=self.active_servers(),identities=self.identities,projects=self.routes,usage=self.usage))

# CENTRAL_DESKTOP

def check(path=""):
    # Exercise the same live quota lookup and selector as thread/start. No model request.
    rules = policy()
    keys = rules["*"]
    if not keys or not set(keys) <= {a["id"] for a in profiles()}:
        raise ValueError("Atualize os perfis da conexão.")
    b = (CentralDesktop if CENTRAL else RemoteDesktop)([(k,k,Path(k)) for k in keys],keys[0])
    b.route_dir = None
    b.initial = dict(id=1,method="initialize",params=dict(clientInfo=dict(name="vibegateway",version="0.21.0"),capabilities=dict(experimentalApi=True)))
    selected = []
    b.dispatch = lambda key, msg, scope: selected.append(key)
    def unavailable(msg,reason):
        raise ValueError(reason)
    b.quota.fail = unavailable
    try:
        if CENTRAL:
            b.server(b.primary)
        else:
            send(b.server(b.primary), b.initial)
            send(b.server(b.primary), dict(method="initialized"))
        scope = b.quota.scope(None,{"cwd":path})
        b.quota.advance(b.quota.start(dict(id=2,method="thread/start",params={}),b.primary,scope))
        deadline = time.monotonic()+50
        while not selected:
            if time.monotonic() > deadline:
                raise ValueError("Tempo esgotado no teste SSH.")
            try:
                key, msg = b.events.get(timeout=0.5)
            except queue.Empty:
                b.quota.expire()
                continue
            if msg is None:
                raise ValueError("Conexão SSH interrompida.")
            if not CENTRAL or not b.refresh_request(key,msg):
                b.quota.observe(key,msg)
        return dict(source=priority(scope,keys,rules)[0], destination=selected[0], verified=list(b.identities) if CENTRAL else [])
    finally:
        b.close()

def serve():
    rules = policy()
    ids = {a["id"] for a in profiles()}
    keys = rules["*"]
    if not keys or not set(keys)<=ids:
        raise ValueError("Atualize os perfis da conexão.")
    os.environ["VIBEGATEWAY_ROUTES"] = str(ROOT)
    b = (CentralDesktop if CENTRAL else RemoteDesktop)([(k,k,Path(k)) for k in keys],keys[0])
    try:
        b.run()
    finally:
        b.close()

def main():
    op = sys.argv[1]
    if op == "order-projects":
        print(json.dumps(remote_projects()[0]))
        return
    if op == "managed":
        managed_serve()
        return
    if op == "serve":
        serve()
        return
    if op == "integration" and CENTRAL:
        pin = ROOT/"managed-target"
        if json.load(sys.stdin).get("enabled") is True:
            config = subprocess.run(["/usr/bin/ssh","-G","-T",HOST],text=True,capture_output=True,timeout=8)
            fields = dict(line.split(" ",1) for line in config.stdout.splitlines() if " " in line)
            if config.returncode or fields.get("port")!="22" or fields.get("hostname")==HOST:
                raise ValueError("Configure o alias debian-local na porta 22.")
            with tempfile.NamedTemporaryFile("w",dir=ROOT,delete=False) as out:
                out.write(fields["user"]+"@"+fields["hostname"])
            os.replace(out.name,pin)
        else:
            pin.unlink(missing_ok=True)
        result = snapshot()
    elif op == "check":
        result = check(json.load(sys.stdin).get("path","") if os.getenv("VG_PANEL_CHECK")=="1" else "")
    elif op == "scan":
        result = scan()
    elif op == "save":
        result = save_rules(json.load(sys.stdin))
    elif op == "status":
        result = snapshot()
    else:
        raise ValueError("Ação desconhecida.")
    print(json.dumps(result))

try:
    main()
except (OSError, ValueError, KeyError) as exc:
    print(str(exc),file=sys.stderr)
    sys.exit(1)
