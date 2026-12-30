"""One private Responses endpoint per external chat, shared account locks per turn."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
import secrets
import threading


def external_accounts(root, client):
    return [r for r in provider_rows() if r["enabled"] and r["root"]==root and r["client"]==client]


class ProviderTurn:
    def __init__(self, rows):
        self.rows = rows
        self.tried = set()
        self.lock = self.row = None
        self.cancelled = threading.Event()
        self.mutex = threading.Lock()
        self.stream = None

    def release(self):
        if self.lock:
            self.lock.close()
            self.lock = None

    def select(self):
        self.release()
        for row in self.rows:
            if row["id"] in self.tried or self.cancelled.is_set():
                continue
            path = quota_file(row)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            lock = path.open("a")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                lock.close()
                continue
            state = provider_usage(row)
            if (state.get("until",0)>time.time() or row["rpm"] and len(state["recent"])>=row["rpm"]
                    or row["daily"] and state["count"]>=row["daily"]):
                lock.close()
                continue
            self.row, self.lock = row, lock
            self.tried.add(row["id"])
            return True
        return False

    def open(self, request):
        while self.lock and not self.cancelled.is_set():
            row = self.row
            if row not in provider_rows():
                raise ValueError("Account changed")
            state = provider_usage(row)
            path = quota_file(row).with_suffix(".json")
            if ((row["rpm"] and len(state["recent"])>=row["rpm"]) or
                    (row["daily"] and state["count"]>=row["daily"])):
                self.select()
                continue
            chat = row["protocol"]=="chat"
            body = chat_request(request,row["model"]) if chat else dict(request,model=row["model"],stream=True)
            state["count"] += 1
            state["recent"].append(time.time())
            private_json(path,state)
            try:
                self.stream = provider_http(row, "/chat/completions" if chat else "/responses", body)
                return self.stream, chat
            except urllib.error.HTTPError as error:
                error.close()
                if error.code not in (429,500,502,503,504):
                    raise
                delay = error.headers.get("Retry-After","")
                state["until"] = time.time() + (int(delay) if delay.isdigit() else 60)
                private_json(path,state)
                self.select()
        raise ValueError("No available capacity")

    def close(self):
        self.cancelled.set()
        # Interrupt an in-flight read so a cancelled agent cannot hold a quota
        # until a slow upstream times out.
        if self.stream:
            with contextlib.suppress(OSError, AttributeError):
                self.stream.fp.raw._sock.shutdown(socket.SHUT_RDWR)
        if self.mutex.acquire(blocking=False):
            self.release()
            self.mutex.release()


class ProviderHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        route = self.server.route
        turn = route.turn
        auth = self.headers.get("Authorization","")
        if (not turn or self.path != route.path+"/responses" or not auth.isascii()
                or not secrets.compare_digest(auth,"Bearer "+route.token)):
            self.send_error(403)
            return
        started = False
        with turn.mutex:
            try:
                size = int(self.headers.get("Content-Length","0"))
                if not 0 < size <= 32*1024*1024 or self.headers.get("Content-Encoding","identity")!="identity":
                    self.send_error(400)
                    return
                request = json.loads(self.rfile.read(size))
                stream, chat = turn.open(request)
                with stream:
                    route.events.put((route.key, {"vgProvider":turn.row}))
                    self.send_response(200)
                    self.send_header("Content-Type","text/event-stream")
                    self.end_headers()
                    started = True
                    if chat:
                        for i, event in enumerate(chat_events(stream,turn.row["model"])):
                            if turn.cancelled.is_set():
                                break
                            data = json.dumps(dict(event,sequence_number=i))
                            self.wfile.write(("event: "+event["type"]+"\ndata: "+data+"\n\n").encode())
                    else:
                        for line in stream:
                            if turn.cancelled.is_set():
                                break
                            self.wfile.write(line)
            except (ValueError, TypeError, KeyError, OSError, AttributeError, IndexError):
                if not started:
                    self.send_error(400, "Provider unavailable or incompatible")
                elif not turn.cancelled.is_set():
                    with contextlib.suppress(OSError):
                        self.wfile.write(b'event: response.failed\ndata: {"type":"response.failed","response":{"status":"failed","error":{"code":"provider_error","message":"Incomplete provider stream"}}}\n\n')
            finally:
                if turn.cancelled.is_set():
                    turn.release()


class ProviderRoute:
    def __init__(self, key, root, client, events):
        self.key, self.root, self.client, self.events = key, root, client, events
        self.path = "/v1"
        self.server = None
        self.turn = None
        self.pending = None
        self.active = None

    def spawn(self, args):
        if not self.server:
            self.token = secrets.token_hex(32)
            self.server = ThreadingHTTPServer(("127.0.0.1",0),ProviderHandler)
            self.server.route = self
            threading.Thread(target=self.server.serve_forever,kwargs={"poll_interval":0.1},daemon=True).start()
        home = PROVIDER_DIR/"homes"/self.key
        home.mkdir(mode=0o700,parents=True,exist_ok=True)
        env = {k:v for k,v in os.environ.items() if not k.startswith(("VIBEGATEWAY_","OPENAI_","CODEX_","ORCA_CODEX_"))}
        env["CODEX_HOME"] = str(home)
        env["VG_LOCAL_TOKEN"] = self.token
        url = "http://127.0.0.1:"+str(self.server.server_port)+self.path
        config = ["-c",'model_provider="vgexternal"',"-c",'model_providers.vgexternal={name="VibeGateway",base_url="'+url+'",wire_api="responses",env_key="VG_LOCAL_TOKEN",request_max_retries=0,stream_max_retries=0,supports_websockets=false}']
        index = args.index("app-server")
        return subprocess.Popen([CLI,*args[:index],*config,*args[index:]],env=env,stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE,text=True)

    def begin(self, msg):
        if self.turn:
            raise ValueError("Busy")
        turn = ProviderTurn(external_accounts(self.root,self.client))
        if not turn.select():
            raise ValueError("No free account")
        self.turn, self.pending = turn, msg["id"]
        p = msg["params"]
        p["model"] = turn.row["model"]
        if (p.get("collaborationMode") or {}).get("settings"):
            p["collaborationMode"]["settings"]["model"] = p["model"]

    def end(self):
        if self.turn:
            self.turn.close()
        self.turn = self.active = self.pending = None

    def close(self):
        self.end()
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None


class ProviderBridge:
    def __init__(self, bridge):
        self.bridge = bridge
        self.client = "Orca" if bridge.agent_client=="Orca" else "Desktop"
        self.routes = {}

    def mapping(self, tid):
        return PROVIDER_DIR/"threads"/self.client/hashlib.sha256(tid.encode()).hexdigest()

    def outgoing(self, msg):
        method = msg.get("method","")
        if not method or not method.startswith(("thread/","turn/","item/")):
            return False
        p = msg.get("params") or {}
        tid = p.get("threadId") or p.get("parentThreadId")
        if method=="thread/start" and not tid and p.get("cwd") and not p.get("ephemeral"):
            if not Path(p["cwd"]).is_absolute():
                return False
            root = str(Path(p["cwd"]).resolve())
            rows = external_accounts(root,self.client)
            if not rows:
                return False
            key = "vg-"+uuid.uuid4().hex
            route = ProviderRoute(key,root,self.client,self.bridge.events)
            self.routes[key] = route
        elif tid:
            key = self.bridge.live.get(tid)
            if key not in self.routes:
                path = self.mapping(tid)
                if not path.is_file():
                    return False
                record = json.loads(path.read_text())
                key, root = record["key"], record["root"]
                if not re.fullmatch("vg-[0-9a-f]{32}", key):
                    raise ValueError("Invalid route")
                self.routes.setdefault(key,ProviderRoute(key,root,self.client,self.bridge.events))
            route = self.routes[key]
            if p.get("cwd") and str(Path(p["cwd"]).resolve())!=route.root:
                raise ValueError("Project changed")
        else:
            return False
        if method in ("thread/start","thread/resume"):
            rows = external_accounts(route.root,self.client)
            if method=="thread/resume" and p.get("path"):
                path = Path(p.pop("path")).resolve()
                if not path.is_relative_to((PROVIDER_DIR/"homes"/key/"sessions").resolve()):
                    raise ValueError("Foreign history")
            if not rows or p.get("path") or p.get("history"):
                raise ValueError("External account unavailable")
            p.pop("projectId",None)
            # Keep model transport local even when clients send per-thread defaults.
            if p.get("config"):
                p["config"] = {k:v for k,v in p["config"].items()
                               if not k.startswith(("model_provider","openai_base_url"))}
            p.update(modelProvider="vgexternal",model=rows[0]["model"],cwd=route.root)
        if method=="thread/fork":
            raise ValueError("Use a separate external chat")
        if method=="turn/start":
            if self.client=="Orca" and "team_plan" in globals():
                text,_ = team_input(p.get("input",[]))
                if text.startswith(TEAM_MARKER) or continuous(text) or goal_ticket(p) or re.match(r"^[/$]?multiagent(?:\s|$)",text,re.I):
                    self.bridge.quota.fail(msg,"Equipes exigem um chat Codex local sem rota de API externa.")
                    return True
            try:
                route.begin(msg)
            except ValueError:
                self.bridge.quota.fail(msg,"Nenhuma conta externa livre para esta pasta.")
                return True
        try:
            stream = self.bridge.server(key)
            if "id" in msg:
                self.bridge.requests[key,msg["id"]] = method
            send(stream,msg)
        except OSError:
            if method=="turn/start":
                route.end()
            raise
        return True

    def incoming(self,key,msg):
        route = self.routes.get(key)
        if not route:
            return False
        b = self.bridge
        if "vgProvider" in msg:
            if route.active and route.turn and msg["vgProvider"] is route.turn.row:
                self.publish(route,msg["vgProvider"])
            return True
        result = msg.get("result") or {}
        method = msg.get("method")
        if not method and isinstance(result,dict):
            reply = b.requests.get((key,msg.get("id")))
            if reply in ("thread/start","thread/resume") and result.get("thread"):
                tid = result["thread"]["id"]
                private_json(self.mapping(tid),dict(key=key,root=route.root))
            if reply=="turn/start" and route.turn and msg.get("id")==route.pending:
                turn = result.get("turn") or {}
                if turn.get("id"):
                    route.active = turn["id"]
                    self.publish(route,route.turn.row)
                else:
                    route.end()
        if method in ("thread/closed","thread/unsubscribed") and not route.turn:
            if key in b.children:
                with contextlib.suppress(OSError):
                    b.children[key].stdin.close()
        if method=="turn/completed" and msg["params"]["turn"]["id"]==route.active:
            route.end()
        return False

    def publish(self,route,row):
        b = self.bridge
        tid = next((t for t,k in b.live.items() if k==route.key),None)
        if tid:
            b.agents[tid] = dict(client=b.agent_client,account=route.key,providerLabel=row["label"],
                                 session=tid,model=row["model"],started=b.agents.get(tid,{}).get("started",int(time.time()*1000)))
            b.publish_agents()
            b.publish_routes()

    def live(self):
        return {(k,t) for t,k in self.bridge.live.items() if k in self.routes and self.routes[k].active}


def provider_history(catalog):
    """Index only mapped Desktop chats, without adding their homes to Codex routing."""
    for path in (PROVIDER_DIR/"threads"/"Desktop").glob("*"):
        try:
            record = json.loads(path.read_text())
            key = record["key"]
            if not re.fullmatch("vg-[0-9a-f]{32}",key):
                continue
            home = PROVIDER_DIR/"homes"/key
            with contextlib.closing(database(home)) as db:
                db.row_factory = sqlite3.Row
                for row in db.execute("SELECT * FROM threads WHERE model_provider='vgexternal'"):
                    tid = row["id"]
                    if hashlib.sha256(tid.encode()).hexdigest()!=path.name:
                        continue
                    project = next((i for i,p in catalog.projects.items()
                                    if any(r["path"]==record["root"] for r in p["roots"])),None)
                    catalog.rows[tid] = row
                    catalog.chats[tid] = dict(id=tid,account=key,project=project,cwd=record["root"],
                        archived=bool(row["archived"]),title=row["name"] or row["title"] or row["first_user_message"] or "",
                        created=row["created_at"],updated=row["updated_at"],
                        updatedMs=row["updated_at_ms"] or row["updated_at"]*1000, internal=False)
        except (ValueError,KeyError,IndexError,OSError,sqlite3.Error):
            continue
