"""Run on the pinned Linux host. Input is only the verified platform archive."""
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

os.umask(0o077)
home = Path.home()
bin_dir = home/".local/bin"
link = bin_dir/"codex"
root = home/".local/share/vibegateway-native/codex-cli"
arch = platform.machine()
if platform.system() != "Linux" or arch not in ("x86_64","aarch64"):
    sys.exit("VibeGateway: plataforma SSH sem pacote compatível.")
target = arch+"-unknown-linux-musl"

def version(path):
    try:
        proc = subprocess.run([path,"--version"],stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=4)
        m = re.fullmatch(r"codex-cli (\d+\.\d+\.\d+(?:-[\w.-]+)?)",proc.stdout.strip())
        return m.group(1) if proc.returncode==0 and m else None
    except (OSError,subprocess.TimeoutExpired):
        return None

def current():
    return version(link if os.access(link,os.X_OK) else shutil.which("codex") or link)

def cached_package(wanted):
    return home/".cache/vibegateway-native/cli"/(wanted+"-"+arch+".tgz")

def install(wanted, integrity, source="stdin"):
    if not re.fullmatch(r"\d+\.\d+\.\d+",wanted):
        raise ValueError("Versão inválida")
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    bin_dir.mkdir(parents=True,exist_ok=True)
    with (root/"install.lock").open("a") as lock, tempfile.TemporaryDirectory(dir=root) as tmp:
        fcntl.flock(lock,fcntl.LOCK_EX)
        stage = Path(tmp)
        digest = hashlib.sha512()
        stream = cached_package(wanted).open("rb") if source=="cached" else sys.stdin.buffer
        with stream, (stage/"package.tgz").open("wb") as out:
            while chunk := stream.read(1024*1024):
                digest.update(chunk)
                out.write(chunk)
        if "sha512-"+base64.b64encode(digest.digest()).decode()!=integrity:
            raise ValueError("Download incompleto ou inválido")
        release = root/(wanted+"-"+arch)
        before = current()
        if before and tuple(map(int,before.split("-")[0].split("."))) > tuple(map(int,wanted.split("."))):
            return before
        if not release.exists():
            vendor = stage/"vendor"
            prefix = "package/vendor/"+target+"/"
            with tarfile.open(stage/"package.tgz","r:gz") as archive:
                for item in archive:
                    if not item.name.startswith(prefix) or item.isdir():
                        continue
                    name = Path(item.name[len(prefix):])
                    if not item.isfile() or name.is_absolute() or ".." in name.parts:
                        raise ValueError("Caminho inválido no pacote")
                    dest = vendor/name
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    with archive.extractfile(item) as src, dest.open("xb") as out:
                        shutil.copyfileobj(src,out)
                    dest.chmod(0o755 if item.mode & 0o111 else 0o644)
            if version(vendor/"bin/codex")!=wanted:
                raise ValueError("O pacote não confirmou a versão solicitada")
            os.rename(vendor,release)
        exe = release/"bin/codex"
        if version(exe)!=wanted:
            raise ValueError("Versão remota inválida")
        # Smoke-test the protocol without a login or access to the real chat home.
        test_home = stage/"test"
        test_home.mkdir()
        hello = dict(id=1,method="initialize",params=dict(clientInfo=dict(name="vibegateway",version="1.0")))
        test = subprocess.run([exe,"app-server","--stdio"],env=dict(HOME=str(test_home),PATH="/usr/bin:/bin"),
            input=json.dumps(hello)+"\n",capture_output=True,text=True,timeout=8)
        if test.returncode or not any(json.loads(line).get("id")==1 and "result" in json.loads(line) for line in test.stdout.splitlines()):
            raise ValueError("O App Server não respondeu ao teste de inicialização")
        with tempfile.TemporaryDirectory(dir=bin_dir) as directory:
            new = Path(directory)/"codex"
            new.symlink_to(exe)
            if link.is_symlink() or link.exists():
                if not link.is_symlink() or not link.resolve().is_relative_to(root):
                    backup = bin_dir/("codex.before-vibegateway-"+str(time.time_ns()))
                    os.link(link,backup,follow_symlinks=False)
            os.replace(new,link)
        return wanted

if len(sys.argv)==1:
    cache = home/".cache/vibegateway-native/cli"
    cached = [p.name for p in cache.glob("*-"+arch+".tgz") if p.is_file() and not p.is_symlink()]
    print(json.dumps(dict(arch=arch,version=current(),cached=cached)))
else:
    print(json.dumps(dict(arch=arch,version=install(*sys.argv[1:]))))
