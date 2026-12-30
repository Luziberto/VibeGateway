"""Weekly quota probe. Embedded before library.py, which supplies the official client."""
WEEK = 7 * 86400
LUNA = "gpt-5.6-luna"
ASTRA = "gpt-6.3-astra"

def preferred_model(state):
    # One trial across all profiles. Keep using Astra after an ambiguous trial.
    trials = [v for v in state.values() if v.get("model") == LUNA or v.get("fallback")]
    if any(v.get("status") != "confirmed" or v.get("fallback") for v in trials):
        return ASTRA
    return LUNA


def weekly(row, identity):
    if not identity or row.get("quotaId") != identity or not row.get("connected") or row.get("stale"):
        return None
    return next((w for w in row.get("limits", []) if w.get("windowDurationMins")==10080
                 and isinstance(w.get("resetsAt"), int)), None)

def floating(row, identity):
    w = weekly(row, identity)
    return (w and w.get("usedPercent")==0 and row.get("at")
            and abs(w["resetsAt"] - row["at"]/1000 - WEEK) <= 3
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

def warm_one(source, identity, enabled, record, model, fallback=False):
    first = account(source)
    if not floating(first, identity):
        return
    time.sleep(8)
    second = account(source)
    if not floating(second, identity):
        return
    before = weekly(second, identity)["resetsAt"]
    if before - weekly(first, identity)["resetsAt"] < 5 or not enabled():
        return
    # Reserve before sending. A timeout or a crash may still have used quota.
    record("pending", int(time.time()) + WEEK, model, fallback)
    try:
        ok = ping(source[2], model)
    except (OSError, subprocess.TimeoutExpired):
        ok = None
    time.sleep(8)
    first_after = account(source)
    a = weekly(first_after, identity)
    time.sleep(8)
    second_after = account(source)
    b = weekly(second_after, identity)
    if ok and a and b and before <= a["resetsAt"] == b["resetsAt"] < time.time()+WEEK-4:
        record("confirmed", b["resetsAt"], model, fallback)
    elif (model == LUNA and ok is not None and floating(first_after, identity)
          and floating(second_after, identity) and b["resetsAt"] - a["resetsAt"] >= 5):
        # Recheck again before fallback, including the preference and quota identity.
        record("unconfirmed", int(time.time()) + WEEK, model, fallback)
        if enabled():
            warm_one(source, identity, enabled, record, ASTRA, True)
    else:
        record("unconfirmed", int(time.time()) + WEEK, model, fallback)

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
            if not source or not identity or identity in seen or state.get(identity,{}).get("until",0)>time.time():
                continue
            seen.add(identity)
            def record(status, until, model, fallback):
                state[identity] = dict(status=status, until=until, at=int(time.time()),
                                       model=model, fallback=fallback)
                with tempfile.NamedTemporaryFile("w",dir=path.parent,delete=False) as out:
                    json.dump(state,out)
                os.replace(out.name,path)
            def still_registered():
                return enabled() and source in list(sources())
            if still_registered():
                warm_one(source, identity, still_registered, record, preferred_model(state))
