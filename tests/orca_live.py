"""Optional smoke test. Starts two temporary threads without sending a turn or printing account data."""
import concurrent.futures
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
COMMAND = ROOT/"native/target/release/vibegateway-orca"


def send(p, **data):
    p.stdin.write(json.dumps(data).encode()+b"\n")


def call(p, rid, method, **params):
    send(p, id=rid, method=method, params=params)
    end=time.monotonic()+45
    while select.select([p.stdout],[],[],max(0,end-time.monotonic()))[0]:
        raw=p.stdout.readline()
        if not raw:
            raise RuntimeError("App Server stopped on "+method)
        msg=json.loads(raw)
        if msg.get("id")==rid and "method" not in msg:
            if "error" in msg:
                raise RuntimeError(f"{method} failed ({msg['error'].get('code')})")
            return msg["result"]
    raise TimeoutError(method)


def start(p):
    call(p,1,"initialize",clientInfo=dict(name="orca",version="1.0.0"),capabilities=dict(experimentalApi=True))
    send(p,method="initialized")
    call(p,2,"thread/start",cwd=folder,threadSource="user",ephemeral=True,sandbox="read-only",approvalPolicy="never")
    data=call(p,3,"account/read",refreshToken=False)
    return (data.get("account") or {}).get("email")


if __name__=="__main__":
    if os.getenv("VG_ORCA_LIVE")!="1":
        raise SystemExit("Set VG_ORCA_LIVE=1 to test two signed-in profiles.")
    with tempfile.TemporaryDirectory() as folder:
        agents=[]
        try:
            for _ in range(2):
                agents.append(subprocess.Popen([COMMAND,"-c","features.plugins=false","app-server"],
                    cwd=folder,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0))
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                accounts=list(pool.map(start,agents))
            if not all(accounts) or accounts[0]==accounts[1]:
                raise RuntimeError("Two distinct accounts were not confirmed.")
            print("Two independent temporary Codex threads confirmed on distinct accounts. No turns sent.")
        finally:
            for agent in agents:
                agent.stdin.close()
            for agent in agents:
                try:
                    agent.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    agent.terminate()
                    agent.wait(timeout=10)
                agent.stdout.close()
