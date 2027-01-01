"""Quota-aware routing for the embedded Desktop transport."""
import contextlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import sqlite3
import sys
import time
import uuid


def quota_state(report):
    """Unknown usage is never evidence that a destination has capacity."""
    bucket = (report or {}).get("rateLimits") or {}
    windows = [bucket.get(k) for k in ("primary", "secondary") if bucket.get(k)]
    used = [w.get("usedPercent") for w in windows]
    if (report or {}).get("ordinaryUsageAllowed") is False or bucket.get("rateLimitReachedType") or any(isinstance(n, (int, float)) and n >= 100 for n in used):
        return "empty"
    if used and all(type(n) in (int, float) and 0 <= n < 100 for n in used):
        return "available"
    return "unknown"


def quota_error(error):
    error = error or {}
    data = error.get("data") or {}
    for item in (error, data):
        if not isinstance(item, dict):
            continue
        if (item.get("codexErrorInfo") == "usageLimitExceeded"
            or item.get("codex_error_info") == "usage_limit_exceeded"
            or item.get("rateLimitReachedType") in ("workspace_member_credits_depleted", "workspace_owner_credits_depleted")
            or item.get("rate_limit_reached_type") in ("workspace_member_credits_depleted", "workspace_owner_credits_depleted")
            or item.get("message") in (
                "Your workspace is out of credits. Ask your workspace owner to refill in order to continue.",
                "Your workspace is out of credits. Add credits to continue.")):
            return True
    return False


def routing_rules():
    try:
        rules = json.loads((INDEX.parent/"failover.json").read_text())
    except FileNotFoundError:
        return {}
    if not isinstance(rules, dict):
        raise ValueError("Regras inválidas")
    return rules


def fixed_profiles(scope, rules):
    # An explicit empty project list requests automatic routing even with global pins.
    return [*rules.get("prefer:"+scope, []), *rules.get(scope, rules.get("*", []))]


def priority(scope, keys, rules):
    ids = list(keys)
    ordered = [*fixed_profiles(scope, rules), *ids]
    return list(dict.fromkeys(k for k in ordered if k in ids and k!="@active")) or ids


def weekly_usage(row, now):
    if row.get("stale") or row.get("connected") is False:
        return 101
    windows = [w for w in row.get("limits") or [] if not w.get("resetsAt") or w["resetsAt"] > now]
    if any((w.get("usedPercent") or 0) >= 100 for w in windows):
        return 102
    for w in windows:
        used = w.get("usedPercent")
        if w.get("windowDurationMins") == 10080 and type(used) in (int,float) and 0 <= used < 100:
            return used
    return 101


class QuotaOrder:
    """Probe the best known balance first, reconsidering it after a live read."""
    def __init__(self, scope, homes, rows, usage, last_used):
        rules = routing_rules()
        self.pending = priority(scope, homes, rules)
        self.fixed = set(fixed_profiles(scope, rules))
        self.usage = usage
        self.last_used = last_used
        self.rows = {a["id"]:a for a in rows}
        self.checked = set()
        self.rank = {k:i for i,k in enumerate(self.pending)}

    def score(self, key):
        row = self.rows.get(key, {})
        live = self.usage.get(key)
        if live and live["at"] >= (row.get("at") or 0):
            row = live
        if key in self.fixed:
            return (-1, 0, self.rank[key])
        return (weekly_usage(row, time.time()), self.last_used.get(key, 0), self.rank[key])

    def __iter__(self):
        while self.pending:
            key = min(self.pending, key=self.score)
            self.pending.remove(key)
            yield key

    def defer(self, key, report):
        bucket = report.get("rateLimits") or {}
        windows = [bucket[w] for w in ("primary","secondary") if bucket.get(w)]
        if not any(w.get("windowDurationMins")==10080 for w in windows):
            return False
        live = dict(at=int(time.time()*1000), limits=windows)
        quota = self.rows.get(key, {}).get("quotaId")
        self.usage[key] = live
        if quota:
            for other, row in self.rows.items():
                if row.get("quotaId") == quota:
                    self.usage[other] = live
        # At most one retry per profile, even if balances keep changing.
        if key not in self.fixed and key not in self.checked and any(self.score(k)<self.score(key) for k in self.pending):
            self.checked.add(key)
            self.pending.append(key)
            return True
        return False


