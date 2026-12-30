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
