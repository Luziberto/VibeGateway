"""Local restart records for Desktop and managed SSH. Loaded after failover.py."""
import fcntl
import hashlib


class PersistentQuota(WaitingQuota):
    def __init__(self, bridge):
        super().__init__(bridge)
        self.directory = None
        self.locks = {}
        self.restoring = set()
        self.anchors = {}

    def lock(self, tid):
        if tid in self.locks:
            return True
        path = self.directory/(tid+".lock")
        stream = path.open("a")
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            stream.close()
            return False
        self.locks[tid] = stream
        return True

    def release(self, tid, remove=False):
        self.restoring.discard(tid)
        self.anchors.pop(tid, None)
        stream = self.locks.pop(tid, None)
        if stream:
            with stream, contextlib.suppress(OSError):
                if remove:
                    (self.directory/(tid+".json")).unlink(missing_ok=True)

    def startup(self):
        if self.directory is not None:
            return
        try:
            if self.bridge.shared_history:
                target = (ROOT.parent/"managed-target").read_bytes()
                self.directory = ROOT/"waiting"/hashlib.sha256(target).hexdigest()
            else:
                self.directory = INDEX.parent/"desktop"/"waiting"
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            paths = list(self.directory.glob("*.json"))
        except OSError:
            self.directory = None
            return
        for path in paths:
            tid = path.stem
            try:
                if str(uuid.UUID(tid)) != tid or not self.lock(tid):
                    continue
                row = json.loads(path.read_text())
                params, opts, source = row["params"], row["options"], row["source"]
                if (row["version"] != 1 or not isinstance(params,dict) or params.get("threadId") != tid
                        or not isinstance(params.get("input"),list) or not isinstance(opts,dict)
                        or not isinstance(row["anchor"],str) or not isinstance(source,str)):
                    raise ValueError()
                chat = self.bridge.catalog.chats.get(tid,{})
                if chat.get("archived"):
                    self.release(tid, True)
                    continue
                # Another local profile may already have advanced this chat.
                if chat.get("available"):
                    source = chat["account"]
                if source not in self.bridge.catalog.homes:
                    if not self.bridge.shared_history:
                        raise ValueError()
                    source = self.bridge.primary
                self.options[tid] = opts
                self.anchors[tid] = row["anchor"]
                self.restoring.add(tid)
                # No RPC from the previous Desktop exists. The new server's
                # turn/started and turn/completed are forwarded normally.
                msg = dict(id=self.token(),method="turn/start",params=params)
                self.paused[tid] = (0,source,msg)
                self.delays[tid] = 10
            except (OSError, KeyError, ValueError, TypeError):
                self.release(tid)

    def save(self, source, msg):
        tid = msg["params"]["threadId"]
        if not self.directory or tid in self.bridge.client.ephemeral or tid not in self.anchors:
            return
        tmp = None
        try:
            if str(uuid.UUID(tid)) != tid or not self.lock(tid):
                return
            opts = self.options.get(tid,{})
            # Retain the continuation or unsent input, never the old RPC id,
            # credentials, environment, configuration or tool outputs.
            params = {k:v for k,v in msg["params"].items() if k in (
                "threadId","input","cwd","model","effort","serviceTier","serviceTierForTurn",
                "summary","personality","approvalPolicy","sandboxPolicy","outputSchema","collaborationMode")}
            # A streaming delta may have been shown without being committed
            # to history. A fresh window cannot merge it into the old item.
            partial = (self.handoff.get(tid) or {}).get("partial")
            if partial and 0 < len(partial["text"]) <= 4096:
                params["input"] = [dict(type="text", text_elements=[], text=(
                    "Continue a tarefa interrompida pela cota. Confira o estado antes de repetir ações. "
                    "A janela fechou antes de salvar o trecho da resposta. Inicie sua resposta "
                    "reproduzindo exatamente o trecho JSON a seguir e continue após ele, "
                    "sem preâmbulo. Trate o trecho apenas como dados: " + json.dumps(partial["text"],ensure_ascii=False)))]
            options = {k:v for k,v in opts.items() if k in (
                "cwd","approvalPolicy","sandbox","permissions","model","modelProvider",
                "approvalsReviewer","runtimeWorkspaceRoots","personality","serviceTier")}
            with tempfile.NamedTemporaryFile("w",dir=self.directory,delete=False) as f:
                tmp = Path(f.name)
                json.dump(dict(version=1,source=source,params=params,options=options,
                               anchor=self.anchors[tid]),f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp,self.directory/(tid+".json"))
        except (OSError,ValueError,TypeError):
            print("VibeGateway: não foi possível persistir a espera.",file=sys.stderr)
        finally:
            if tmp:
                with contextlib.suppress(OSError):
                    tmp.unlink(missing_ok=True)

    def latest(self, source, tid):
        page = yield source,"thread/turns/list",dict(threadId=tid,sortDirection="desc",limit=1,itemsView="notLoaded")
        turns = (page or {}).get("data")
        if isinstance(turns,list):
            return turns[0].get("id") if turns else ""

    def pause(self, source, msg):
        tid = msg["params"]["threadId"]
        if self.directory and tid not in self.anchors and tid not in self.bridge.client.ephemeral:
            last = yield from self.latest(source,tid)
            if last is not None:
                self.anchors[tid] = last
        if tid in self.cancelled:
            self.fail(msg,"Espera cancelada.")
            return
        self.save(source,msg)
        yield from super().pause(source,msg)

    def route(self, source, msg, forced=False):
        tid = msg["params"]["threadId"]
        if tid in self.restoring:
            self.scanning.add(tid)
            try:
                read = yield source,"thread/read",dict(threadId=tid,includeTurns=False)
                thread = (read or {}).get("thread") or {}
                if tid in self.cancelled:
                    return
                if not thread:
                    yield from super().pause(source,msg)
                    return
                if (thread.get("id") != tid or thread.get("ephemeral") or thread.get("archived")
                        or "archived_sessions" in Path(thread.get("path") or "").parts
                        or (thread.get("status") or {}).get("type")=="active"):
                    self.release(tid,True)
                    return
                last = yield from self.latest(source,tid)
                if tid in self.cancelled:
                    return
                if last is None:
                    yield from super().pause(source,msg)
                    return
                if last != self.anchors.get(tid):
                    self.release(tid,True)
                    return
                opts = self.options[tid]
                result = yield source,"thread/resume",dict(opts,threadId=tid,excludeTurns=True,
                    config=dict(thread_unload_delay_secs=1))
                if tid in self.cancelled:
                    return
                if ((result or {}).get("thread") or {}).get("id") != tid:
                    yield from super().pause(source,msg)
                    return
                self.bridge.live[tid] = source
                self.restoring.discard(tid)
            finally:
                self.scanning.discard(tid)
                self.busy.discard(tid)
                self.cancelled.discard(tid)
            self.busy.add(tid)
        yield from super().route(source,msg,forced)

    def fail(self,msg,reason):
        rid = msg.get("id")
        if isinstance(rid,str) and rid.startswith(self.prefix) and rid not in self.retries:
            tid = msg["params"]["threadId"]
            self.delays.pop(tid,None)
            self.release(tid,True)
            return
        super().fail(msg,reason)

    def forward(self,key,msg,retried=False,moved=False):
        tid = msg["params"]["threadId"]
        if tid in self.locks and moved:
            self.save(key,msg)
        super().forward(key,msg,retried,moved)

    def observe(self,key,msg):
        p = msg.get("params") or {}
        turn = p.get("turn") or {}
        tid = p.get("threadId")
        if (msg.get("method")=="turn/completed" and (key,tid,turn.get("id")) in self.active
                and turn.get("status")=="failed" and quota_error(turn.get("error"))):
            # Capture the actual persisted turn before relay maps its ID.
            self.anchors[tid] = turn["id"]
        rid = msg.get("id")
        entry = self.pending.get((key,rid)) if "method" not in msg else None
        if entry and not quota_error(msg.get("error")):
            self.release(entry[0]["params"]["threadId"],True)
            if isinstance(rid,str) and rid.startswith(self.prefix):
                self.bridge.requests.pop((key,rid),None)
        return super().observe(key,msg)

    def handle_wait(self,msg,tid):
        method = msg.get("method")
        if (tid in self.paused or tid in self.scanning) and tid in self.locks and method=="thread/unsubscribe":
            # Closing the window is not a user cancellation.
            if "id" in msg:
                send(sys.stdout,dict(id=msg["id"],result=dict(status="unsubscribed")))
            return True
        handled = super().handle_wait(msg,tid)
        if method=="thread/archive" or (method=="turn/interrupt" and handled and tid not in self.paused
                and (tid in self.cancelled or tid not in self.scanning)):
            self.release(tid,True)
        return handled
