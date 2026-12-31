"""Orca native chat. Each app-server process competes for short-lived quota leases."""
import fcntl
import hashlib


RESTART = "Orca restarted. Resume the original unfinished user task"


def exhausted(rows):
    now = time.time()
    return {row["id"] for row in rows if any(
        (window.get("usedPercent") or 0) >= 100 and (window.get("resetsAt") or 0) > now
        for window in row.get("limits") or []
    )}


class OrcaCatalog:
    """Use the project index without importing Desktop chats into Orca."""
    def __init__(self, profiles, primary):
        self.homes = {key:home for key, _, home in profiles}
        self.chats, self.by_id, self.canonical, self.owners, self.attachments = {}, {}, {}, {}, set()
        self.projects = {p["id"]:dict(name=p["name"], roots=[dict(path=r) for r in p["roots"]])
                         for p in json.loads(INDEX.read_text()).get("projects", [])}


class OrcaFailover(Failover):
    retry_delay = 15

    def __init__(self, bridge):
        super().__init__(bridge)
        self.leases = {}
        self.teams = {}
        self.grace = {}
        self.paused = {}
        self.failed_accounts = {}
        self.interrupted_turns = {}
        self.directory = INDEX.parent/"orca"/"leases"
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    def scope(self, tid, row):
        scope = super().scope(tid, row)
        cwd = row.get("cwd")
        if scope != "unassigned" or not cwd or tid in self.scopes:
            return scope
        # Linked worktrees often live outside the project's registered root.
        for folder in (Path(cwd), *Path(cwd).parents):
            marker = folder/".git"
            if marker.is_dir():
                break
            if marker.is_file():
                try:
                    with marker.open() as stream:
                        link = stream.readline(4096).strip()
                    gitdir = (folder/link.removeprefix("gitdir: ")).resolve()
                    if link.startswith("gitdir: ") and gitdir.parent.name == "worktrees" and gitdir.parent.parent.name == ".git":
                        return super().scope(tid, dict(row, cwd=str(gitdir.parents[2])))
                except (OSError, ValueError):
                    pass
                break
        return scope

    def release(self, owner):
        self.grace.pop(owner, None)
        lease = self.leases.pop(owner, None)
        if lease:
            lease[1].close()

    def claim(self, owner, key, bucket):
        if owner in self.leases and self.leases[owner][0] == key:
            self.grace.pop(owner, None)
            return True
        self.release(owner)
        name = hashlib.sha256(bucket.encode()).hexdigest()
        stream = (self.directory/name).open("a")
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            stream.close()
            return False
        self.leases[owner] = (key, stream)
        return True

    def unavailable(self, source, msg):
        tid = msg["params"]["threadId"]
        ticket = goal_ticket(msg["params"]) if "goal_ticket" in globals() else None
        if ticket and self.bridge.checkpoint and (ticket/"job").exists():
            job = json.loads((ticket/"job").read_text())
            if job["session"]==self.bridge.checkpoint.stem and not (ticket/"started").exists():
                (ticket/"busy").touch()
        # Only suspend an accepted turn interrupted by the provider. Other
        # requests must receive their normal RPC response, including errors.
        if msg["id"] not in self.retries or tid in self.cancelled:
            return super().unavailable(source, msg)
        self.failed_accounts.pop(tid, None)
        if tid not in self.teams:
            self.release(("turn", tid))
        state = self.handoff[tid]
        delay = state.get("delay", self.retry_delay)
        state["delay"] = min(delay * 2, 120)
        if tid not in self.teams:
            self.bridge.save_pause(tid, msg)
        self.paused[tid] = (time.monotonic() + delay, source, msg)
        if tid in self.bridge.agents:
            self.bridge.agents[tid]["retryAt"] = int((time.time() + delay) * 1000)
            self.bridge.publish_agents()

    def cancel_pause(self, tid, explicit=True):
        if explicit:
            self.bridge.forget_pause(tid)
        else:
            self.bridge.release_wait()
        if tid in self.paused:
            _, _, msg = self.paused.pop(tid)
            self.retries.discard(msg["id"])
        else:
            self.cancelled.add(tid)
        state = self.handoff.pop(tid)
        turn = dict(state["turn"], status="interrupted", error=None)
        send(sys.stdout, dict(method="turn/completed", params=dict(threadId=tid, turn=turn)))
        send(sys.stdout, dict(method="thread/status/changed", params=dict(threadId=tid,status=dict(type="idle"))))
        self.bridge.publish_agents()

    def candidates(self, scope, skip=None, *, reservation):
        team = self.teams.get(reservation[1]) if reservation[0]=="turn" else None
        if team:
            # An exhausted participant waits for its own account. Never move
            # its history onto a teammate's account or an unrelated spare.
            if skip is None:
                report = yield team.key, "account/rateLimits/read", dict(excludeResetCreditDetails=True)
                if quota_state(report)=="available":
                    info = yield team.key, "account/read", dict(refreshToken=False)
                    if team_identity(info)==team.identity:
                        yield team.key, None, None
            return
        rows = json.loads(INDEX.read_text())["accounts"]
        buckets = {r["id"]:r.get("quotaId") or (
            json.dumps([r["name"], r.get("workspaceId")]) if "@" in (r.get("name") or "") else r["id"]
        ) for r in rows}
        homes = self.bridge.catalog.homes
        order = priority(scope, homes, routing_rules())
        # Native chats favor the writer. Terminals follow the configured order on every turn.
        if reservation[0] == "turn" and not getattr(self.bridge, "terminal", False):
            first = self.bridge.live.get(reservation[1])
            order.sort(key=lambda k: k != first)
        # During recovery even a cached empty account can have regained
        # capacity early. Require a fresh positive report before dispatch.
        recovering = reservation[0] == "turn" and reservation[1] in self.handoff
        seen = {buckets.get(skip)}
        if recovering:
            failed = self.failed_accounts.setdefault(reservation[1], set())
            if skip:
                failed.add(skip)
            seen.update(buckets.get(k) for k in failed)
        else:
            seen.update(buckets[k] for k in exhausted(rows))
        for key in order:
            bucket = buckets.get(key)
            if bucket in seen or not self.available_home(homes[key]):
                continue
            if not self.claim(reservation, key, bucket):
                continue
            report = yield key, "account/rateLimits/read", dict(excludeResetCreditDetails=True)
            state = quota_state(report)
            if state == "available":
                # Profiles in different workspaces can belong to the same user.
                # Skip aliases reserved by a team before assigning the thread.
                if "TEAM_ROOT" in globals() and TEAM_ROOT.exists():
                    identity = team_identity((yield key,"account/read",dict(refreshToken=False)))
                    if identity and team_locked(TEAM_ROOT/("user-"+identity)):
                        self.release(reservation)
                        continue
                yield key, None, None
            elif state == "empty":
                seen.add(bucket)
            self.release(reservation)

    def start(self, msg, owner, scope):
        token = ("start", msg["id"])
        try:
            yield from super().start(msg, owner, scope)
        finally:
            if token in self.leases:
                self.grace[token] = time.monotonic() + 30

    def forward(self,key,msg,retried=False,moved=False):
        p = msg["params"]
        tid = p["threadId"]
        if "OrcaTeam" in globals() and tid not in self.teams and msg["id"] not in self.retries:
            ticket = goal_ticket(p)
            if ticket:
                GoalTurn(self,key,msg,ticket).begin()
                return
            items = p.get("input",[])
            text, item_count = team_input(items)
            settings = team_settings()
            try:
                ticket = re.fullmatch(TEAM_MARKER+r"([a-f0-9]{32}) ([0-7])",text)
                cwd = self.options.get(tid,{}).get("cwd") or p.get("cwd")
                policy = policy_for(GOAL_TICKETS.parent,cwd) if cwd and not ticket else None
                plan = (ticket[1],int(ticket[2])) if ticket else team_plan(text,settings,policy)
                if plan:
                    if not cwd or not Path(cwd).is_absolute() or tid in self.bridge.client.ephemeral:
                        raise ValueError("Abra um chat persistente em uma pasta local.")
                    if item_count!=1:
                        raise ValueError("Use uma única mensagem de texto sem anexos.")
                    if not ticket and plan.get("goal"):
                        accept_goal(self,msg,cwd,text)
                        return
                    OrcaTeam(self,key,msg,Path(cwd).resolve(),plan,settings).begin()
                    return
            except (ValueError,OSError,KeyError,TypeError) as error:
                self.fail(msg,str(error))
                return
        super().forward(key,msg,retried,moved)

    repeat_handoff = True

    def observe(self, key, msg):
        if "method" not in msg:
            token = ("start", msg.get("id"))
            if token in self.leases and self.leases[token][0] == key:
                tid = ((msg.get("result") or {}).get("thread") or {}).get("id")
                if tid:
                    owner = ("turn", tid)
                    self.leases[owner] = self.leases.pop(token)
                    self.grace[owner] = time.monotonic() + 15
                self.release(token)
        params = msg.get("params") or {}
        tid = params.get("threadId")
        team = self.teams.get(tid)
        if team and team.key==key and msg.get("method")=="item/completed":
            item = params.get("item") or {}
            if item.get("type")=="agentMessage":
                team.text = (team.text+"\n"+item.get("text",""))[-6000:]
        if msg.get("method")=="turn/completed" and quota_error((params.get("turn") or {}).get("error")):
            self.interrupted_turns[tid] = params["turn"]["id"]
        consumed = super().observe(key, msg)
        if team and team.key==key and msg.get("method")=="turn/completed" and not consumed and tid not in self.handoff:
            team.finish(params["turn"]["status"])
        if consumed and msg.get("method") == "turn/completed":
            tid = msg["params"]["threadId"]
            if tid in self.handoff and tid in self.bridge.agents:
                self.bridge.agents[tid].setdefault("retryAt", int(time.time()*1000))
        if self.failed_accounts:
            for tid in self.failed_accounts.keys() - self.handoff.keys():
                self.failed_accounts.pop(tid)
        return consumed

    def end_handoff(self, tid, reason):
        if tid in self.teams:
            self.teams[tid].close()
        self.bridge.forget_pause(tid)
        super().end_handoff(tid, reason)
        self.bridge.publish_agents()

    def sweep(self):
        for team in list(self.teams.values()):
            try:
                team.tick()
            except (ValueError,KeyError,OSError,TypeError):
                team.abort("Falha ao coordenar os chats do Orca.")
        if self.paused and self.bridge.runtime_id:
            # Orca can keep its provider daemon alive after the UI exits.
            current = runtime()
            if not current and self.bridge.runtime_id != "offline":
                self.bridge.runtime_id = "offline"
                for tid in self.paused:
                    if tid in self.bridge.agents:
                        self.bridge.agents[tid]["offline"] = True
                self.bridge.publish_agents()
            if current and self.bridge.runtime_id != current:
                self.bridge.runtime_id = current
                for tid, (_, source, msg) in self.paused.items():
                    if tid in self.bridge.agents:
                        self.bridge.agents[tid].pop("offline", None)
                    self.paused[tid] = (0, source, msg)
                self.bridge.publish_agents()
        for tid, (deadline, source, msg) in list(self.paused.items()):
            if self.bridge.runtime_id != "offline" and time.monotonic() >= deadline:
                del self.paused[tid]
                self.busy.add(tid)
                # Re-evaluate the entire pool, including the original writer.
                self.advance(self.route(source, msg))
        live = set(self.teams) | self.busy | {tid for _, tid, _ in self.active}
        live.update(entry[0]["params"]["threadId"] for entry in self.pending.values())
        for owner in list(self.leases):
            if owner[0]=="probe" and owner[1] in self.teams:
                continue
            if owner[0] == "start" and owner not in self.grace:
                continue  # A quota probe is still awaiting its private RPC.
            if owner[0] == "turn" and owner[1] in live:
                continue
            if time.monotonic() >= self.grace.get(owner, 0):
                self.release(owner)


