"""Short-lived, per-user Linux association for the official isolated Desktop."""
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

SCHEME = "x-scheme-handler/codex"
OFFICIAL = "/usr/lib/chatgpt/ChatGPT"
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")


def authentication(url):
    # The official Desktop owns validation of the OAuth state. Do not parse the query.
    if not url.lower().startswith("codex://") or any(ord(c) < 32 for c in url):
        return False
    try:
        link = urlsplit(url)
    except ValueError:
        return False
    if any(c in link.netloc for c in "@:%\\"):
        return False
    route = (link.netloc + link.path).strip("/").lower()
    return route in {
        "auth", "login", "callback", "oauth", "oauth2", "signin", "sign-in",
        "auth/callback", "login/callback", "oauth/callback", "oauth2/callback",
        "auth/login", "auth/complete", "login/complete", "auth/success",
        "auth-callback", "login-callback", "oauth-callback",
    }


def destination(url, root, pid, previous):
    if not url.lower().startswith("codex://") or any(ord(c) < 32 for c in url):
        raise ValueError("invalid scheme")
    if not authentication(url):
        return ["/usr/bin/gio", "launch", str(previous), url], {}
    # Never start a fresh profile from a late callback or trust a reused PID.
    flag = "--user-data-dir=" + str(root/"electron")
    proc = Path("/proc")/str(pid)
    if proc.joinpath("exe").resolve() != Path(OFFICIAL).resolve():
        raise ValueError("expired login")
    if os.fsencode(flag) not in (proc/"cmdline").read_bytes().split(b"\0"):
        raise ValueError("wrong instance")
    return [OFFICIAL, flag, url], {
        "CODEX_HOME": str(root/"codex-home"),
        "CODEX_ELECTRON_USER_DATA_PATH": str(root/"electron"),
    }


def deliver(root, pid, previous, url):
    args, overrides = destination(url, root, pid, previous)
    env = dict(os.environ)
    for key in ("CODEX_HOME", "CODEX_ELECTRON_USER_DATA_PATH", "CODEX_CLI_PATH",
                "OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "CODEX_THREAD_ID",
                "VIBEGATEWAY_SERVER_PID", "VIBEGATEWAY_LIBRARY", "ELECTRON_RUN_AS_NODE",
                "NODE_OPTIONS", "ELECTRON_OVERRIDE_DIST_PATH"):
        env.pop(key, None)
    env.update(overrides)
    with open(os.devnull, "wb") as null:
        for stream in (1, 2):
            os.dup2(null.fileno(), stream)
    os.execve(args[0], args, env)


def association(text, expected, replacement):
    # Edit only this scheme, preserving other changes made during login.
    lines = text.splitlines(True)
    section = False
    start = None
    for i, line in enumerate(lines):
        if line.strip().startswith("["):
            section = line.strip() == "[Default Applications]"
            if section:
                start = i+1
        elif section and line.partition("=")[0].strip() == SCHEME:
            value = line.partition("=")[2].strip()
            if value.split(";")[0] != expected:
                return text, False
            lines[i] = replacement or ""
            return "".join(lines), line
    if expected is not None:
        return text, False
    if start is None:
        lines.append("\n[Default Applications]\n")
        start = len(lines)
    lines.insert(start, replacement)
    return "".join(lines), None


def change(path, expected, replacement):
    for _ in range(3):
        before = path.read_bytes() if path.exists() else b""
        after, saved = association(before.decode(), expected, replacement)
        if saved is False:
            return False
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            f.write(after.encode())
        try:
            if (path.read_bytes() if path.exists() else b"") == before:
                os.replace(f.name, path)
                return saved
        finally:
            Path(f.name).unlink(missing_ok=True)
    raise RuntimeError("settings changed")


def refresh(apps):
    subprocess.run(["/usr/bin/update-desktop-database", str(apps)], timeout=5,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def current():
    return subprocess.check_output(["/usr/bin/xdg-mime", "query", "default", SCHEME],
                                   text=True, timeout=5).strip()


def guard(root, pid):
    apps = DATA/"applications"
    apps.mkdir(mode=0o700, parents=True, exist_ok=True)
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    prefs = CONFIG/"mimeapps.list"
    if prefs.is_symlink():
        raise ValueError("linked settings")
    owner = current()
    if not re.fullmatch(r"[\w.-]+\.desktop", owner) or owner.startswith("vibegateway-login-"):
        raise ValueError("no previous app")
    dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    previous = next(p/"applications"/owner for p in [DATA, *map(Path,dirs.split(":"))]
                    if (p/"applications"/owner).is_file())
    helper = root/"return.py"
    entry = apps/("vibegateway-login-"+root.name+".desktop")
    # No request URL or account data is stored in either file.
    def quote(path):
        raw = str(path)
        if any(c in raw for c in '\n\r"\\`$%'):
            raise ValueError("unsupported path")
        return '"'+raw+'"'
    command = f'/usr/bin/python3 -I -B {quote(helper)} {pid} {quote(previous)} %u'
    saved = False
    try:
        entry.write_text("[Desktop Entry]\nType=Application\nName=VibeGateway Login\n"
                         f"NoDisplay=true\nExec={command}\nMimeType={SCHEME};\n")
        refresh(apps)
        line = SCHEME+"="+entry.name+";\n"
        saved = change(prefs, owner, line)
        if saved is False:
            saved = change(prefs, None, line)
        if saved is False or current() != entry.name:
            raise RuntimeError("association unavailable")
        print("ready",flush=True)
        # EOF on normal completion, cancellation or unexpected Gateway shutdown.
        select.select([sys.stdin], [], [], 905)
    finally:
        if saved is not False:
            change(prefs, entry.name, saved)
        entry.unlink(missing_ok=True)
        helper.unlink(missing_ok=True)
        refresh(apps)


if __name__ == "__main__":
    try:
        root = Path(__file__).resolve().parent
        if len(sys.argv) == 3 and sys.argv[1] == "guard":
            guard(root, int(sys.argv[2]))
        elif len(sys.argv) == 4:
            deliver(root, int(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
        else:
            sys.exit(1)
    except Exception:
        # Never include callback arguments in diagnostics.
        sys.exit(1)
