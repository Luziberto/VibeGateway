"""Weekly and five-hour quota probe. Embedded before library.py, which supplies the official client."""
WEEK = 7 * 86400
FIVE_HOURS = 5 * 3600
BASIC_MODELS = ("gpt-5.6-luna", "gpt-6-luna")

def preferred_model(home):
    try:
        models = json.loads((home / "models_cache.json").read_text())["models"]
        available = {m["slug"] for m in models if m.get("visibility") == "list"
                     and any(level.get("effort") == "low" for level in m["supported_reasoning_levels"])}
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return None
    return next((model for model in BASIC_MODELS if model in available), None)

def window(row, identity, duration):
    if not identity or row.get("quotaId") != identity or not row.get("connected") or row.get("stale"):
        return None
    return next((w for w in row.get("limits", []) if w.get("windowDurationMins")==duration // 60
                 and isinstance(w.get("resetsAt"), int)), None)

def floating(row, identity, duration):
    w = window(row, identity, duration)
    return (w and w.get("usedPercent")==0 and row.get("at")
            and abs(w["resetsAt"] - row["at"]/1000 - duration) <= 3
            and all(x.get("usedPercent",100)<100 for x in row["limits"]))

def ping(home, model):
    env = dict(os.environ, CODEX_HOME=str(home))
    for key in ("CODEX_CLI_PATH","CODEX_THREAD_ID","OPENAI_API_KEY","CODEX_API_KEY","CODEX_ACCESS_TOKEN"):
        env.pop(key,None)
    with tempfile.TemporaryDirectory() as cwd:
        result = subprocess.run([CLI,"exec","--model",model,"--ephemeral","--ignore-user-config","--ignore-rules",
            "--skip-git-repo-check","--sandbox","read-only","-c",'model_reasoning_effort="low"',
            "Responda apenas OK. Não use ferramentas."], env=env, cwd=cwd, timeout=90,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return result.returncode == 0 and result.stdout.strip()==b"OK"

def warm_one(source, identity, durations, enabled, record, model):
    first = account(source)
    candidates = [d for d in durations if floating(first, identity, d)]
    if not candidates:
        return
    time.sleep(8)
    second = account(source)
    before = {}
    for d in candidates:
        if floating(second, identity, d):
            reset = window(second, identity, d)["resetsAt"]
            if reset - window(first, identity, d)["resetsAt"] >= 5:
                before[d] = reset
    if not before or not enabled():
        return
    # Reserve all eligible windows atomically before a single shared ping.
    record({d: ("pending", int(time.time()) + d) for d in before}, model)
    try:
        ok = ping(source[2], model)
    except (OSError, subprocess.TimeoutExpired):
        ok = None
    time.sleep(8)
    first_after = account(source)
    time.sleep(8)
    second_after = account(source)
    results = {}
    for d, reset in before.items():
        a = window(first_after, identity, d)
        b = window(second_after, identity, d)
        if ok and a and b and reset <= a["resetsAt"] == b["resetsAt"] < time.time()+d-4:
            results[d] = ("confirmed", b["resetsAt"])
        else:
            results[d] = ("unconfirmed", int(time.time()) + d)
    record(results, model)

def warmup():
    import fcntl
    prefs = CONFIG/"vibegateway-native/preferences.json"
    def enabled():
        return (os.getppid()==int(sys.argv[2]) and prefs.is_file()
                and json.loads(prefs.read_text()).get("warmup") is True)
    if not INDEX.is_file() or not enabled():
        return
    with INDEX.with_name("warmup.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        path = INDEX.with_name("warmup.json")
        state = json.loads(path.read_text()) if path.exists() else {}
        known = {s[0]:s for s in sources()}
        seen = set()
        for row in json.loads(INDEX.read_text())["accounts"]:
            identity = row.get("quotaId")
            source = known.get(row["id"])
            if not enabled():
                break
            if not source or not identity or identity in seen:
                continue
            # Keep existing weekly records and their cooldowns intact.
            keys = {WEEK: identity, FIVE_HOURS: "5h:" + identity}
            due = [d for d, key in keys.items() if state.get(key, {}).get("until", 0) <= time.time()]
            if not due:
                continue
            model = preferred_model(source[2])
            if not model:
                continue
            seen.add(identity)
            def record(results, model):
                for d, (status, until) in results.items():
                    state[keys[d]] = dict(status=status, until=until, at=int(time.time()),
                                          model=model)
                with tempfile.NamedTemporaryFile("w",dir=path.parent,delete=False) as out:
                    json.dump(state,out)
                os.replace(out.name,path)
            def still_registered():
                return enabled() and source in list(sources())
            if still_registered():
                warm_one(source, identity, due, still_registered, record, model)
