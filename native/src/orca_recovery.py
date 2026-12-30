"""Private queue for interrupted local Orca chats. No account tokens or tool inputs."""
import fcntl
import hashlib
import uuid

ORCA_ROOT = Path(os.environ.get("ORCA_USER_DATA_PATH") or CONFIG/"orca").resolve()
PROFILE = "local" if ORCA_ROOT == (CONFIG/"orca").resolve() else hashlib.sha256(os.fsencode(ORCA_ROOT)).hexdigest()
QUEUE = INDEX.parent/"orca"/"waiting"/PROFILE
RESUME = "Retomar tarefa após a renovação da cota · "


def session_path():
    try:
        sid = str(uuid.UUID(os.environ.get("ORCA_AGENT_SESSION_ID", "")))
    except ValueError:
        return None
    return QUEUE/(sid+".json")


def store_wait(path, row):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as temp:
        json.dump(row, temp)
        temp.flush()
        os.fsync(temp.fileno())
    os.replace(temp.name, path)


def runtime():
    try:
        return json.loads((ORCA_ROOT/"orca-runtime.json").read_text())["runtimeId"]
    except (OSError, ValueError, KeyError):
        return None


def acquire(path):
    stream = path.open("a")
    try:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        stream.close()
        return None
    return stream


def watch_queue():
    if not QUEUE.exists():
        return
    monitor = acquire(QUEUE/"monitor.lock")
    if not monitor:
        return
    with monitor:
        detected = None
        checked = {}
        while True:
            paths = list(QUEUE.glob("*.json"))
            if not paths:
                return
            current = runtime()
            if current != detected:
                checked.clear()
                detected = current
                since = time.monotonic()
            # Give Orca's native recovery priority after startup.
            if current and time.monotonic()-since >= 15:
                for path in paths:
                    if checked.get(path,0) > time.monotonic():
                        continue
                    checked[path] = time.monotonic() + 60
                    try:
                        wake_chat(path, current)
                    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                        continue
            time.sleep(5)


def local_cli(*args):
    cli = ORCA_ROOT/"linux-orca-cli-shim"/"orca"
    out = subprocess.run([str(cli),"agent",*args,"--environment","local","--json"],
                         timeout=25, check=True, capture_output=True, cwd="/")
    reply = json.loads(out.stdout)
    return reply["result"] if reply.get("ok") else {}


def wake_chat(path, current):
    row = json.loads(path.read_text())
    if row.get("runtime")==current or row.get("sent")==current:
        return
    owner = acquire(path.with_suffix(".lock"))
    if not owner:
        return
    owner.close()  # Never block a native restart during CLI calls.
    sid = str(uuid.UUID(path.stem))
    shown = local_cli("show",sid)
    if not any(p.get("agent")=="codex" and p.get("hostId")=="local" and p.get("kind")=="chat"
               and p.get("orcaSessionId")==sid for p in shown.get("places",[])):
        return
    chat = local_cli("read",sid,"--limit","5")
    entries = chat.get("entries",[])
    if (chat.get("orcaSessionId")!=sid or chat.get("state") in ("working","waiting","queued")
            or not entries or entries[-1].get("kind")!="error"
            or not entries[-1].get("text","").startswith("Codex stopped while this response was in progress")):
        return
    owner = acquire(path.with_suffix(".lock"))
    if not owner:
        return
    with owner:
        if current != runtime() or json.loads(path.read_text()) != row:
            return
        marker = RESUME + row["nonce"]
        store_wait(path,dict(row,sent=current))
    # The adapter takes the lock again and checks both IDs and the marker.
    # A missing receipt is ambiguous, so never resend in this runtime.
    local_cli("send",sid,marker)
