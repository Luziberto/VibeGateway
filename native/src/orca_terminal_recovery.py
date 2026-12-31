"""Recover local terminal turns after their original adapter has exited."""
import threading

TERMINAL_QUEUE = QUEUE/"terminals"


def terminal_path(tid):
    return TERMINAL_QUEUE/(str(uuid.UUID(tid))+".json")


def enable_terminal_recovery():
    # AppImage mount paths disappear. Always start the installed adapter.
    adapter = INDEX.parent/"orca"/"vibegateway-orca"
    if "WATCH_BINARY" not in globals() or not adapter.is_file() or PROFILE != "local":
        return
    unit = "vibegateway-orca-recovery"
    folder = CONFIG/"systemd/user"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    def install(suffix, body):
        path = folder/(unit+suffix)
        if path.exists() and path.read_text()==body:
            return
        with tempfile.NamedTemporaryFile("w",dir=folder,delete=False) as out:
            out.write(body)
        os.replace(out.name,path)
    exe = str(adapter).replace("%","%%").replace("$","$$")
    directory = str(TERMINAL_QUEUE).replace("%","%%")
    if any(c in exe for c in '"\\\n\r'):
        return
    install(".service", f"""[Unit]
Description=Recover VibeGateway Orca terminals
[Service]
ExecStart="{exe}" --vg-recover-terminals
Restart=on-failure
RestartSec=15
UMask=0077
""")
    install(".path", f"""[Unit]
Description=Watch for pending Orca quota renewals
[Path]
PathExistsGlob={directory}/*.json
[Install]
WantedBy=default.target
""")
    subprocess.run(["systemctl","--user","enable","--now",unit+".path"],
                   timeout=12, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def resume_terminal(path, adapter):
    # Never compete with a live TUI. The adapter rechecks the lock and nonce
    # before starting the continuation, including after a concurrent cancel.
    lock = acquire(path.with_suffix(".lock"))
    if not lock:
        return
    with lock:
        row = json.loads(path.read_text())
        tid = row["thread"]
        if path != terminal_path(tid) or not Path(row["cwd"]).is_absolute():
            return
    with subprocess.Popen([adapter,"--vg-terminal-server","app-server"], cwd=row["cwd"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                          stderr=subprocess.DEVNULL) as child:
        def send_rpc(**msg):
            print(json.dumps(msg),file=child.stdin,flush=True)
        def receive(rid):
            for line in child.stdout:
                msg = json.loads(line)
                if "method" in msg and "id" in msg:
                    # Background recovery must never grant permissions for the user.
                    send_rpc(id=msg["id"],error=dict(code=-32601,message="Interactive approval required"))
                elif msg.get("id")==rid and rid is not None:
                    return msg.get("result")
                elif rid is None and msg.get("method")=="turn/completed" and msg["params"]["threadId"]==tid:
                    return msg["params"]["turn"]
            return None
        timer = threading.Timer(90,child.terminate)
        timer.start()
        try:
            send_rpc(id=1,method="initialize",params=dict(clientInfo=dict(name="vibegateway",version="1"),
                                                        capabilities=dict(experimentalApi=True)))
            if receive(1) is None:
                return
            send_rpc(method="initialized")
            send_rpc(id=2,method="thread/resume",params=dict(threadId=tid,cwd=row["cwd"],excludeTurns=False))
            thread = (receive(2) or {}).get("thread") or {}
            turns = thread.get("turns") or []
            if thread.get("id")!=tid or not turns:
                return
            if turns[-1]["id"]!=row["turn"]:
                # Another client advanced this conversation. Never replay stale work.
                lock = acquire(path.with_suffix(".lock"))
                if lock:
                    with lock:
                        if json.loads(path.read_text())==row:
                            path.rename(path.with_suffix(".stale"))
                return
            if not path.exists() or (thread.get("status") or {}).get("type")=="active":
                return
            send_rpc(id=3,method="turn/start",params=dict(threadId=tid, cwd=row["cwd"],
                     input=[dict(type="text",text=RESUME+row["nonce"],text_elements=[])], **row.get("options",{})))
            if receive(3) is not None:
                timer.cancel()
                receive(None)
        finally:
            timer.cancel()
            with contextlib.suppress(OSError):
                child.stdin.close()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()


def recover_terminals(adapter):
    if not TERMINAL_QUEUE.is_dir():
        return
    def recover(path):
        try:
            resume_terminal(path,adapter)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            pass  # A login, mount or network connection may still be starting.
    workers = {}
    while True:
        paths = list(TERMINAL_QUEUE.glob("*.json"))
        if not paths and not any(t.is_alive() for t in workers.values()):
            return
        for path in paths:
            if path not in workers or not workers[path].is_alive():
                workers[path] = threading.Thread(target=recover,args=(path,))
                workers[path].start()
        time.sleep(5)
