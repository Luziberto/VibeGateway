"""Opt-in: use existing debian-local profiles, never send a prompt or touch the daemon."""
import json
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import tempfile
import time

binary = Path(__file__).resolve().parents[1]/"native/target/release/vibegateway-bridge"
root = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")
rel = Path("vibegateway-native/ssh/debian-local")
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)/rel
    folder.mkdir(parents=True)
    shutil.copyfile(root/rel/"library.json", folder/"library.json")
    data = json.loads((folder/"library.json").read_text())
    rows = data["accounts"]
    source = next(r["id"] for r in rows if r.get("connected") and any(w["usedPercent"]>=100 for w in r.get("limits",[])))
    target = next(r["id"] for r in rows if r["id"]==os.environ["VG_TEST_TARGET"] and r.get("limits") and all(w["usedPercent"]<100 for w in r["limits"]))
    (folder/"failover.json").write_text(json.dumps({"*":[source,target],"prefer:unassigned":[source]}))
    p = subprocess.Popen([binary,"--ssh-stdio"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                         env=dict(os.environ,XDG_DATA_HOME=tmp),bufsize=0)
    try:
        def call(i,method,params):
            msg = dict(method=method,params=params)
            if i: msg["id"]=i
            p.stdin.write((json.dumps(msg)+"\n").encode())
            if not i:return
            with selectors.DefaultSelector() as poll:
                poll.register(p.stdout, selectors.EVENT_READ)
                until=time.monotonic()+40
                while poll.select(max(0,until-time.monotonic())):
                    line=p.stdout.readline()
                    if not line:raise RuntimeError("Bridge encerrado")
                    value=json.loads(line)
                    if value.get("id")==i:
                        if "error" in value:raise RuntimeError(str(value["error"])[:240])
                        return value["result"]
                raise TimeoutError(method)
        call(1,"initialize",dict(clientInfo=dict(name="vibegateway",version="0.13.0"),capabilities=dict(experimentalApi=True)))
        call(None,"initialized",{})
        report=call(2,"account/rateLimits/read",{"excludeResetCreditDetails":True})["rateLimits"]
        assert not report.get("rateLimitReachedType") and not any((report.get(k) or {}).get("usedPercent")==100 for k in ["primary","secondary"])
        print("Cliente com saldo",target,flush=True)
        r=call(3,"thread/start",dict(cwd="/tmp",approvalPolicy="never",sandbox="read-only",ephemeral=False))
        thread=r["thread"]
        assert Path(thread["path"]).is_relative_to(Path(data["home"])/target/"sessions"), "Destino incorreto"
        print("Reserva confirmada",target,"sem enviar mensagem")
    finally:
        p.stdin.close()
        p.wait(timeout=15)