def rollout_key(path, tid):
    """Codex names a replacement rollout after both the chat and its new history ID."""
    name = path.name.removesuffix(".zst")
    if not name.endswith(".jsonl"):
        raise ValueError("Histórico indisponível")
    stem = name[:-6]
    if stem.endswith("-" + tid):
        return tid
    prefix, _, key = stem.rpartition("_")
    if not prefix.endswith("-" + tid) or str(uuid.UUID(key)) != key or key == tid:
        raise ValueError("Histórico indisponível")
    return key


def history_snapshot(root, path, tid, output, seen, boundary=None):
    """Write the visible history, excluding turns removed by thread/revert.

    A base offset counts uncompressed bytes in one file. Its ordinal counts
    records across the entire chain, including each segment's metadata line.
    """
    path = path.resolve(strict=True)
    key = rollout_key(path, tid)
    if not path.is_relative_to(root) or not path.is_file() or key in seen or len(seen) >= 64:
        raise ValueError("Histórico inválido")
    seen.add(key)
    before = path.stat()
    opener = open
    if path.suffix == ".zst":
        from compression import zstd
        opener = zstd.open
    with opener(path, "rb") as stream:
        header = stream.readline()
        meta = json.loads(header)
        payload = meta.get("payload") if isinstance(meta, dict) else None
        if not isinstance(payload, dict) or meta.get("type") != "session_meta" or payload.get("id") != tid:
            raise ValueError("Histórico divergente")
        base = payload.get("history_base")
        ordinal = 0
        if base is not None:
            if not isinstance(base, dict) or payload.get("history_mode") != "paginated":
                raise ValueError("Base de histórico inválida")
            parent = base.get("thread_id")
            offset = base.get("end_byte_offset")
            end = base.get("end_ordinal_exclusive")
            if (not isinstance(parent, str) or str(uuid.UUID(parent)) != parent or parent in seen
                    or type(offset) is not int or offset <= 0 or type(end) is not int or end <= 0):
                raise ValueError("Base de histórico inválida")
            # Never search for an unrelated chat, even if its UUID is in the header.
            suffix = "-" + tid + ("" if parent == tid else "_" + parent) + ".jsonl"
            matches = [p for p in root.rglob("*" + suffix + "*")
                       if p.name.endswith((suffix, suffix+".zst"))]
            if len(matches) != 1 or matches[0].is_symlink():
                raise ValueError("Base de histórico ausente ou ambígua")
            history_snapshot(root, matches[0], tid, output, seen, (offset, end))
            ordinal = end
        else:
            output.write(header)
        ordinal += 1
        if boundary:
            offset, end = boundary
            size = len(header)
            while size < offset:
                line = stream.readline()
                if not line or not line.endswith(b"\n"):
                    raise ValueError("Base de histórico incompleta")
                size += len(line)
                ordinal += 1
                output.write(line)
            if size != offset or ordinal != end:
                raise ValueError("Limites de histórico divergentes")
        else:
            shutil.copyfileobj(stream, output)
    after = path.stat()
    if (not header.endswith(b"\n") or not os.path.samestat(before, after)
            or after.st_size != before.st_size or after.st_mtime_ns != before.st_mtime_ns):
        raise ValueError("Histórico em uso")


class HistoryConflict(FileExistsError):
    """This destination cannot accept the conversation. No history was written."""


