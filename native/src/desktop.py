# Embedded after library.py by the Linux Bridge. Only the Desktop uses this transport.
import queue
import signal
import threading
import shutil


def page(rows, params):
    cursor = params.get("cursor") or "vg:0"
    if not cursor.startswith("vg:") or not cursor[3:].isdigit():
        raise ValueError("Cursor inválido")
    start = int(cursor[3:])
    end = start + min(params.get("limit") or 100, 1000)
    return dict(data=rows[start:end], nextCursor=f"vg:{end}" if end < len(rows) else None)


class Catalog:
    def __init__(self, profiles, primary):
        self.homes = {key: home for key, _, home in profiles}
        self.primary = primary
        mapping = {}
        groups, chats = collect(profiles, mapping)
        self.chats = {c["id"]: c for c in chats}
        self.projects, self.members, self.owners = {}, {}, {}
        self.rows, self.attachments = {}, set()
        for key, _, home in sorted(profiles, key=lambda s: s[0] != primary):
            if not (home/"state_5.sqlite").exists():
                continue
            with contextlib.closing(database(home)) as db:
                db.row_factory = sqlite3.Row
                for r in db.execute("select * from projects order by position,id"):
                    group = mapping.get((key, r["id"]))
                    if group is None:
                        continue
                    g = groups[group]
                    self.members.setdefault(group, {}).setdefault(key, r["id"])
                    if group not in self.projects:
                        self.owners[r["id"]] = key
                        self.projects[group] = dict(id=r["id"], name=g["name"],
                            roots=[dict(path=p) for p in g["roots"]], metadata=json.loads(r["metadata"] or "{}"),
                            createdAt=r["created_at_ms"]//1000, updatedAt=r["updated_at_ms"]//1000, recencyAt=None)
                self.attachments.update(r[0] for r in db.execute("select distinct thread_id from thread_attachments"))
                for r in db.execute("""select id,rollout_path,model_provider,cli_version,source,
                        thread_source,originator,history_mode,recency_at,thread_section_id,
                        section_position,attached_thread_parent_id,model,reasoning_effort from threads"""):
                    c = self.chats.get(r["id"])
                    if c and c["account"] == key and not c["internal"]:
                        self.rows[r["id"]] = r
        self.by_id = {p["id"]: group for group, p in self.projects.items()}
        self.canonical = {(key, local): self.projects[group]["id"]
                          for (key, local), group in mapping.items()}
        if "provider_history" in globals():
            provider_history(self)
        for tid, r in self.rows.items():
            c = self.chats[tid]
            project = self.projects.get(c["project"])
            if project and not c["archived"]:
                project["recencyAt"] = max(project["recencyAt"] or 0, r["recency_at"] or c["updated"])

    def project_id(self, c):
        return self.projects.get(c["project"], {}).get("id")

    def listing(self, method, p):
        if method == "project/read":
            return dict(project=self.projects[self.by_id[p["projectId"]]])
        if method == "project/list":
            rows = list(self.projects.values())
            if p.get("sortKey") == "recencyAt":
                rows.sort(key=lambda r: r["recencyAt"] or 0, reverse=p.get("sortDirection") != "asc")
            elif p.get("sortDirection") == "desc":
                rows.reverse()
            return page(rows, p)
        rows = []
        folders = p.get("cwd")
        if isinstance(folders, str):
            folders = [folders]
        for tid, r in self.rows.items():
            c = self.chats[tid]
            pid = self.project_id(c)
            if (c["archived"] != bool(p.get("archived"))
                or ("projectId" in p and p["projectId"] != pid)
                or ("sectionId" in p and p["sectionId"] != r["thread_section_id"])
                or (p.get("includedThreadIds") is not None and tid not in p["includedThreadIds"])
                or tid in (p.get("excludedThreadIds") or [])
                or (folders is not None and c["cwd"] not in folders)
                or (p.get("modelProviders") and r["model_provider"] not in p["modelProviders"])
                or (p.get("sourceKinds") and r["source"] not in p["sourceKinds"])
                or (p.get("originators") and r["originator"] not in p["originators"])
                or (p.get("searchTerm") or "").casefold() not in c["title"].casefold()):
                continue
            rows.append(dict(id=tid, sessionId=tid, projectId=pid, name=c["title"], preview=c["title"],
                path=r["rollout_path"], cwd=c["cwd"], createdAt=c["created"], updatedAt=c["updated"],
                recencyAt=r["recency_at"] or c["updated"], modelProvider=r["model_provider"],
                model=r["model"], reasoningEffort=r["reasoning_effort"], cliVersion=r["cli_version"],
                originator=r["originator"], historyMode=r["history_mode"], source=r["source"],
                threadSource=r["thread_source"], ephemeral=False, status=dict(type="notLoaded"), turns=[]))
        sort = p.get("sortKey") or "created_at"
        def order(row):
            tid = row["id"]
            return ({"updated_at": self.chats[tid]["updatedMs"], "recency_at": row["recencyAt"],
                     "section_position": self.rows[tid]["section_position"] or 0}.get(sort, row["createdAt"]), tid)
        rows.sort(key=order, reverse=p.get("sortDirection") != "asc")
        return dict(page(rows, p), readStates=None, backwardsCursor=None)

    def restore(self, tid):
        # Publish a complete copy only if the original is still missing. Never append to a backup.
        c = self.chats[tid]
        key = c["account"]
        home = self.homes[key]
        dest = Path(self.rows[tid]["rollout_path"])
        src = rollout(home, key, dest)
        if not src or src.is_relative_to(home):
            return
        if (not dest.resolve().is_relative_to(home.resolve())
            or not dest.resolve().is_relative_to((home/"sessions").resolve()) or tid not in dest.name):
            raise ValueError("Destino inválido")
        with src.open("rb") as stream, tempfile.NamedTemporaryFile(dir=dest.parent) as tmp:
            header = stream.readline()
            meta = json.loads(header)
            if meta.get("type") != "session_meta" or meta["payload"]["id"] != tid:
                raise ValueError("Backup inválido")
            tmp.write(header)
            shutil.copyfileobj(stream, tmp)
            tmp.flush()
            os.link(tmp.name, dest)
        c["backup"] = False


def send(stream, msg):
    print(json.dumps(msg, ensure_ascii=False, separators=(",", ":")), file=stream, flush=True)


class ClientAccount:
    """Desktop identity and live limits. Thread ownership stays with Failover."""
    def __init__(self,bridge):
        self.bridge = bridge
        self.key = bridge.primary
        self.state = "starting"
        self.running = False
        self.enabled = False
        self.next_poll = 0
        self.pending = []
        self.epoch = 0
        self.resets = {}
        self.requests = {}
        self.focus = None
        self.ephemeral = set()
        self.draft_blocked = False
        self.restore_at = None
        self.opener = None

    def track(self,method,tid):
        if tid in self.ephemeral:
            return
        if method in ("thread/resume","thread/start","turn/start","thread/unsubscribe"):
            if method=="thread/unsubscribe" and (self.restore_at or tid!=self.focus):
                return
            self.focus = None if method=="thread/unsubscribe" else tid
            self.restore_at = None

    def protect_draft(self):
        import socket
        path = os.environ.get("VIBEGATEWAY_EDITOR")
        if not path:
            return True  # Headless clients do not own a composer.
        try:
            with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as peer:
                peer.settimeout(2)
                peer.connect(path)
                peer.sendall((self.focus or " ").encode())
                return peer.recv(16)==b"ok"
        except OSError:
            return False

    def restore(self):
        # Desktop returns to Home after an auth change. Only address the
        # existing Electron singleton belonging to this bridge's window.
        self.restore_at = None
        if not self.bridge.route_dir or not self.focus or self.opener:
            return
        try:
            tid = str(uuid.UUID(self.focus))
            directory = Path(self.bridge.route_dir)/"electron"
            folder = str(directory)
            pid = int(os.readlink(directory/"SingletonLock").rsplit("-",1)[1])
            proc = Path("/proc")/str(pid)
            binary = "/usr/lib/chatgpt/ChatGPT"
            option = "--user-data-dir="+folder
            if os.readlink(proc/"exe")!=binary or not any(
                    os.readlink(fd).startswith(folder+"/") for fd in (proc/"fd").iterdir()):
                return
            env = dict(os.environ,CODEX_ELECTRON_USER_DATA_PATH=folder)
            env.pop("ELECTRON_RUN_AS_NODE",None)
            self.opener = subprocess.Popen([binary,option,"codex://threads/"+tid],env=env,
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except (OSError,ValueError,IndexError):
            pass

    def start(self):
        if not self.enabled:
            self.enabled = True
            if hasattr(self.bridge.quota,"startup"):
                self.bridge.quota.startup()
            self.tick()

    def order(self):
        keys = priority("*",self.bridge.catalog.homes,routing_rules())
        if self.state == "waiting":
            return sorted(keys,key=lambda k:self.resets.get(k,float("inf")))
        if self.state == "ready":
            return [self.key]+[k for k in reversed(keys) if k!=self.key]
        return list(reversed(keys))

    def blocked_by_turn(self):
        quota = self.bridge.quota
        external = getattr(self.bridge, "external", None)
        return (quota.active or quota.pending or quota.busy or quota.handoff
                or external and any(route.turn for route in external.routes.values()))

    def tick(self):
        if self.opener and self.opener.poll() is not None:
            self.opener = None
        if self.restore_at and time.monotonic()>=self.restore_at:
            self.restore()
        if self.enabled and not self.running and time.monotonic()>=self.next_poll:
            if self.blocked_by_turn():
                return
            self.running = True
            self.bridge.quota.advance(self.scan())

    def observe(self,key,report):
        bucket = (report or {}).get("rateLimits") or {}
        if bucket.get("limitId") not in (None,"codex"):
            return
        windows = [bucket[k] for k in ("primary","secondary") if bucket.get(k)]
        if windows:
            self.bridge.usage[key] = dict(at=int(time.time()*1000),limits=[
                {f:w.get(f) for f in ("usedPercent","windowDurationMins","resetsAt")} for w in windows])
        resets = [w["resetsAt"] for w in windows if (w.get("usedPercent") or 0)>=100 and w.get("resetsAt")]
        if resets:
            self.resets[key] = max(resets)
        if key==self.key and quota_state(report)=="empty" and self.state=="ready" and not self.running:
            self.next_poll = 0

    def scan(self):
        previous = self.state
        delay = 60
        try:
            unknown = False
            current = None
            for key in self.order():
                report = yield key,"account/rateLimits/read",dict(excludeResetCreditDetails=True)
                self.observe(key,report)
                if key==self.key:
                    current = report
                status = quota_state(report)
                if status=="available" and "ordinaryUsageAllowed" in report and report["ordinaryUsageAllowed"] is None:
                    status = "unknown"
                if status=="unknown":
                    unknown = True
                    if previous=="ready" and key==self.key:
                        delay = 15
                        return
                    continue
                if status!="available":
                    continue
                if previous=="ready" and key==self.key:
                    self.draft_blocked = False
                    return
                info = yield key,"account/read",dict(refreshToken=False)
                account = (info or {}).get("account") or {}
                if account.get("type")!="chatgpt" or not account.get("email"):
                    unknown = True
                    continue
                if report.get("accountId") and workspace_id(info) and report["accountId"]!=workspace_id(info):
                    unknown = True
                    continue
                changed = key!=self.key or previous in ("waiting","unknown")
                if changed and self.blocked_by_turn():
                    delay = 1
                    return
                if changed and previous!="starting" and not self.protect_draft():
                    self.draft_blocked = True
                    delay = 4
                    return
                self.draft_blocked = False
                self.key = key
                self.state = "ready"
                self.bridge.identities[key] = account["email"]
                if changed:
                    self.epoch += 1
                    if self.focus and previous!="starting":
                        self.restore_at = time.monotonic()+2
                    # Sparse updates alone cannot clear ordinaryUsageAllowed in Desktop.
                    send(sys.stdout,dict(method="account/updated",params=dict(
                        authMode=self.bridge.client_auth_mode,planType=account.get("planType"),reason=None)))
                    send(sys.stdout,dict(method="account/rateLimits/updated",params=dict(rateLimits=report["rateLimits"])))
                return
            self.draft_blocked = False
            self.state = "unknown" if unknown else "waiting"
            if previous=="ready" and current and quota_state(current)=="empty" and current.get("rateLimits"):
                send(sys.stdout,dict(method="account/rateLimits/updated",params=dict(rateLimits=current["rateLimits"])))
            delay = min([30]+[max(2,t-time.time()+1) for t in self.resets.values() if t>time.time()])
        except (OSError,KeyError,ValueError,TypeError):
            self.state = "unknown"
            delay = 15
        finally:
            self.next_poll = time.monotonic()+delay
            self.running = False
            self.bridge.publish_routes()
            pending,self.pending = self.pending,[]
            for msg in pending:
                self.bridge.outgoing(msg)

    def dispatch(self,msg):
        method = msg.get("method","")
        if not (method.startswith(("account/","accountSession/")) or method=="getAuthStatus"):
            return False
        if not self.enabled and self.bridge.initial:
            self.start()
        if self.running and self.state=="starting" and method in ("account/read","account/rateLimits/read","accountSession/list","getAuthStatus"):
            self.pending.append(msg)
            return True
        if method in ("account/read","account/rateLimits/read","accountSession/list") and "id" in msg:
            self.requests[self.key,msg["id"]] = (self.epoch,msg)
        self.bridge.dispatch(self.key,msg)
        return True

    def receive(self,key,msg):
        method = msg.get("method")
        if not method:
            request = self.requests.pop((key,msg.get("id")),None)
            if request:
                epoch,original=request
                if epoch!=self.epoch:
                    self.bridge.requests.pop((key,msg["id"]),None)
                    self.dispatch(original)
                    return True
                if original["method"]=="account/read" and "result" in msg:
                    self.bridge.identities[key] = ((msg["result"] or {}).get("account") or {}).get("email")
                    self.bridge.publish_routes()
                if original["method"]=="account/rateLimits/read":
                    self.observe(key,msg.get("result"))
        if method=="account/rateLimits/updated":
            self.observe(key,msg.get("params"))
        if method=="account/updated" and key==self.key:
            self.next_poll=0
        params=msg.get("params") or {}
        error=msg.get("error") or params.get("error") or (params.get("turn") or {}).get("error")
        if key==self.key and isinstance(error,dict) and quota_error(error):
            self.next_poll=0
        return method in ("account/updated","account/rateLimits/updated") and key!=self.key

class Desktop:
    shared_history = False
    agent_client = "Codex Desktop"
    client_auth_mode = "chatgpt"
    catalog_type = Catalog
    failover_type = globals().get("PersistentQuota", WaitingQuota)

    def __init__(self, profiles, primary):
        self.profiles, self.primary = profiles, primary
        self.catalog = self.catalog_type(profiles, primary)
        self.events = queue.Queue(128)
        self.children, self.requests, self.approvals, self.live = {}, {}, {}, {}
        self.serial = 0
        self.dirty = False
        self.refreshed = time.monotonic()
        self.initial = None
        self.external = ProviderBridge(self) if "ProviderBridge" in globals() else None
        self.usage = {}
        self.quota = self.failover_type(self)
        self.agent_file = None
        self.agents = {}
        self.client = ClientAccount(self)
        self.start_options = {}
        self.route_dir = os.environ.get("VIBEGATEWAY_ROUTES")
        self.identities = {}
        self.routes = {}
        self.last_settings = {}
        self.identity_id = "vg-identity-" + uuid.uuid4().hex

    def active_servers(self):
        servers = {key for key,tid,_ in self.quota.active if tid not in self.client.ephemeral}
        if self.external:
            servers.update(key for key,_ in self.external.live())
        return sorted(servers)

    def publish_routes(self):
        if not self.route_dir or self.primary not in self.children:
            return
        # Match the primary bridge PID so a previous Desktop cannot supply stale routes.
        data = dict(pid=self.children[self.primary].pid, client=self.client.key, clientState="draft" if self.client.draft_blocked else self.client.state,
                    servers=self.active_servers(), identities=self.identities, projects=self.routes, usage=self.usage, lastUsed=self.quota.last_used, lastSettings=self.last_settings)
        try:
            with tempfile.NamedTemporaryFile("w", dir=self.route_dir, delete=False) as out:
                json.dump(data, out)
            os.replace(out.name, Path(self.route_dir)/"routes.json")
        except OSError:
            pass  # Dashboard availability must not affect message delivery.

    def identify(self, key):
        if self.route_dir:
            send(self.children[key].stdin, dict(id=self.identity_id, method="account/read",
                                              params=dict(refreshToken=False)))

    def publish_agents(self):
        # Publish only accepted turns. The OS releases the lock even on a crash.
        import fcntl
        live = {(key, tid) for key, tid, _ in self.quota.active}
        for tid,team in getattr(self.quota,"teams",{}).items():
            if team.stage!="done" and tid in self.agents:
                live.add((team.key,tid))
                self.agents[tid]["teamRole"] = team.slot+1
        if self.external:
            live.update(self.external.live())
        self.agents = {tid:row for tid,row in self.agents.items() if (row["account"],tid) in live or (row.get("retryAt") and tid in self.quota.handoff)}
        directory = DATA/"vibegateway-native"/"active"
        path = directory/(str(os.getpid())+".json")
        previous = self.agent_file
        self.agent_file = None
        try:
            if self.agents:
                directory.mkdir(mode=0o700,parents=True,exist_ok=True)
                with tempfile.NamedTemporaryFile("w",dir=directory,delete=False) as out:
                    json.dump(list(self.agents.values()),out)
                    out.flush()
                    lock = open(out.name,"rb")
                    try:
                        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                        os.replace(out.name,path)
                        self.agent_file = lock
                    except OSError:
                        lock.close()
                        raise
            elif previous:
                path.unlink(missing_ok=True)
        except OSError:
            pass  # A dashboard error must never interrupt a turn.
        finally:
            if previous:
                previous.close()

    def track_agent(self,key,tid,effective):
        if tid not in self.client.ephemeral:
            self.agents[tid] = dict(client=self.agent_client,account=key,session=tid,
                                    model=effective.get("model"),started=int(time.time()*1000))
            self.publish_agents()

    def accepted(self, key, tid, effective):
        self.track_agent(key,tid,effective)
        if self.route_dir and tid not in self.client.ephemeral:
            scope = self.quota.scope(tid, self.quota.options.get(tid, {}))
            self.last_settings[key] = effective
            self.routes[scope] = dict(profile=key, at=int(time.time()*1000),
                                      email=self.identities.get(key), **effective)
            self.publish_routes()

    def reader(self, key, stream):
        try:
            for line in stream:
                self.events.put((key, json.loads(line)))
        finally:
            self.events.put((key, None))

    def listen(self, key, stream):
        threading.Thread(target=self.reader, args=(key, stream), daemon=True).start()

    def spawn_server(self, key):
        env = os.environ.copy()
        args = sys.argv[2:]
        if key != self.primary:
            args = [CLI, "app-server", "--listen", "stdio://"]
            env["CODEX_HOME"] = str(self.catalog.homes[key])
            for name in ("CODEX_CLI_PATH","VIBEGATEWAY_SERVER_PID","CODEX_API_KEY","OPENAI_API_KEY","CODEX_ACCESS_TOKEN"):
                env.pop(name, None)
        return subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)

    def server(self, key):
        if key in self.children:
            return self.children[key].stdin
        if self.external and key in self.external.routes:
            child = self.external.routes[key].spawn(getattr(self,"args",["app-server","--listen","stdio://"]))
        else:
            child = self.spawn_server(key)
        self.children[key] = child
        self.listen(key, child.stdout)
        if key != self.primary:
            send(child.stdin, dict(self.initial, id="vg-init"))
            send(child.stdin, dict(method="initialized"))
            self.identify(key)
        return child.stdin

    def outgoing(self, msg):
        method = msg.get("method")
        p = msg.get("params") or {}
        if not method:
            key, msg["id"] = self.approvals.pop(msg["id"])
            send(self.children[key].stdin, msg)
            return
        if self.client.dispatch(msg):
            return
        if method == "initialize":
            self.initial = msg
        if (not self.shared_history and method in ("thread/list", "project/list", "project/read") and not p.get("cursor")
            and (self.dirty or time.monotonic() - self.refreshed > 30)):
            self.catalog = self.catalog_type(self.profiles, self.primary)
            self.dirty = False
            self.refreshed = time.monotonic()
        cat = self.catalog
        tid = p.get("threadId") or p.get("parentThreadId") or p.get("ancestorThreadId") or p.get("attachedToThreadId")
        if not self.shared_history and (method == "project/list" or (method == "project/read" and p.get("projectId") in cat.by_id)
            or (method == "thread/list" and not tid and not p.get("currentAccountOnly"))):
            send(sys.stdout, dict(id=msg["id"], result=cat.listing(method, p)))
            return
        if isinstance(self.quota, WaitingQuota) and self.quota.handle_wait(msg, tid):
            return
        c = cat.chats.get(tid, {})
        pid = p.get("projectId")
        key = self.live.get(tid) or c.get("account") or cat.owners.get(pid, self.primary)
        if method == "thread/list" and p.get("currentAccountOnly"):
            key = self.primary
        if method == "thread/start" and not tid:
            scope = self.quota.scope(None, p)
            self.quota.advance(self.quota.start(msg, key, scope))
            return
        self.client.track(method,tid)
        self.quota.client_request(method, p)
        if method in ("turn/interrupt", "thread/unsubscribe") and tid in self.quota.busy:
            self.quota.cancelled.add(tid)
        if c.get("backup") and method in ("thread/read","thread/resume","thread/turns/list","thread/items/list"):
            cat.restore(tid)
        if not self.shared_history and key != self.primary and method == "thread/attachment/list" and tid not in cat.attachments and tid not in self.live:
            send(sys.stdout, dict(id=msg["id"], result=dict(data=[], nextCursor=None)))
            return
        self.dispatch(key, msg)

    def dispatch(self, key, msg, scope=None):
        p = msg.get("params") or {}
        tid = p.get("threadId")
        method = msg.get("method")
        pid = p.get("projectId")
        if pid in self.catalog.by_id and not p.get("currentAccountOnly"):
            members = self.catalog.members[self.catalog.by_id[pid]]
            if method == "thread/start" and key not in members:
                p.pop("projectId")
            else:
                p["projectId"] = members[key]
        if method in ("thread/start", "thread/resume"):
            # Release the writer on unsubscribe so a later return reloads the
            # latest rollout rather than rejoining a cached thread.
            p["config"] = dict(p.get("config") or {},thread_unload_delay_secs=1)
            opts = {k:p[k] for k in ("cwd","approvalPolicy","sandbox","permissions","model","modelProvider",
                                     "approvalsReviewer","runtimeWorkspaceRoots","personality","serviceTier",
                                     "developerInstructions","config") if p.get(k) is not None}
            self.start_options[key, msg["id"]] = (opts, scope, p.get("ephemeral"))
        if method == "turn/start" and tid and "id" in msg:
            self.quota.submit(key, msg)
            return
        stream = self.server(key)
        if "id" in msg:
            self.requests[key, msg["id"]] = method
        send(stream, msg)
        if method == "initialized":
            self.identify(key)
            self.client.start()

    def incoming(self, key, msg):
        if self.external and self.external.incoming(key,msg):
            return
        if msg.get("id") == self.identity_id and "method" not in msg:
            account = (msg.get("result") or {}).get("account") or {}
            self.identities[key] = account.get("email")
            self.publish_routes()
            return
        hidden = self.client.receive(key,msg)
        if msg.get("method")=="account/rateLimits/updated":
            self.publish_routes()
        if hidden:
            return
        if msg.get("method") == "account/updated":
            self.usage.pop(key, None)
            self.identities.pop(key, None)
            self.publish_routes()
            self.identify(key)
        consumed = self.quota.observe(key, msg)
        if msg.get("method")=="turn/completed":
            self.publish_agents()
            self.publish_routes()
        if consumed:
            return
        if "method" not in msg:
            opts = self.start_options.pop((key, msg.get("id")), None)
            if opts is not None:
                thread = (msg.get("result") or {}).get("thread") or {}
                if thread.get("id"):
                    # Ambient suggestions create disposable threads in the background.
                    if thread.get("ephemeral") or opts[2]:
                        self.client.ephemeral.add(thread["id"])
                    else:
                        self.client.track("thread/start",thread["id"])
                    self.quota.options[thread["id"]] = opts[0]
                    result = msg["result"]
                    defaults = dict(result, effort=result.get("reasoningEffort"))
                    self.quota.client_options[thread["id"]] = turn_options(
                        opts[0], self.quota.client_options.get(thread["id"], defaults))
                    if opts[1]:
                        self.quota.scopes[thread["id"]] = opts[1]
        method = msg.get("method")
        if method and "id" in msg:
            self.serial += 1
            token = f"vg-request-{self.serial}"
            self.approvals[token] = key, msg["id"]
            msg["id"] = token
        elif not method:
            if key != self.primary and msg.get("id") == "vg-init":
                if "error" in msg:
                    self.children[key].terminate()
                return
            method = self.requests.pop((key, msg.get("id")), None)
        elif key != self.primary and not (key==self.client.key and method.startswith("account/")) and not (method.startswith(("thread/","turn/","item/")) or
                                           (msg.get("params") or {}).get("threadId")):
            return
        body = msg.get("result") or msg.get("params") or {}
        if isinstance(body, dict):
            row = body.get("thread")
            if row and "id" in row:
                tid = row["id"]
                if method in ("thread/started","thread/start","thread/resume","thread/fork"):
                    self.live[tid] = key
                if (key, row.get("projectId")) in self.catalog.canonical:
                    row["projectId"] = self.catalog.canonical[key, row["projectId"]]
                elif tid in self.catalog.chats:
                    row["projectId"] = self.catalog.project_id(self.catalog.chats[tid])
            if method == "thread/project/updated":
                self.quota.scopes.pop(body.get("threadId"), None)
            if method == "thread/project/updated" and body.get("projectId"):
                body["projectId"] = self.catalog.canonical.get((key, body["projectId"]), body["projectId"])
            if method in ("thread/unsubscribed", "thread/closed"):
                self.live.pop(body.get("threadId"), None)
                self.client.ephemeral.discard(body.get("threadId"))
        if method in ("thread/started","thread/archived","thread/unarchived","thread/name/updated",
                      "thread/project/updated","turn/completed","project/changed","project/create",
                      "project/update","project/delete","thread/archive","thread/unarchive"):
            self.dirty = True
        send(sys.stdout, msg)
        if method=="initialize" and "result" in msg:
            self.client.start()

    def run(self):
        self.server(self.primary)
        self.listen(None, sys.stdin)
        while True:
            self.quota.expire()
            self.client.tick()
            try:
                key, msg = self.events.get(timeout=0.5 if self.quota.waiting else 1 if self.client.enabled or getattr(self.quota, "paused", None) else None)
            except queue.Empty:
                continue
            if msg is None:
                if key is None or key == self.primary:
                    return
                self.children.pop(key).wait()
                if self.external and key in self.external.routes:
                    self.external.routes[key].close()
                if key==self.client.key:
                    self.client.state="unknown"
                    self.client.next_poll=0
                self.quota.expire(key)
                self.publish_agents()
                self.publish_routes()
                for owner, rid in list(self.requests):
                    if owner == key:
                        self.client.requests.pop((owner,rid),None)
                        del self.requests[owner, rid]
                        self.error(rid)
                continue
            if key is None:
                try:
                    if not self.external or not self.external.outgoing(msg):
                        self.outgoing(msg)
                except (KeyError, ValueError, OSError, sqlite3.Error):
                    if "id" in msg and "method" in msg:
                        self.error(msg["id"])
            else:
                self.incoming(key, msg)

    @staticmethod
    def error(rid):
        send(sys.stdout, dict(id=rid, error=dict(code=-32001, message="VibeGateway: operação indisponível no perfil de origem.")))

    def close(self):
        for tid in list(getattr(self.quota,"locks",{})):
            self.quota.release(tid)
        if self.external:
            for route in self.external.routes.values():
                route.close()
        self.agents.clear()
        self.publish_agents()
        for child in self.children.values():
            with contextlib.suppress(OSError):
                child.stdin.close()
        for child in self.children.values():
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()



def prepare_sidebar(home, catalog):
    """Link Electron's legacy sidebar IDs to the live catalog before startup."""
    import uuid
    path = home/".codex-global-state.sqlite"
    if path.is_symlink():
        return
    with contextlib.closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS settings (
            scope TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
            PRIMARY KEY (scope, key)) WITHOUT ROWID""")

        def read(key, default):
            row = db.execute("SELECT value FROM settings WHERE scope='global' AND key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else default

        def save(key, value):
            if value != read(key, None):
                db.execute("INSERT OR REPLACE INTO settings VALUES ('global',?,?)",
                           (key, json.dumps(value, separators=(',',':'), ensure_ascii=False)))

        local = read("local-projects", {})
        order = read("project-order", [])
        hosts = read("app-server-project-id-by-legacy-project-id-by-host", {})
        links = hosts.setdefault("local:"+str(home), {})
        assigned = read("thread-project-assignments", {})
        loose = dict.fromkeys(read("projectless-thread-ids", []))
        previous = read("vibegateway-sidebar-v1", {})
        generated = []
        ids = {}
        by_root = {os.path.realpath(root):i for i,p in local.items() for root in p["rootPaths"]}
        for group, project in catalog.projects.items():
            roots = [r["path"] for r in project["roots"]]
            legacy = next((by_root[r] for r in roots if r in by_root), None)
            if legacy is None:
                legacy = str(uuid.uuid5(uuid.NAMESPACE_URL, "vibegateway:"+json.dumps(roots or [project["id"]])))
            if legacy not in local or legacy in previous.get("projects", []):
                local[legacy] = dict(id=legacy, name=project["name"], rootPaths=roots,
                                     createdAt=project["createdAt"]*1000, updatedAt=project["updatedAt"]*1000)
                generated.append(legacy)
            ids[group] = legacy
            links[legacy] = project["id"]
            if legacy not in order:
                order.append(legacy)

        stale = set(previous.get("projects", [])) - set(generated)
        for legacy in stale:
            local.pop(legacy, None)
            links.pop(legacy, None)
        managed = {}
        for tid, prior in previous.get("threads", {}).items():
            if prior is None:
                loose.pop(tid, None)
            elif assigned.get(tid) == dict(projectKind="local", projectId=prior):
                assigned.pop(tid)
        for tid in catalog.rows:
            prior = assigned.get(tid, {})
            if prior.get("projectKind") == "remote" or prior.get("projectId") in local:
                continue  # Preserve manual assignments, including remote hosts.
            legacy = ids.get(catalog.chats[tid]["project"])
            if legacy is None:
                assigned.pop(tid, None)
                if tid not in loose:
                    loose[tid] = None
                    managed[tid] = None
            else:
                loose.pop(tid, None)
                assigned[tid] = dict(projectKind="local", projectId=legacy)
                managed[tid] = legacy

        save("local-projects", local)
        order = [i for i in order if i not in stale]
        save("project-order", order)
        # The unified sidebar has its own order per signed-in identity.
        key = "unified-sidebar-project-order-v1"
        removed = {"codex:project:"+i for i in stale}
        for scope, raw in db.execute("SELECT scope,value FROM settings WHERE key=?", (key,)).fetchall():
            original = json.loads(raw)
            updated = [item for item in original if item not in removed]
            for i in order:
                if i in local and "codex:project:"+i not in updated:
                    updated.append("codex:project:"+i)
            if updated != original:
                db.execute("UPDATE settings SET value=? WHERE key=? AND scope=?",
                           (json.dumps(updated), key, scope))
        save("app-server-project-id-by-legacy-project-id-by-host", hosts)
        save("thread-project-assignments", assigned)
        save("projectless-thread-ids", list(loose))
        save("vibegateway-sidebar-v1", dict(projects=generated, threads=managed))


def desktop():
    if not INDEX.is_file():
        if sys.argv[2:] == ["sidebar"]:
            return
        os.execv(sys.argv[2], sys.argv[2:])
    imported = {a["id"] for a in json.loads(INDEX.read_text())["accounts"]}
    profiles = [s for s in sources() if s[0] in imported]
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").resolve()
    primary = next((k for k, _, h in profiles if h.resolve() == home), "@active")
    if primary == "@active":
        profiles.append((primary, primary, home))
    if sys.argv[2:] == ["sidebar"]:
        if primary != "@active":
            prepare_sidebar(home, Catalog(profiles, primary))
        return
    bridge = Desktop(profiles, primary)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        bridge.run()
    finally:
        bridge.close()


if __name__ == "__main__":
    desktop()