class OrcaClient(ClientAccount):
    # No desktop polling, draft capture, account changes or deep links.
    def start(self):
        if self.enabled:
            return
        self.enabled = True
        if self.bridge.terminal:
            self.running = True
            self.bridge.quota.advance(self.terminal_account())

    def terminal_account(self):
        quota = self.bridge.quota
        token = ("terminal", None)
        checks = quota.candidates(quota.scope(None, {"cwd": os.getcwd()}), reservation=token)
        result = None
        try:
            while True:
                key, method, params = checks.send(result)
                if method is None:
                    self.key = key
                    break
                result = yield key, method, params
        except StopIteration:
            pass  # Keep existing history readable when every profile is busy.
        finally:
            quota.release(token)
        self.running = False
        self.state = "ready"
        pending, self.pending = self.pending, []
        for msg in pending:
            self.bridge.outgoing(msg)

    def tick(self):
        self.bridge.quota.sweep()

    def dispatch(self, msg):
        method = msg.get("method", "")
        if method.startswith(("account/", "accountSession/")) and method not in (
            "account/read", "account/rateLimits/read", "accountSession/list"
        ):
            if "id" in msg:
                self.bridge.error(msg["id"])
            return True
        return super().dispatch(msg)


class OrcaBridge(Desktop):
    agent_client = "Orca"
    catalog_type = OrcaCatalog
    failover_type = OrcaFailover

    def __init__(self, profiles, primary, args):
        self.terminal = os.environ.get("VIBEGATEWAY_ORCA_TERMINAL") == "1"
        if self.terminal:
            self.catalog_type = Catalog
            self.agent_client = "Orca CLI"
        super().__init__(profiles, primary)
        self.route_dir = None
        self.checkpoint = None if self.terminal else session_path()
        self.wait_lock = None
        self.runtime_id = runtime() if self.checkpoint else None
        self.client = OrcaClient(self)
        self.args = args
        self.threads = INDEX.parent/"orca"/"threads"
        self.threads.mkdir(mode=0o700, parents=True, exist_ok=True)

    def pause_path(self, tid):
        return terminal_path(tid) if self.terminal else self.checkpoint

    def save_pause(self, tid, msg):
        path = self.pause_path(tid)
        if not path or tid in self.client.ephemeral or path.exists():
            return
        try:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.wait_lock = acquire(path.with_suffix(".lock"))
            if not self.wait_lock:
                return
            params = msg["params"]
            row = dict(thread=tid, text=params["input"][0]["text"], runtime=runtime(), nonce=uuid.uuid4().hex)
            if self.terminal:
                opts = self.quota.options.get(tid,{})
                row.update(turn=self.quota.interrupted_turns[tid],
                           cwd=params.get("cwd") or opts.get("cwd") or os.getcwd(),
                           options={k:params[k] for k in ("model","effort","serviceTier") if params.get(k)})
            store_wait(path,row)
            if self.terminal:
                try:
                    enable_terminal_recovery()
                except (OSError, subprocess.SubprocessError):
                    start_monitor("--vg-recover-terminals")
            else:
                start_monitor("--vg-watch-quota")
        except OSError:
            self.release_wait()  # Keep in-process recovery available.

    def release_wait(self):
        if self.wait_lock:
            self.wait_lock.close()
            self.wait_lock = None

    def restore_pause(self, msg, tid):
        # Orca owns scheduling. Only attach to its restart turn for this
        # exact session and Codex thread. Never replay the original tools.
        path = self.pause_path(tid)
        params = msg["params"]
        text = next((i.get("text","") for i in params.get("input",[]) if i.get("type")=="text"),"")
        if not path or not path.exists():
            if text.startswith(RESUME):
                self.error(msg["id"])
                return True
            return False
        self.wait_lock = acquire(path.with_suffix(".lock"))
        if not self.wait_lock:
            self.error(msg["id"])
            return True
        try:
            row = json.loads(path.read_text())
            if row["thread"] != tid:
                self.release_wait()
                self.error(msg["id"])
                return True
            if text.startswith(RESUME) and text != RESUME + row["nonce"]:
                self.release_wait()
                self.error(msg["id"])
                return True
            if not text.startswith(RESUME if self.terminal else (RESTART, RESUME)):
                self.forget_pause(tid)
                return False
            params["input"] = [dict(type="text",text=row["text"],text_elements=[])]
        except (KeyError, OSError, ValueError):
            self.release_wait()
            raise
        # A reopened chat has no open RPC. Acknowledge it while the same
        # quota loop checks every registered account, even after another exit.
        turn = dict(id=str(uuid.uuid4()), status="inProgress", items=[], error=None,
                    startedAt=int(time.time()), completedAt=None, durationMs=None)
        send(sys.stdout, dict(id=msg["id"],result=dict(turn=turn)))
        send(sys.stdout, dict(method="turn/started",params=dict(threadId=tid,turn=turn)))
        quota = self.quota
        request = dict(msg,id=quota.token())
        quota.handoff[tid] = dict(turn=turn, partial=None)
        quota.retries.add(request["id"])
        quota.busy.add(tid)
        self.agents[tid] = dict(client=self.agent_client,account=self.live[tid],session=tid,
                                model=params.get("model"),started=int(time.time()*1000),
                                retryAt=int(time.time()*1000))
        self.publish_agents()
        quota.advance(quota.route(self.live[tid],request))
        return True

    def forget_pause(self, tid):
        path = self.pause_path(tid)
        if path and path.exists():
            with contextlib.suppress(OSError, ValueError):
                if json.loads(path.read_text()).get("thread")==tid:
                    path.unlink(missing_ok=True)
        self.release_wait()

    def record(self, tid, key):
        if not self.terminal:
            self.client.key = key
        if tid in self.client.ephemeral:
            return
        path = self.threads/hashlib.sha256(tid.encode()).hexdigest()
        with tempfile.NamedTemporaryFile("w", dir=self.threads, delete=False) as out:
            out.write(key)
        os.replace(out.name, path)

    def accepted(self, key, tid, effective):
        self.forget_pause(tid)
        self.track_agent(key,tid,effective)
        self.client.key = key
        self.record(tid, key)

    def incoming(self, key, msg):
        reply = self.requests.get((key, msg.get("id"))) if "method" not in msg else None
        super().incoming(key, msg)
        if reply in ("thread/start", "thread/resume", "thread/fork"):
            tid = ((msg.get("result") or {}).get("thread") or {}).get("id")
            if tid:
                self.record(tid, key)

    def outgoing(self, msg):
        method = msg.get("method") or ""
        params = msg.get("params") or {}
        if self.terminal and method in ("thread/list","project/list"):
            return super().outgoing(msg)
        if method in ("thread/list","project/list"):
            send(sys.stdout, dict(id=msg["id"],result=dict(data=[],nextCursor=None)))
            return
        if method.startswith(("project/", "config/value/write", "config/batchWrite")):
            if "id" in msg:
                self.error(msg["id"])
            return
        tid = params.get("threadId") or params.get("parentThreadId")
        team = self.quota.teams.get(tid)
        if team:
            if method in ("turn/start","turn/steer"):
                self.quota.fail(msg,"Aguarde o término da equipe.")
                return
            if method in ("turn/interrupt","thread/unsubscribe","thread/archive"):
                if team.stage not in ("running","done","stopping"):
                    team.close()
                    self.quota.cancel_pause(tid)
                    if method=="turn/interrupt":
                        send(sys.stdout,dict(id=msg["id"],result={}))
                        return
                elif tid in self.quota.paused:
                    team.close()
        if tid in self.quota.paused or (tid in self.quota.busy and tid in self.quota.handoff):
            if method in ("turn/interrupt", "thread/unsubscribe", "thread/archive"):
                self.quota.cancel_pause(tid, method != "thread/unsubscribe")
                if method == "turn/interrupt":
                    if "id" in msg:
                        send(sys.stdout, dict(id=msg["id"],result={}))
                    return
            elif method in ("turn/start","turn/steer"):
                self.error(msg["id"])
                return
        if tid and tid not in self.live:
            path = self.threads/hashlib.sha256(tid.encode()).hexdigest()
            key = path.read_text() if path.is_file() else None
            if self.terminal:
                key = self.catalog.chats.get(tid, {}).get("account", key)
            if key not in self.catalog.homes:
                if "id" in msg:
                    self.error(msg["id"])
                return
            self.live[tid] = key
        if tid and method=="turn/start" and self.restore_pause(msg, tid):
            return
        if tid and method=="thread/archive":
            self.forget_pause(tid)
        super().outgoing(msg)

    def spawn_server(self, key):
        env = {k:v for k,v in os.environ.items() if not k.startswith("VIBEGATEWAY_")}
        for name in ("CODEX_CLI_PATH","CODEX_API_KEY","OPENAI_API_KEY","CODEX_ACCESS_TOKEN","ORCA_CODEX_HOME"):
            env.pop(name, None)
        env["CODEX_HOME"] = str(self.catalog.homes[key])
        # Preserve Orca's config, hook, plugin and sandbox arguments on every hop.
        return subprocess.Popen([CLI, *self.args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                text=True, env=env, stderr=subprocess.DEVNULL if self.terminal else None)

    def close(self):
        try:
            super().close()
        finally:
            self.release_wait()
            for team in list(self.quota.teams.values()):
                team.close()
            for owner in list(self.quota.leases):
                self.quota.release(owner)


def start_monitor(*args):
    if "WATCH_BINARY" not in globals():
        return
    env = {k:v for k,v in os.environ.items() if k in (
        "HOME","XDG_CONFIG_HOME","XDG_DATA_HOME","ORCA_USER_DATA_PATH","PATH","LANG",
        "XDG_RUNTIME_DIR","DBUS_SESSION_BUS_ADDRESS","DISPLAY","WAYLAND_DISPLAY")}
    with contextlib.suppress(OSError):
        subprocess.Popen([WATCH_BINARY,*args],env=env,cwd="/",start_new_session=True,
                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def orca():
    if any(QUEUE.glob("*.json")):
        start_monitor("--vg-watch-quota")
    if "GOAL_TICKETS" in globals() and any(GOAL_TICKETS.parent.glob("*/state.json")):
        start_monitor("--vg-goals","recover")
    rows = json.loads(INDEX.read_text())["accounts"] if INDEX.exists() else []
    imported = {a["id"] for a in rows}
    profiles = [p for p in sources() if p[0] in imported and p[2].is_dir()]
    if not profiles:
        sys.exit("VibeGateway: importe uma conta local antes de iniciar o Orca.")
    order = priority("*", [p[0] for p in profiles], routing_rules())
    empty = exhausted(rows)
    if os.environ.get("VIBEGATEWAY_ORCA_TERMINAL") == "1":
        empty.update(r["id"] for r in rows if r.get("connected") is False)
    primary = next((k for k in order if k not in empty), order[0])
    bridge = OrcaBridge(profiles, primary, sys.argv[1:])
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        bridge.run()
    finally:
        bridge.close()