def stage_history(home, destination, path, tid):
    """Only append to an existing rollout after verifying its entire visible prefix."""
    if str(uuid.UUID(tid)) != tid:
        raise ValueError("ID inválido")
    root = home.resolve()/"sessions"
    source = Path(path)
    if not source.exists() and Path(str(source)+".zst").is_file():
        source = Path(str(source)+".zst")
    relative = source.resolve(strict=True).relative_to(root)
    if relative.suffix == ".zst":
        relative = relative.with_suffix("")
    dest = destination.resolve()/"sessions"
    target = dest/relative
    # Codex rejects a fresh path if this profile has already indexed the thread.
    if (destination/"state_5.sqlite").is_file():
        with contextlib.closing(database(destination)) as db:
            row = db.execute("select rollout_path,archived from threads where id=?", (tid,)).fetchone()
        if row:
            target = Path(row[0])
            if row[1] or not target.is_file() or target.suffix != ".jsonl":
                raise ValueError("Destino indisponível")
    if target.is_symlink() or not target.resolve().is_relative_to(dest):
        raise ValueError("Destino inválido")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent) as tmp:
        history_snapshot(root, source, tid, tmp, set())
        tmp.seek(-1, 2)
        if tmp.read() != b"\n":
            raise ValueError("Histórico em uso")
        try:
            os.link(tmp.name, target)
            return target
        except FileExistsError:
            if target.is_symlink() or not target.is_file():
                raise
        prior = target.stat()
        with tempfile.TemporaryFile(dir=target.parent) as visible:
            try:
                history_snapshot(dest, target, tid, visible, set())
            except (ValueError, FileNotFoundError) as exc:
                raise HistoryConflict("Histórico de destino incompatível") from exc
            visible.seek(0)
            tmp.seek(0)
            while chunk := visible.read(1024*1024):
                if tmp.read(len(chunk)) != chunk:
                    raise HistoryConflict("Histórico divergente")
            if not visible.tell() or visible.tell() == os.fstat(tmp.fileno()).st_size:
                raise HistoryConflict("Histórico já existente")
        # Preserve the destination's own segment header and database offsets.
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as updated:
            try:
                with target.open("rb") as old:
                    shutil.copyfileobj(old, updated)
                    old.seek(-1, 2)
                    if old.read() != b"\n":
                        raise HistoryConflict("Histórico incompleto")
                shutil.copyfileobj(tmp, updated)
                updated.flush()
                now = target.stat()
                if not os.path.samestat(now, prior) or now.st_size != prior.st_size or now.st_mtime_ns != prior.st_mtime_ns:
                    raise HistoryConflict("Histórico em uso")
                os.replace(updated.name, target)
            finally:
                Path(updated.name).unlink(missing_ok=True)
    return target


def turn_options(params, defaults):
    settings = (params.get("collaborationMode") or {}).get("settings") or {}
    return dict(model=settings.get("model") or params.get("model") or defaults.get("model"),
                effort=settings.get("reasoning_effort") or params.get("effort") or defaults.get("effort"),
                serviceTier=params.get("serviceTier", defaults.get("serviceTier")))


def apply_preferences(key, home, params, baseline, restore):
    # Build a fresh turn for each destination. Retries always retain the original client input.
    try:
        pref = json.loads(INDEX.with_name("model-preferences.json").read_text()).get(key,{})
        if not isinstance(pref,dict) or not all(isinstance(v,str) for v in pref.values()):
            pref = {}
    except (OSError, ValueError, AttributeError):
        pref = {}
    effective = baseline.copy()
    effective["serviceTier"] = params.get("serviceTierForTurn") or baseline["serviceTier"]
    changed = set()
    if pref and isinstance(home, Path):
        catalog = model_catalog(home)
        model = pref.get("model")
        if model in catalog:
            effective["model"] = model
            changed.add("model")
        caps = catalog.get(effective["model"])
        if caps:
            efforts = caps["efforts"]
            if pref.get("effort") in efforts:
                effective["effort"] = pref["effort"]
                changed.add("effort")
            elif model in catalog and efforts and baseline["effort"] and baseline["effort"] not in efforts:
                effective["effort"] = efforts[-1]
                changed.add("effort")
            speed = pref.get("speed")
            if speed == "standard" or speed in caps["tiers"]:
                effective["serviceTier"] = None if speed == "standard" else speed
                changed.add("serviceTier")
            elif model in catalog and effective["serviceTier"] not in caps["tiers"]:
                effective["serviceTier"] = None
                changed.add("serviceTier")
    outgoing = dict(params)
    # The wire protocol uses "default" for a per-turn Standard override.
    # Leave the thread tier intact so the next account can inherit it.
    if "serviceTier" in changed:
        outgoing["serviceTierForTurn"] = effective["serviceTier"] or "default"
        changed.remove("serviceTier")
    for field in changed | restore:
        if baseline[field] is not None or field in changed:
            outgoing[field] = effective[field] if field in changed else baseline[field]
    mode = params.get("collaborationMode")
    if mode and mode.get("settings"):
        settings = mode["settings"].copy()
        for field, name in (("model","model"),("effort","reasoning_effort")):
            if field in changed | restore and effective[field] is not None:
                settings[name] = effective[field]
        outgoing["collaborationMode"] = dict(mode,settings=settings)
    return outgoing, effective, changed


