"""External authentication for the selected debian-local profiles. Local process only."""
from contextlib import contextmanager

LOCAL_CLI = "/usr/lib/chatgpt/resources/codex"

def central_sources():
    return {k:(k,name,home) for k,name,home in sources()
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", k)}

def central_scan():
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        return dict(accounts=list(pool.map(account, central_sources().values())), central=True)

@contextmanager
def watchdog(proc, seconds):
    timer = threading.Timer(seconds, proc.kill)
    timer.start()
    try:
        yield
    finally:
        timer.cancel()

def rpc_private(proc, method, params):
    rid = uuid.uuid4().hex
    send(proc.stdin, dict(id=rid,method=method,params=params))
    for line in proc.stdout:
        msg = json.loads(line)
        if msg.get("id") == rid and "method" not in msg:
            if "result" not in msg:
                raise OSError("Codex recusou a operação " + method)
            return msg["result"]
        if "id" in msg and "method" in msg:
            raise OSError("Solicitação inesperada durante a autenticação.")
    raise OSError("Conexão encerrada durante a autenticação.")

def init_private(proc, params):
    caps = dict(params.get("capabilities") or {}, experimentalApi=True)
    result = rpc_private(proc,"initialize",dict(params,capabilities=caps))
    send(proc.stdin, dict(method="initialized"))
    return result

def central_token(key, refresh=False, previous=None):
    rules = policy()
    expected = rules.get("identities",{}).get(key)
    if key not in rules["*"] or not expected:
        raise OSError("Perfil sem autorização para o Debian.")
    entry = central_sources().get(key)
    if not entry or not entry[2].is_dir():
        raise OSError("Perfil local indisponível.")
    env = dict(os.environ,CODEX_HOME=str(entry[2]))
    for name in ("OPENAI_API_KEY","CODEX_API_KEY","CODEX_ACCESS_TOKEN","CODEX_CLI_PATH","VIBEGATEWAY_SSH","VIBEGATEWAY_CENTRAL"):
        env.pop(name,None)
    with subprocess.Popen([LOCAL_CLI,"app-server","--stdio"],env=env,cwd="/",
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True) as local:
        try:
            with watchdog(local,8):
                init_private(local,dict(clientInfo=dict(name="vibegateway",version="0.21.0")))
                auth = rpc_private(local,"getAuthStatus",dict(includeToken=True,refreshToken=refresh))
                info = rpc_private(local,"account/read",dict(refreshToken=False))
                identity = info.get("account") or {}
                account_id = (info.get("workspaceRouting") or {}).get("chatgptAccountId")
                if (auth.get("authMethod")!="chatgpt" or not auth.get("authToken") or not account_id
                    or rules.get("workspacePins",{}).get(key,account_id)!=account_id
                    or identity.get("email")!=expected or (previous and previous!=account_id)):
                    raise OSError("Identidade local divergente ou sessão indisponível. Revise os perfis.")
                return dict(accessToken=auth["authToken"],chatgptAccountId=account_id,
                            chatgptPlanType=identity.get("planType"))
        finally:
            local.terminate()

class CentralQuota(RemoteQuota):
    def can_receive(self,home,tid):
        # Codex initializes its session database on the first connection.
        self.bridge.server(home.name)
        return super().can_receive(home,tid)

# Start a private App Server on demand. No remote daemon or saved login
# is required. Only send credentials after the official initialization RPC.
MANAGED_COMMAND = r"""set -eu
umask 077
cd /
export CODEX_HOME="$HOME/.codex"
test ! -L "$CODEX_HOME"
unset OPENAI_API_KEY CODEX_API_KEY CODEX_ACCESS_TOKEN CODEX_CLI_PATH
cli="$HOME/.local/bin/codex"
if ! test -x "$cli"; then cli=$(command -v codex || true); fi
if ! test -x "$cli"; then exit 127; fi
mkdir -p "$CODEX_HOME"
exec "$cli" -c 'cli_auth_credentials_store="ephemeral"' app-server --stdio"""

class MissingRemoteCodex(OSError):
    pass

class CentralDesktop(RemoteDesktop):
    client_auth_mode = "chatgptAuthTokens"
    failover_type = CentralQuota

    def __init__(self,*args):
        super().__init__(*args)
        self.workspaces = {}
        self.handshake = None

    def server(self,key):
        if key in self.children:
            return self.children[key].stdin
        if key not in self.catalog.homes or not valid(key):
            raise OSError("Perfil não autorizado.")
        if not self.initial:
            return None  # Wait for the Desktop capabilities before starting the primary.
        command = ('set -eu; umask 077; cd /; export CODEX_HOME="$HOME/.local/share/vibegateway-codex/'+key+'"; '
                   'test ! -L "$CODEX_HOME"; mkdir -p "$CODEX_HOME"; test ! -e "$CODEX_HOME/auth.json"; '
                   'unset OPENAI_API_KEY CODEX_API_KEY CODEX_ACCESS_TOKEN CODEX_CLI_PATH; '
                   'exec "$HOME/.local/bin/codex" -c \'cli_auth_credentials_store="ephemeral"\' app-server --stdio')
        if self.shared_history:
            command = MANAGED_COMMAND
        proc = subprocess.Popen(SSH+[command],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL,text=True)
        try:
            with watchdog(proc,25):
                hello = init_private(proc,self.initial["params"])
                token = central_token(key)
                login = rpc_private(proc,"account/login/start",dict(type="chatgptAuthTokens",**token))
                if login.get("type")!="chatgptAuthTokens":
                    raise OSError("Modo de autenticação externo indisponível.")
                info = rpc_private(proc,"account/read",dict(refreshToken=False))
                name = (info.get("account") or {}).get("email")
                if (not name or name != policy()["identities"][key]
                    or (workspace_id(info) and workspace_id(info)!=token["chatgptAccountId"])):
                    raise OSError("O Debian não confirmou a conta autorizada.")
                self.workspaces[key] = token["chatgptAccountId"]
                self.identities[key] = name
                if key == self.primary:
                    self.handshake = hello
        except Exception:
            if self.shared_history:
                with contextlib.suppress(subprocess.TimeoutExpired):
                    if proc.wait(timeout=.2) == 127:
                        raise MissingRemoteCodex() from None
            proc.kill()
            proc.wait()
            raise
        self.children[key] = proc
        self.listen(key,proc.stdout)
        if self.route_dir:
            self.publish_routes()
        return proc.stdin

    def outgoing(self,msg):
        method = msg.get("method")
        if method=="initialize":
            self.initial = msg
            self.server(self.primary)
            send(sys.stdout,dict(id=msg["id"],result=self.handshake))
            return
        if method=="initialized":
            self.client.start()
            return
        if method in ("account/login/start","account/login/cancel","account/logout","getAuthStatus"):
            if method=="getAuthStatus":
                send(sys.stdout,dict(id=msg["id"],result=dict(authMethod="chatgptAuthTokens",authToken=None,requiresOpenaiAuth=True)))
            else:
                self.error(msg["id"])
            return
        super().outgoing(msg)

    def refresh_request(self,key,msg):
        if msg.get("method")!="account/chatgptAuthTokens/refresh" or "id" not in msg:
            return False
        reply = dict(id=msg["id"])
        try:
            params = msg.get("params") or {}
            if params.get("reason") != "unauthorized":
                raise ValueError()
            previous = params.get("previousAccountId")
            if previous and previous!=self.workspaces[key]:
                raise ValueError()
            reply["result"]=central_token(key,True,self.workspaces[key])
        except (KeyError,OSError,ValueError):
            reply["error"]=dict(code=-32001,message="Renove a sessão no VibeGateway.")
        send(self.children[key].stdin,reply)
        return True

    def incoming(self,key,msg):
        if not self.refresh_request(key,msg):
            super().incoming(key,msg)

def remote_projects(tid=None):
    """Desktop owns remote labels and root paths, even for projectless daemons."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
    state = home/".codex-global-state.sqlite"
    pin = DATA/"vibegateway-native/ssh"/HOST/"central/managed-target"
    try:
        target = pin.read_text().strip()
        if not target or not state.is_file():
            return [], None
        with contextlib.closing(sqlite3.connect(state.as_uri()+"?mode=ro",uri=True,timeout=.5)) as db:
            def setting(key, default):
                row = db.execute("SELECT value FROM settings WHERE scope='global' AND key=?",(key,)).fetchone()
                return json.loads(row[0]) if row else default
            hosts = {h["hostId"] for h in setting("codex-managed-remote-connections",[])
                     if (h.get("alias")==HOST or h.get("hostname") in (target,HOST))
                     and h.get("sshPort") in (None,22,"22")}
            remote = setting("remote-projects",[])
            assignment = setting("thread-project-assignments",{}).get(tid,{}) if tid else {}
        catalog = json.loads((DATA/"vibegateway-native/library.json").read_text())
        names = {name.casefold():p["name"] for p in catalog.get("projects",[])
                 for name in [p["name"],*p.get("aliases",[])]}
        projects = []
        for p in remote:
            path = p.get("remotePath")
            if p.get("hostId") not in hosts or not path or not os.path.isabs(path):
                continue
            label = (p.get("label") or "").strip() or Path(path).name
            if label:
                projects.append(dict(id=p["id"], name=names.get(label.casefold(),label), path=os.path.normpath(path)))
        return projects, assignment.get("projectId") if assignment.get("projectKind")=="remote" else None
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error):
        return [], None

class SharedCatalog:
    """The official remote server owns all listing, paging and project IDs."""
    def __init__(self, profiles, primary):
        self.homes = {key:home for key,_,home in profiles}
        self.chats, self.by_id, self.owners, self.canonical = {}, {}, {}, {}
        self.routing_metadata = {}

class SharedQuota(PersistentQuota, RemoteQuota):
    def scope(self,tid,row):
        projects, assigned = remote_projects(tid)
        info = self.bridge.catalog.routing_metadata.get(tid,{})
        pid = assigned or row.get("projectId") or info.get("projectId")
        cwd = row.get("cwd") or info.get("cwd")
        for project in projects:
            if pid and project["id"]==pid:
                return "project:"+project["name"]
        if cwd:
            folder = Path(os.path.normpath(cwd))
            matches = [p for p in projects if folder.is_relative_to(p["path"])]
            if matches:
                closest = max(matches,key=lambda p:len(Path(p["path"]).parts))
                return "project:"+closest["name"]
        return self.scopes.get(tid,"unassigned") if not cwd else "unassigned"


    def can_receive(self, home, tid):
        return True

    def wait_release(self, source, tid):
        deadline = time.monotonic()+6
        while True:
            loaded = yield source,"thread/loaded/list",{}
            if loaded and tid not in loaded["data"] and not loaded.get("nextCursor"):
                return
            if time.monotonic() >= deadline or tid in self.cancelled:
                raise ValueError("Histórico em uso")
            time.sleep(.1)

    @staticmethod
    def copy_history(source, target, path, tid):
        return path

class ManagedDesktop(CentralDesktop):
    shared_history = True
    catalog_type = SharedCatalog
    failover_type = SharedQuota

    def incoming(self,key,msg):
        # Resumes frequently omit cwd. Retain only routing metadata.
        body = msg.get("result") or msg.get("params") or {}
        row = body.get("thread") if isinstance(body,dict) else None
        if isinstance(row,dict) and row.get("id"):
            info = self.catalog.routing_metadata.setdefault(row["id"],{})
            info.update({k:row[k] for k in ("projectId","cwd") if k in row})
        if msg.get("method")=="thread/project/updated" and body.get("threadId"):
            self.catalog.routing_metadata.setdefault(body["threadId"],{})["projectId"]=body.get("projectId")
        super().incoming(key,msg)

    def outgoing(self, msg):
        if msg.get("method") == "initialize":
            # An expired first login must not hide the remote history.
            self.initial = msg
            for key in self.catalog.homes:
                self.primary = self.client.key = key
                try:
                    self.server(key)
                    break
                except MissingRemoteCodex:
                    send(sys.stdout,dict(id=msg["id"],error=dict(code=-32001,
                        message="Codex ausente no Debian. Instale o CLI oficial em ~/.local/bin ou no PATH e reconecte.")))
                    return
                except (OSError, ValueError):
                    continue
            else:
                raise OSError("Nenhuma sessão local disponível para o Debian.")
        super().outgoing(msg)
        if msg.get("method") in ("initialize", "initialized"):
            # One-shot, read-only diagnostic for a Desktop reconnect. Use private
            # RPC IDs and the same selector as turn/start. Never resume a writer.
            request = ROOT/"verify-once.json"
            try:
                data = json.loads(request.read_text())
                tid = str(uuid.UUID(data["thread"]))
                if 0 <= time.time()-data["created"] < 300:
                    request.unlink()
                    self.quota.advance(self.verify_route(tid))
            except (OSError, ValueError, TypeError, KeyError):
                pass

    def verify_route(self, tid):
        status = dict(pid=os.getpid(), started=time.time(), empty=0, readable=False)
        try:
            params = dict(threadId=tid, includeTurns=False)
            original = yield self.primary, "thread/read", params
            row = (original or {}).get("thread") or {}
            if row.get("id") != tid or not row.get("path"):
                return
            scope = self.quota.scope(tid, row)
            status.update(scope=scope,checked=[])
            checks = self.quota.candidates(scope)
            report = None
            while True:
                key, method, args = checks.send(report)
                if not method:
                    break
                status["checked"].append(key)
                report = yield key, method, args
                if quota_state(report) == "empty":
                    status["empty"] += 1
            other = yield key, "thread/read", params
            checked = (other or {}).get("thread") or {}
            status.update(readable=checked.get("id")==tid and checked.get("path")==row["path"],
                          different=key!=self.primary, selected=key)
        except (StopIteration, OSError, ValueError, KeyError, TypeError):
            pass
        finally:
            with contextlib.suppress(OSError):
                write_json(ROOT/"verification.json", status)

def managed_serve():
    if not CENTRAL:
        raise ValueError("Use perfis locais.")
    local = central_sources()
    keys = [k for k in policy()["*"] if k in local]
    if not keys:
        raise ValueError("Sincronize os perfis locais do VibeGateway.")
    os.environ["VIBEGATEWAY_ROUTES"] = str(ROOT)
    b = ManagedDesktop([(k,k,Path(k)) for k in keys],keys[0])
    try:
        b.run()
    finally:
        b.close()
