"""Workstation-side installer. No remote package manager, sudo or login."""
import base64
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time

SSH = ["/usr/bin/ssh","-T","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
       "-o","ForwardAgent=no","-o","ClearAllForwardings=yes","-o","ConnectTimeout=7","debian-local"]
REGISTRY = "https://registry.npmjs.org/@openai%2fcodex/"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache")/"vibegateway-native/cli"

def metadata(tag):
    data = subprocess.check_output(["/usr/bin/curl","-q","-fsS","--max-time","5",REGISTRY+tag],timeout=7)
    return json.loads(data)

def verify(path,expected):
    with path.open("rb") as stream:
        digest = hashlib.sha512()
        while chunk := stream.read(1024*1024):
            digest.update(chunk)
    return "sha512-"+base64.b64encode(digest.digest()).decode()==expected

def package(release,arch):
    suffix = {"x86_64":"linux-x64","aarch64":"linux-arm64"}[arch]
    tag = release+"-"+suffix
    dist = metadata(tag)["dist"]
    url = "https://registry.npmjs.org/@openai/codex/-/codex-"+tag+".tgz"
    if dist["tarball"]!=url or not dist["integrity"].startswith("sha512-"):
        raise ValueError("Pacote oficial inválido")
    path = CACHE/(tag+".tgz")
    if not path.is_file() or not verify(path,dist["integrity"]):
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            download = Path(tmp)/"codex.tgz"
            subprocess.run(["/usr/bin/curl","-q","-fsS","--max-time","120","-o",download,url],check=True,timeout=125)
            if not verify(download,dist["integrity"]):
                raise ValueError("Pacote corrompido")
            download.replace(path)
    return path,dist["integrity"]

def ensure_cli(script, ssh=SSH, progress=lambda *_:None):
    def remote(*args,stream=subprocess.DEVNULL):
        command = shlex.join(["python3","-I","-B","-c",script,*args])
        reply = subprocess.check_output(ssh+[command],stdin=stream,timeout=600 if args else 20)
        return json.loads(reply)
    CACHE.mkdir(parents=True,mode=0o700,exist_ok=True)
    with (CACHE/"install.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        info = remote()
        old = info["version"]
        progress("checking",old)
        stamp = CACHE/"latest.json"
        try:
            cached = stamp.is_file() and 0<=time.time()-stamp.stat().st_mtime<300
            if cached:
                latest = json.loads(stamp.read_text())["version"]
            else:
                latest = metadata("latest")["version"]
            if not re.fullmatch(r"\d+\.\d+\.\d+",latest):
                raise ValueError("Versão inválida")
            if not cached:
                stamp.write_text(json.dumps(dict(version=latest)))
            if old and (old==latest or tuple(map(int,old.split("-")[0].split(".")))>tuple(map(int,latest.split(".")))):
                return "current",old
            progress("updating" if old else "installing",old)
            archive, integrity = package(latest,info["arch"])
            installed = None
            if latest+"-"+info["arch"]+".tgz" in info.get("cached",[]):
                try:
                    installed = remote(latest,integrity,"cached")
                except subprocess.CalledProcessError:
                    pass
            if not installed:
                with archive.open("rb") as stream:
                    installed = remote(latest,integrity,stream=stream)
            return "updated" if old else "installed",installed["version"]
        except (OSError,ValueError,KeyError,subprocess.SubprocessError):
            if not old:
                raise
            print("VibeGateway: atualização indisponível. Mantendo Codex "+old,file=sys.stderr)
            return "retained",old

def on_connect(script,target):
    # Desktop gives the initial SSH probe 60 seconds. A slow download can
    # finish independently, with the previous CLI still available meanwhile.
    CACHE.mkdir(parents=True,mode=0o700,exist_ok=True)
    folder = CACHE/hashlib.sha256(target.encode()).hexdigest()[:24]
    folder.mkdir(mode=0o700,exist_ok=True)
    status = folder/"status.json"
    def publish(action,version):
        with tempfile.NamedTemporaryFile("w",dir=folder,delete=False) as tmp:
            json.dump(dict(action=action,version=version,at=time.time()),tmp)
        os.replace(tmp.name,status)
    def read():
        try:
            return json.loads(status.read_text())
        except (ValueError,OSError):
            return {}
    lock = (folder/"worker.lock").open("a")
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
    else:
        publish("starting",None)
        pid=os.fork()
        if not pid:
            os.setsid()
            with open(os.devnull,"r+b") as null:
                for fd in (0,1,2):
                    os.dup2(null.fileno(),fd)
            try:
                action,version=ensure_cli(script,progress=publish)
                publish(action,version)
                if action in ("installed","updated") and Path("/usr/bin/notify-send").is_file():
                    with contextlib.suppress(OSError,subprocess.TimeoutExpired):
                        subprocess.run(["/usr/bin/notify-send","VibeGateway · SSH",
                            "Codex CLI "+version+" pronto no Debian. Se a conexão expirou, reconecte pelo Codex."],timeout=4)
            except Exception:
                publish("failed",None)
            finally:
                os._exit(0)
        lock.close()
    until=time.monotonic()+45
    while time.monotonic()<until:
        state=read()
        action=state.get("action")
        if action in ("installed","updated","current","retained"):
            return
        if action=="failed":
            sys.exit("VibeGateway: falha na instalação. Confira SSH, Python 3 e acesso local ao registro npm.")
        if action=="updating" and state.get("version"):
            return
        time.sleep(.15)
    print("VibeGateway: instalação do Codex em andamento. Se a conexão expirar, reconecte após a conclusão.",file=sys.stderr)

if __name__=="__main__":
    on_connect(sys.argv[1],sys.argv[2])
