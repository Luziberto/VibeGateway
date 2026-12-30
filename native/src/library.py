"""Index registered Codex homes without moving sessions or credentials."""
from collections import Counter
import time
import concurrent.futures
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")
INDEX = DATA/"vibegateway-native"/"library.json"
# Only the three known Bridge probes. Never match a user's chat by its title.
TESTS = {
    "01a2c366-aeb0-7c50-9231-79c626ebcc31",
    "01a2c3bd-b8c1-7b41-9927-b39570dbecbc",
    "01a2c3c9-be3e-7ad1-b555-a9acfba10efc",
}
CLI = "/usr/lib/chatgpt/resources/codex"


def registry():
    path = CONFIG/"vibegateway-native/profiles.json"
    if path.exists():
        return json.loads(path.read_text())
    return {"profiles":[{"id":"chatgpt-default","name":"Codex","home":str(Path.home()/".codex")}]}


def sources(settings=None):
    ids, homes = set(), set()
    for profile in (registry() if settings is None else settings)["profiles"]:
        key = profile["id"]
        if not isinstance(key,str) or not key or key in (".","..") or "/" in key or key in ids or key.startswith("@"):
            raise ValueError("Identificador de perfil inválido ou repetido")
        home = Path(profile["home"]).expanduser()
        if not home.is_absolute() or home.resolve() in homes:
            raise ValueError("Use uma pasta absoluta e exclusiva para cada perfil")
        ids.add(key)
        homes.add(home.resolve())
        yield key, profile.get("name") or key, home.resolve()


def clean_label(value, data, key):
    label = " ".join(value.split())
    if not label or len(label)>48 or "@" in label or any(
        p.get("label","").casefold()==label.casefold() for p in data["profiles"] if p["id"]!=key
    ):
        raise ValueError("Nome inválido ou já utilizado.")
    return label