class Failover:
    pause = None
    repeat_handoff = False
    repeat_rejection = False

    # Each generator suspends on a single private RPC. Other Desktop traffic keeps flowing.
    def __init__(self, bridge):
        self.bridge = bridge
        self.last_used = {}
        self.balances = getattr(bridge, "usage", {})
        self.waiting = {}
        self.busy = set()
        self.pending = {}
        self.active = {}
        self.options = {}
        self.client_options = {}
        self.overrides = {}
        self.scopes = {}
        self.cancelled = set()
        self.moving = {}
        self.retries = set()
        self.partial = {}
        self.departed = {}
        self.handoff = {}
        self.quota_pending = set()
        self.prefix = "vg-quota-" + uuid.uuid4().hex + "-"
        self.serial = 0

    def token(self):
        self.serial += 1
        return self.prefix + str(self.serial)

    def advance(self, job, result=None):
        while True:
            try:
                key, method, params = job.send(result)
            except StopIteration:
                return
            rid = self.token()
            try:
                send(self.bridge.server(key), dict(id=rid, method=method, params=params))
            except OSError:
                result = None
                continue
            self.waiting[key, rid] = (job, time.monotonic() + 12)
            return

    def expire(self, disconnected=None):
        if disconnected is not None:
            for table in (self.pending, self.active):
                for token in list(table):
                    if token[0] == disconnected:
                        entry = table.pop(token)
                        tid = entry[0]["params"]["threadId"]
                        self.partial.pop(token, None)
                        self.quota_pending.discard(tid)
                        self.retries.discard(entry[0]["id"])
                        self.end_handoff(tid, "A conexão com a reserva foi encerrada.")
        for (key, rid), (job, until) in list(self.waiting.items()):
            if key == disconnected or time.monotonic() >= until:
                del self.waiting[key, rid]
                self.advance(job)

    def submit(self, key, msg):
        tid = msg["params"]["threadId"]
        if tid in self.busy:
            self.fail(msg, "Já há uma troca em andamento neste chat.")
            return
        self.busy.add(tid)
        self.advance(self.route(key, msg))

    def forward(self, key, msg, retried=False, moved=False):
        rid = msg["id"]
        params = msg["params"]
        tid = params["threadId"]
        baseline = turn_options(params, self.client_options.get(tid, self.options.get(tid,{})))
        outgoing, effective, changed = apply_preferences(key, self.bridge.catalog.homes.get(key),
            params, baseline, set(baseline) if moved else self.overrides.get(tid,set()))
        send(self.bridge.server(key), dict(msg,params=outgoing))
        self.last_used[key] = time.time_ns() // 1000
        self.pending[key, rid] = (msg, retried, baseline, effective, changed)
        self.bridge.requests[key, rid] = "turn/start"

    def end_handoff(self, tid, reason):
        state = self.handoff.pop(tid, None)
        if state is None:
            return
        turn = dict(state["turn"], status="failed", error=dict(message=reason, codexErrorInfo=None, additionalDetails=None, misalignment=None))
        send(sys.stdout, dict(method="error", params=dict(threadId=tid, turnId=turn["id"],
             willRetry=False, error=turn["error"])))
        send(sys.stdout, dict(method="turn/completed", params=dict(threadId=tid, turn=turn)))
        send(sys.stdout, dict(method="thread/status/changed", params=dict(threadId=tid,status=dict(type="idle"))))

    def client_request(self, method, p):
        state = self.handoff.get(p.get("threadId"))
        if state and state.get("new") and method in ("turn/interrupt", "turn/steer"):
            for field in ("turnId", "expectedTurnId"):
                if p.get(field) == state["turn"]["id"]:
                    p[field] = state["new"]

    def relay(self, key, method, p, state):
        # Keep the client on its original turn while the server uses a new one.
        if method == "thread/status/changed":
            return key != state.get("server") or (p.get("status") or {}).get("type") != "active"
        if key != state.get("server"):
            return method in ("thread/closed","thread/unsubscribed","thread/started","turn/completed","error")
        if method == "turn/started":
            return (p.get("turn") or {}).get("id") == state["new"]
        if p.get("turnId") != state["new"]:
            return False
        original = state["turn"]["id"]
        if p.get("turnId") == state["new"]:
            p["turnId"] = original
        item = p.get("item") or {}
        if item.get("type") == "userMessage" and not state.get("input_done"):
            state["input_done"] = method == "item/completed"
            return True
        part = state.get("partial")
        if part and item.get("type") == "agentMessage" and method == "item/started":
            state["merge"] = item["id"]
            return True
        if part and state.get("merge"):
            if method == "item/agentMessage/delta" and p.get("itemId") == state["merge"]:
                p["itemId"] = part["id"]
            if method == "item/completed" and item.get("id") == state["merge"]:
                item["id"] = part["id"]
                item["text"] = part["text"] + item["text"]
                state.pop("partial")
        return False

    def fail(self, msg, reason):
        if msg["id"] in self.retries:
            self.retries.discard(msg["id"])
            self.end_handoff(msg["params"]["threadId"], reason)
        else:
            send(sys.stdout, dict(id=msg["id"], error=dict(code=-32001, message="VibeGateway: "+reason)))

    def observe(self, key, msg):
        method, rid = msg.get("method"), msg.get("id")
        p = msg.get("params") or {}
        tid = p.get("threadId") or (p.get("thread") or {}).get("id")
        if not method:
            waiter = self.waiting.pop((key, rid), None)
            if waiter:
                self.advance(waiter[0], msg.get("result"))
                return True
            sent = self.pending.pop((key, rid), None)
            if sent:
                request, retried, baseline, effective, changed = sent
                tid = request["params"]["threadId"]
                turn = (msg.get("result") or {}).get("turn") or {}
                if turn.get("id"):
                    self.active[key, tid, turn["id"]] = (request, retried)
                    if rid in self.retries:
                        self.handoff[tid].update(server=key, new=turn["id"])
                    self.client_options[tid] = baseline
                    self.overrides[tid] = changed
                    self.bridge.accepted(key, tid, effective)
                elif quota_error(msg.get("error")) and (not retried or self.repeat_rejection or self.repeat_handoff and rid in self.retries):
                    self.bridge.requests.pop((key, rid), None)
                    self.busy.add(tid)
                    self.advance(self.route(key, request, forced=True))
                    return True
                if rid in self.retries:
                    self.bridge.requests.pop((key, rid), None)
                    if not turn.get("id"):
                        self.fail(request, "A nova conta recusou a continuação.")
                    self.retries.discard(rid)
                    return True
            return isinstance(rid, str) and rid.startswith(self.prefix)
        state = self.handoff.get(tid)
        token = (key, tid, p.get("turnId"))
        if state:
            if self.relay(key, method, p, state):
                return True
        if token in self.active and (self.repeat_handoff or not state and not self.active[token][1]):
            if method == "error" and quota_error(p.get("error")) and not p.get("willRetry"):
                self.quota_pending.add(tid)
                return True
            if method == "item/agentMessage/delta":
                if token not in self.partial:
                    # Keep the prefix immutable for the final merged item.
                    prefix = (state or {}).get("partial")
                    self.partial[token] = dict(prefix) if prefix else dict(id=p["itemId"], text="")
                part = self.partial[token]
                part["text"] += p["delta"]
            if method == "item/completed" and (p.get("item") or {}).get("type") == "agentMessage":
                self.partial.pop(token, None)
        if tid in self.quota_pending and method == "thread/status/changed":
            return True
        if method == "thread/closed" and (tid in self.moving or self.bridge.live.get(tid, key) != key):
            return True
        if method == "thread/started" and tid in self.moving:
            return True
        if method == "turn/completed":
            turn = p.get("turn") or {}
            token = (key, tid, turn.get("id"))
            sent = self.active.pop(token, None)
            part = self.partial.pop(token, None)
            self.quota_pending.discard(tid)
            if state and state.get("server") == key and state.get("new") == turn.get("id"):
                turn["id"] = state["turn"]["id"]
                turn["startedAt"] = state["turn"].get("startedAt")
                self.handoff.pop(tid)
                if not self.repeat_handoff:
                    return False
                part = part or state.get("partial")
            if (sent and (self.repeat_handoff or not sent[1]) and turn.get("status") == "failed"
                    and quota_error(turn.get("error")) and tid not in self.busy):
                # The first input is already persisted. Resume from it without replaying tools.
                params = dict(sent[0]["params"])
                params.pop("toolOutput", None)
                params["input"] = [dict(type="text", text="Continue a tarefa interrompida pela cota a partir do último passo registrado. Confira o estado antes de repetir qualquer ação.", text_elements=[])]
                if part:
                    params["input"][0]["text"] += (
                        " A resposta foi cortada. Continue exatamente após o último caractere mostrado, "
                        "sem repetir o trecho, sem preâmbulo e sem mudar o formato. "
                        "O final do texto já exibido é este dado JSON: " + json.dumps(part["text"][-4096:],ensure_ascii=False))
                self.handoff[tid] = dict(turn=dict(turn), partial=part)
                request = dict(id=self.token(), method="turn/start", params=params)
                self.retries.add(request["id"])
                self.busy.add(tid)
                self.advance(self.route(key, request, forced=True))
                return True
        return False

    def scope(self, tid, row):
        cat = self.bridge.catalog
        if tid in self.scopes:
            return self.scopes[tid]
        chat = cat.chats.get(tid)
        group = chat["project"] if chat else cat.by_id.get(row.get("projectId"))
        cwd = row.get("cwd") or (chat or {}).get("cwd")
        if group is None and cwd:
            folder = Path(cwd).resolve()
            matches = [(len(root.parts), i) for i, project in cat.projects.items()
                       for entry in project["roots"] if folder.is_relative_to(root := Path(entry["path"]))]
            if matches:
                group = max(matches)[1]
        return "project:" + cat.projects[group]["name"] if group is not None else "unassigned"

    @staticmethod
    def available_home(home):
        return home.is_dir()

    @staticmethod
    def can_receive(home, tid):
        if not (home/"state_5.sqlite").is_file():
            return False
        try:
            with contextlib.closing(database(home)) as db:
                row = db.execute("select rollout_path,archived from threads where id=?",(tid,)).fetchone()
                return not row or (not row[1] and Path(row[0]).is_file())
        except sqlite3.Error:
            return False

    copy_history = staticmethod(stage_history)

    def excluded_profiles(self, skip, reservation):
        return {skip} if skip else set()

    def candidates(self, scope, skip=None, *, reservation=None):
        homes = self.bridge.catalog.homes
        rows = json.loads(INDEX.read_text())["accounts"] if INDEX.exists() else []
        quotas = {a["id"]:a.get("quotaId") for a in rows}
        excluded = self.excluded_profiles(skip, reservation)
        exhausted = bool(excluded) or bool(self.pause and reservation and reservation[0] == "turn" and reservation[1] in self.delays)
        offered = False
        empty = {quotas[k] for k in excluded if quotas.get(k)}
        order = QuotaOrder(scope, homes, rows, self.balances, self.last_used)
        for key in order:
            if key in excluded or quotas.get(key) in empty or not self.available_home(homes[key]):
                continue
            report = yield key, "account/rateLimits/read", dict(excludeResetCreditDetails=True)
            state = quota_state(report)
            exhausted |= state == "empty"
            if state=="empty" and getattr(self.bridge,"client",None) and self.bridge.client.enabled:
                self.bridge.client.observe(key,report)
            if state=="empty" and quotas.get(key):
                empty.add(quotas[key])
            if state=="available" and not order.defer(key, report):
                offered = True
                yield key, None, None
        return exhausted and not offered

    def start(self, msg, owner, scope):
        try:
            checks = self.candidates(scope, reservation=("start", msg["id"]))
            result = None
            while True:
                key,method,params = checks.send(result)
                if method is None:
                    self.bridge.dispatch(key,msg,scope)
                    return
                result = yield key,method,params
        except StopIteration:
            self.fail(msg,"Nenhum perfil com saldo confirmado.")
        except (ValueError,KeyError,TypeError,OSError):
            self.fail(msg,"Não foi possível consultar a ordem dos perfis.")

    def unavailable(self, source, msg):
        self.fail(msg, "Nenhum perfil disponível com saldo e histórico compatível.")

    def wait_release(self, source, tid):
        yield from ()

    def restore_source(self, source, tid, path):
        self.moving[tid] = source
        resumed = yield source, "thread/resume", dict(self.options.get(tid, {}), threadId=tid, excludeTurns=True)
        thread = (resumed or {}).get("thread") or {}
        if thread.get("id") != tid or thread.get("path") != path:
            raise ValueError("Retomada da origem recusada")
        self.departed.pop((source,tid), None)
        if tid in self.cancelled:
            raise ValueError("Cancelado")

    def route(self, source, msg, forced=False):
        tid = msg["params"]["threadId"]
        bridge = self.bridge
        homes = bridge.catalog.homes
        released = False
        try:
            options = self.options.get(tid,{})
            scope = self.scope(tid,options)
            checks = self.candidates(scope,source if forced else None, reservation=("turn", tid))
            result = None
            row = None
            while True:
                try:
                    key,method,params = checks.send(result)
                except StopIteration as done:
                    if released:
                        released = False
                        yield from self.restore_source(source, tid, row["path"])
                    if done.value and self.pause and tid not in self.cancelled:
                        yield from self.pause(source, msg)
                        return
                    break
                if tid in self.cancelled:
                    raise ValueError("Cancelado")
                if method:
                    result = yield key,method,params
                    continue
                result = None
                if key==source:
                    if released:
                        released = False
                        yield from self.restore_source(source, tid, row["path"])
                    self.forward(source,msg)
                    return
                if not self.can_receive(homes[key],tid):
                    continue
                if row is None:
                    result = yield source,"thread/read",dict(threadId=tid,includeTurns=False)
                    row = (result or {}).get("thread") or {}
                    if row.get("id")!=tid or not row.get("path") or (row.get("status") or {}).get("type")=="active":
                        raise ValueError("Histórico em uso")
                other = yield key,"account/read",dict(refreshToken=False)
                if not other or not other.get("userId") or (other.get("account") or {}).get("type")!="chatgpt":
                    continue
                if tid in self.cancelled:
                    raise ValueError("Cancelado")
                if (key,tid) in self.departed:
                    # A just-unsubscribed Codex process can still own the writer.
                    loaded = yield key,"thread/loaded/list",{}
                    if loaded is None or tid in loaded.get("data",[]) or loaded.get("nextCursor"):
                        continue
                if tid in self.cancelled:
                    raise ValueError("Cancelado")
                self.moving[tid] = key
                # Keep the source detached across rejected destinations. Only a
                # confirmed conflict before resume is safe to retry elsewhere.
                if not released:
                    stopped = yield source, "thread/unsubscribe", dict(threadId=tid)
                    if not stopped or stopped.get("status") not in ("unsubscribed","notLoaded"):
                        raise ValueError("Chat em uso")
                    released = True
                    self.departed[source,tid] = True
                    if tid in self.cancelled:
                        raise ValueError("Permissão alterada")
                    yield from self.wait_release(source, tid)
                    if tid in self.cancelled:
                        raise ValueError("Cancelado")
                try:
                    target = self.copy_history(homes[source], homes[key], row["path"], tid)
                except HistoryConflict:
                    continue
                options = self.options.get(tid, {})
                resumed = yield key, "thread/resume", dict(options, threadId=tid, path=str(target), excludeTurns=True)
                new = (resumed or {}).get("thread") or {}
                if new.get("id") != tid or new.get("path") != str(target):
                    raise ValueError("Retomada recusada")
                released = False
                self.departed.pop((key,tid),None)
                bridge.live[tid] = key
                bridge.dirty = True
                self.scopes[tid] = scope
                if tid in self.cancelled:
                    raise ValueError("Cancelado")
                self.forward(key, msg, retried=forced, moved=True)
                return
            self.unavailable(source, msg)
        except (ValueError, KeyError, OSError, sqlite3.Error, TypeError):
            if released:
                yield source, "thread/resume", dict(self.options.get(tid, {}), threadId=tid, excludeTurns=True)
            self.fail(msg, "Não foi possível confirmar a retomada. Confira o histórico antes de reenviar.")
        finally:
            self.cancelled.discard(tid)
            self.busy.discard(tid)
            self.moving.pop(tid, None)