def rename_profile(request):
    import fcntl
    folder = CONFIG/"vibegateway-native"
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (folder/"profiles.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = registry()
        key = request["id"]
        profile = next(p for p in data["profiles"] if p["id"]==key)
        profile["label"] = clean_label(request["label"],data,key)
        with tempfile.NamedTemporaryFile("w",dir=folder,delete=False) as f:
            json.dump(data,f,indent=2)
        os.replace(f.name, folder/"profiles.json")
        return True


def register_profile(key, directory, *, signed_in=False, label=None):
    import fcntl
    home = Path(directory).expanduser().resolve(strict=True)
    if not home.is_dir():
        raise ValueError("Pasta do Codex inválida")
    if signed_in:
        row = account((key,key,home))
        if not row["connected"]:
            sys.exit(3)
    folder = CONFIG/"vibegateway-native"
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (folder/"profiles.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = registry()
        entry = dict(id=key,home=str(home))
        if label is not None:
            entry["label"] = clean_label(label,data,key)
        data["profiles"].append(entry)
        list(sources(data))
        with tempfile.NamedTemporaryFile("w",dir=folder,delete=False) as f:
            json.dump(data,f,indent=2)
        try:
            if signed_in:
                catalog = json.loads(INDEX.read_text()) if INDEX.exists() else dict(accounts=[],projects=[],chats=[])
                for old in catalog["accounts"]:
                    if (row.get("quotaId") and row["quotaId"] == old.get("quotaId")) or (
                        old["name"].casefold() == row["name"].casefold()
                        and old.get("workspaceId") == row.get("workspaceId")):
                        sys.exit(4)
                catalog["accounts"].append(row)
                INDEX.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile("w",dir=INDEX.parent,delete=False) as out:
                    json.dump(catalog,out)
                target = folder/"profiles.json"
                previous = target.read_bytes() if target.exists() else None
                os.replace(f.name,target)
                try:
                    os.replace(out.name,INDEX)
                except Exception:
                    if previous is None:
                        target.unlink()
                    else:
                        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as backup:
                            backup.write(previous)
                        os.replace(backup.name,target)
                    raise
            else:
                os.replace(f.name,folder/"profiles.json")
        finally:
            Path(f.name).unlink(missing_ok=True)
            if "out" in locals():
                Path(out.name).unlink(missing_ok=True)


def remove_profile(key):
    """Unlink a registered profile without touching its Codex home or signing it out."""
    import fcntl
    folder = CONFIG/"vibegateway-native"
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (folder/"profiles.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = registry()
        if key not in {k for k,_,_ in sources(data)}:
            raise ValueError("Unknown profile")
        data["profiles"] = [p for p in data["profiles"] if p["id"] != key]
        catalog = json.loads(INDEX.read_text())
        catalog["accounts"] = [a for a in catalog["accounts"] if a["id"] != key]
        registered = {a["id"] for a in catalog["accounts"]}
        profiles = [s for s in sources(data) if s[0] in registered]
        catalog["projects"], catalog["chats"] = collect(profiles, projects_only=not catalog.get("chats"))
        updates = {INDEX:catalog}
        for root in (INDEX.parent,INDEX.parent/"ssh/debian-local/central"):
            rules = root/"failover.json"
            if rules.is_file():
                updates[rules] = {scope:[k for k in ids if k!=key]
                                  for scope,ids in json.loads(rules.read_text()).items()}
            remote = root/"library.json"
            if remote != INDEX and remote.is_file():
                cache = json.loads(remote.read_text())
                cache["accounts"] = [a for a in cache["accounts"] if a["id"] != key]
                updates[remote] = cache
        prefs = INDEX.with_name("model-preferences.json")
        if prefs.is_file():
            settings = json.loads(prefs.read_text())
            settings.pop(key,None)
            updates[prefs] = settings
        updates[folder/"profiles.json"] = data
        # Stage all writes before publishing, and restore earlier files on error.
        originals = {p:p.read_bytes() if p.exists() else None for p in updates}
        staged, written = {}, []
        try:
            for p,value in updates.items():
                with tempfile.NamedTemporaryFile("w",dir=p.parent,delete=False) as f:
                    staged[p] = Path(f.name)
                    json.dump(value,f,ensure_ascii=False)
            for p,path in staged.items():
                if originals[p] != (p.read_bytes() if p.exists() else None):
                    raise RuntimeError("Profile settings changed")
                os.replace(path,p)
                written.append(p)
        except Exception:
            for p in reversed(written):
                with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
                    f.write(originals[p])
                os.replace(f.name,p)
            raise
        finally:
            for path in staged.values():
                path.unlink(missing_ok=True)
    return True


def backup_dirs():
    yield DATA/"vibegateway-native/backups"
    for folder in registry().get("backupRoots",[]):
        root = Path(folder).expanduser()
        if root.is_absolute():
            yield root


def model_catalog(home):
    try:
        models = json.loads((home/"models_cache.json").read_text())["models"]
        return {m["slug"]: dict(name=m.get("display_name") or m["slug"],
                    efforts=[e["effort"] for e in m["supported_reasoning_levels"]],
                    tiers={t["id"]:t["name"] for t in m.get("service_tiers") or []})
                for m in models if m.get("visibility") == "list"}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def model_preferences(data):
    key = data["id"]
    if key not in {a["id"] for a in json.loads(INDEX.read_text())["accounts"]}:
        raise ValueError("Unknown profile")
    home = next(h for k, _, h in sources() if k == key)
    models = model_catalog(home)
    path = INDEX.with_name("model-preferences.json")
    saved = json.loads(path.read_text()) if path.exists() else {}
    if "values" in data:
        values = data["values"]
        if not isinstance(values, dict) or values.keys() - {"model","effort","speed"}:
            raise ValueError("Invalid fields")
        options = [models[values["model"]]] if "model" in values else models.values()
        if values and not any(("effort" not in values or values["effort"] in m["efforts"])
                and ("speed" not in values or values["speed"] == "standard" or values["speed"] in m["tiers"])
                for m in options):
            raise ValueError("Unsupported settings")
        if values:
            saved[key] = values
        else:
            saved.pop(key,None)
        with tempfile.NamedTemporaryFile("w",dir=path.parent,delete=False) as f:
            json.dump(saved,f)
        os.replace(f.name,path)
    return dict(models=models, values=saved.get(key,{}))


def database(home):
    return sqlite3.connect((home/"state_5.sqlite").as_uri()+"?mode=ro", uri=True)


def workspace_id(info):
    return ((info or {}).get("workspaceRouting") or {}).get("chatgptAccountId")

def quota_identity(info):
    user = (info or {}).get("userId")
    workspace = workspace_id(info)
    if user and workspace:
        import hashlib
        return hashlib.sha256(json.dumps([user,workspace]).encode()).hexdigest()

def account(source):
    key, name, home = source
    row = dict(id=key, name=name, connected=False)
    if not home.is_dir():
        return row
    env = dict(os.environ, CODEX_HOME=str(home))
    for k in ("OPENAI_API_KEY","CODEX_API_KEY","CODEX_ACCESS_TOKEN","CODEX_CLI_PATH"):
        env.pop(k, None)
    # Only the account name and plan leave the official client's response.
    requests = [
        dict(id=1, method="initialize", params={"clientInfo":{"name":"vibegateway","version":"0.5.0"},"capabilities":{"experimentalApi":True}}),
        dict(method="initialized"),
        dict(id=2, method="account/read", params={"refreshToken":False}),
    ]
    requests.append(dict(id=3,method="account/rateLimits/read",params={"excludeResetCreditDetails":True}))
    try:
        with subprocess.Popen([CLI,"app-server","--listen","stdio://"],cwd="/",env=env,
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True) as p:
            import threading
            timer = threading.Timer(20, p.kill)
            timer.start()
            try:
                for req in requests:
                    print(json.dumps(req), file=p.stdin, flush=True)
                    if "id" not in req:
                        continue
                    for line in p.stdout:
                        msg = json.loads(line)
                        if msg.get("id") == req["id"] and "method" not in msg:
                            break
                    else:
                        return row
                    if req["id"] == 2:
                        a = msg.get("result",{}).get("account") or {}
                        if a.get("type") == "chatgpt" and a.get("email"):
                            info = msg["result"]
                            row.update(name=a["email"], plan=a.get("planType"), connected=True,
                                       workspaceId=workspace_id(info),workspaceName=a.get("workspaceName"),
                                       quotaId=quota_identity(info))
                    if req["id"] == 3 and row["connected"]:
                        limits = msg.get("result",{}).get("rateLimits") or {}
                        row["limits"] = [{k: w.get(k) for k in ("usedPercent","windowDurationMins","resetsAt")}
                                         for w in (limits.get("primary"),limits.get("secondary"))
                                         if w and isinstance(w.get("usedPercent"),(int,float))]
                        row["at"] = int(time.time()*1000)
            finally:
                timer.cancel()
                p.terminate()
    except (OSError, ValueError):
        pass
    return row


def rollout(home, key, path):
    path = Path(path)
    if not any(path.is_relative_to(home/f) for f in ("sessions","archived_sessions")):
        raise ValueError("Arquivo fora da pasta de sessões")
    for p in (path, Path(str(path)+".zst")):
        if p.is_file() and p.resolve().is_relative_to(home.resolve()):
            return p
    for backup in sorted((p for root in backup_dirs() for p in root.glob("chats-*")), key=lambda p:p.name, reverse=True):
        p = backup/key/path.relative_to(home)
        if p.is_file() and p.resolve().is_relative_to(backup.resolve()):
            return p
    return None


def merge_projects(entries):
    # A multi-root project can link two groups already seen in other profiles.
    groups = []
    for key, pid, name, roots in entries:
        roots = {os.path.realpath(r) for r in roots if os.path.isabs(r)}
        name = " ".join(name.split())
        names = Counter([name]) if name else Counter()
        members = {(key, pid)}
        for group in groups[:]:
            same_name = name and any(n.casefold() == name.casefold() for n in group[0])
            if same_name or roots.intersection(group[1]):
                groups.remove(group)
                names.update(group[0])
                roots.update(group[1])
                members.update(group[2])
        groups.append((names, roots, members))

    projects, mapping = [], {}
    for names, roots, members in groups:
        folders = {Path(r).name for r in roots}
        name = max(names, key=lambda n: (n in folders, names[n], n), default="Sem nome")
        i = len(projects)
        projects.append(dict(id=i, name=name, aliases=sorted(set(names) - {name}),
                             roots=sorted(roots), accounts=sorted({key for key, _ in members})))
        for member in members:
            mapping[member] = i
    return projects, mapping


def collect(profiles, project_map=None, *, projects_only=False):
    entries, chats, assignments = [], {}, {}
    for key, _, home in profiles:
        if not (home/"state_5.sqlite").is_file():
            continue
        with contextlib.closing(database(home)) as db:
            db.execute("begin")
            for pid, name in db.execute("select id,name from projects order by position,id"):
                roots = [r[0] for r in db.execute("select path from project_roots where project_id=?", (pid,))]
                entries.append((key, pid, name, roots))
            if projects_only:
                continue
            rows = db.execute("""
                select id,coalesce(nullif(name,''),nullif(title,''),first_user_message),
                       rollout_path,updated_at,archived,project_id,cwd,created_at,
                       thread_source,source,updated_at_ms
                from threads""")
            for tid, title, path, updated, archived, pid, cwd, created, kind, source, ms in rows:
                if tid in TESTS:
                    continue
                f = rollout(home,key,path)
                chat = dict(id=tid, title=(title or "Sem título")[:180], account=key,
                            updated=updated, updatedMs=ms or updated*1000, created=created,
                            archived=bool(archived), project=pid, cwd=cwd,
                            internal=kind in ("guardian_review","subagent") or source.startswith('{"subagent":'),
                            available=bool(f), backup=bool(f and not f.is_relative_to(home)))
                if pid is not None:
                    assignments[tid] = (key, pid)
                old = chats.get(tid)
                if not old or (chat["available"],chat["updatedMs"]) > (old["available"],old["updatedMs"]):
                    chats[tid] = chat

    projects, mapping = merge_projects(entries)
    if project_map is not None:
        project_map.update(mapping)
    roots = {Path(r):p["id"] for p in projects for r in p["roots"]}
    for chat in chats.values():
        pid = mapping.get((chat["account"],chat["project"]))
        if pid is None:
            pid = mapping.get(assignments.get(chat["id"]))
        if pid is None and os.path.isabs(chat["cwd"]):
            cwd = Path(chat["cwd"]).resolve()
            for folder in (cwd, *cwd.parents):
                if folder != cwd and folder in (Path.home(),Path("/")):
                    continue
                if folder in roots:
                    pid = roots[folder]
                    chat["inferred"] = True
                    break
        chat["project"] = pid
        if pid is not None and chat["account"] not in projects[pid]["accounts"]:
            projects[pid]["accounts"].append(chat["account"])
    return projects, sorted(chats.values(),key=lambda c:(c["updatedMs"],c["id"]),reverse=True)


def refresh_quotas():
    # Refresh only the profiles already imported. Do not re-index projects or chats.
    if not INDEX.exists():
        return
    original = INDEX.read_bytes()
    data = json.loads(original)
    known = {key:(key,name,home) for key,name,home in sources()}
    rows = data["accounts"]
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        fresh = {r["id"]:r for r in pool.map(account,[known[r["id"]] for r in rows if r["id"] in known])}
    for i,old in enumerate(rows):
        row = fresh.get(old["id"])
        if not row or not row.get("connected"):
            rows[i] = dict(old,connected=False,stale=True)
        elif not row.get("limits") and old.get("name")==row.get("name") and old.get("workspaceId")==row.get("workspaceId"):
            rows[i] = {**old,**row,"stale":True}
            rows[i]["limits"] = old.get("limits",[])
            rows[i]["at"] = old.get("at")
        else:
            rows[i] = row
    with tempfile.NamedTemporaryFile("w",dir=INDEX.parent,delete=False) as out:
        json.dump(data,out,ensure_ascii=False)
    if INDEX.read_bytes()==original:
        os.replace(out.name,INDEX)
    else:
        os.unlink(out.name)


def build(*, projects_only=False):
    profiles = list(sources())
    projects, chats = collect(profiles, projects_only=projects_only)
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        accounts = list(pool.map(account, profiles))
    result = dict(accounts=accounts, projects=projects, chats=chats)
    INDEX.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w",dir=INDEX.parent,delete=False) as out:
        json.dump(result,out,ensure_ascii=False)
    os.replace(out.name, INDEX)
    print("Conversas visíveis",sum(not c["internal"] and not c["archived"] for c in chats),
          "internas",sum(c["internal"] for c in chats),
          "sem projeto",sum(c["project"] is None for c in chats))
    print("Perfis",len(accounts),"identificados",sum(a["connected"] for a in accounts),
          "e-mails distintos",len({a["name"].lower() for a in accounts if a["connected"]}),
          "com cotas",sum(bool(a.get("limits")) for a in accounts), "por pasta",sum(bool(c.get("inferred")) for c in chats), "projetos",len(projects),"chats",len(chats),"arquivados",sum(c["archived"] for c in chats),
          "sem arquivo",sum(not c["available"] for c in chats),"backup",sum(c["backup"] for c in chats))


def messages(path):
    if path.suffix == ".zst":
        from compression import zstd
        stream = zstd.open(path,"rb")
    else:
        stream = path.open("rb")
    with stream:
        for line in stream:
            if b'"response_item"' not in line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                if not line.endswith(b"\n"):
                    continue
                raise
            p = item.get("payload") or {}
            if item.get("type") != "response_item" or p.get("type") != "message" or p.get("role") not in ("user","assistant"):
                continue
            text = "\n".join(c["text"] for c in p.get("content",[]) if c.get("type") in ("input_text","output_text") and c.get("text"))
            if not text or text.startswith(("<environment_context>", "# AGENTS.md instructions", "<turn_aborted>", "<permissions instructions>")):
                continue
            yield dict(role=p["role"],text=text)


def read(tid):
    chat = next(c for c in json.loads(INDEX.read_text())["chats"] if c["id"] == tid)
    key = chat["account"]
    home = next(h for k,_,h in sources() if k == key)
    with contextlib.closing(database(home)) as db:
        path, = db.execute("select rollout_path from threads where id=?", (tid,)).fetchone()
    return list(messages(rollout(home,key,path)))


if __name__ == "__main__" and sys.argv[1:2] != ["desktop"]:
    if len(sys.argv) == 3 and sys.argv[1] == "client":
        key = sys.argv[2]
        imported = json.loads(INDEX.read_text())["accounts"]
        if not any(a["id"] == key for a in imported):
            sys.exit("Perfil não importado")
        home = next(h for k, _, h in sources() if k == key)
        if not home.is_dir():
            sys.exit("Perfil ausente")
        print(json.dumps(str(home.resolve())))
    elif len(sys.argv)==3 and sys.argv[1]=="warmup" and "warmup" in globals():
        warmup()
    elif sys.argv[1:] == ["rename-profile"]:
        print(json.dumps(rename_profile(json.load(sys.stdin))))
    elif sys.argv[1:] == ["remove-profile"]:
        print(json.dumps(remove_profile(json.load(sys.stdin)["id"])))
    elif sys.argv[1:] == ["model-preferences"]:
        print(json.dumps(model_preferences(json.load(sys.stdin))))
    elif sys.argv[1:] == ["quotas"]:
        refresh_quotas()
    elif len(sys.argv)==5 and sys.argv[1]=="register-login":
        register_profile(*sys.argv[2:4],signed_in=True,label=sys.argv[4])
    elif len(sys.argv)==4 and sys.argv[1]=="register":
        register_profile(*sys.argv[2:])
    elif sys.argv[1:] == ["projects"]:
        build(projects_only=True)
    elif sys.argv[1:] == ["import"]:
        build()
    elif len(sys.argv) == 3 and sys.argv[1] == "read":
        print(json.dumps(read(sys.argv[2]),ensure_ascii=False))
    else:
        sys.exit("Use import ou read ID")