class WaitingQuota(Failover):
    # A fresh limits/read can still report 96-99% immediately after a
    # definitive workspace credit error. Exclude rejected buckets until the next scheduled scan.
    repeat_handoff = True
    repeat_rejection = True

    def __init__(self, bridge):
        super().__init__(bridge)
        self.rejected = {}
        self.paused = {}
        self.delays = {}
        self.scanning = set()

    def excluded_profiles(self, skip, reservation):
        if not reservation or reservation[0] != "turn":
            return super().excluded_profiles(skip, reservation)
        tid = reservation[1]
        if skip:
            self.rejected.setdefault(tid, set()).add(skip)
        else:
            self.rejected.pop(tid, None)
        return set(self.rejected.get(tid, ()))

    def observe(self, key, msg):
        consumed = super().observe(key, msg)
        if self.rejected or self.delays:
            live = self.busy | self.handoff.keys() | self.paused.keys() | {tid for _, tid, _ in self.active}
            live.update(entry[0]["params"]["threadId"] for entry in self.pending.values())
            for table in (self.rejected, self.delays):
                for tid in table.keys() - live:
                    table.pop(tid)
        return consumed

    def pause(self, source, msg):
        yield from ()
        tid = msg["params"]["threadId"]
        delay = self.delays.get(tid, 10)
        self.delays[tid] = min(delay * 2, 60)
        self.paused[tid] = (time.monotonic() + delay, source, msg)
        self.rejected.pop(tid, None)

    def expire(self, disconnected=None):
        super().expire(disconnected)
        for tid, (deadline, source, msg) in list(self.paused.items()):
            if source == disconnected:
                del self.paused[tid]
                self.fail(msg, "A conexão do chat em espera foi encerrada.")
            elif time.monotonic() >= deadline:
                del self.paused[tid]
                self.busy.add(tid)
                self.advance(self.route(source, msg))

    def route(self, source, msg, forced=False):
        tid = msg["params"]["threadId"]
        self.scanning.add(tid)
        try:
            yield from super().route(source, msg, forced)
        finally:
            self.scanning.discard(tid)

    def fail(self, msg, reason):
        tid = msg["params"].get("threadId")
        self.delays.pop(tid, None)
        if tid in self.cancelled and tid in self.handoff:
            self.interrupted(tid, msg)
        else:
            super().fail(msg, reason)

    def interrupted(self, tid, msg):
        self.retries.discard(msg["id"])
        turn = dict(self.handoff.pop(tid)["turn"], status="interrupted", error=None)
        send(sys.stdout, dict(method="turn/completed", params=dict(threadId=tid, turn=turn)))
        send(sys.stdout, dict(method="thread/status/changed", params=dict(threadId=tid,status=dict(type="idle"))))

    def handle_wait(self, msg, tid):
        if tid not in self.paused and not (tid in self.scanning and (tid in self.delays or tid in self.handoff)):
            return False
        method = msg.get("method")
        if method in ("turn/start", "turn/steer"):
            self.bridge.error(msg["id"])
            return True
        if method in ("turn/interrupt", "thread/unsubscribe", "thread/archive"):
            state = self.handoff.get(tid)
            if method == "turn/interrupt" and state and msg["params"].get("turnId",state["turn"]["id"]) != state["turn"]["id"]:
                self.bridge.error(msg["id"])
                return True
            if tid in self.paused:
                _, _, request = self.paused.pop(tid)
                self.delays.pop(tid, None)
                if state:
                    self.interrupted(tid, request)
                else:
                    self.fail(request, "Espera cancelada.")
            else:
                self.cancelled.add(tid)
            if method == "turn/interrupt":
                if "id" in msg:
                    send(sys.stdout, dict(id=msg["id"], result={}))
                return True
        return False
