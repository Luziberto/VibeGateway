"""Exercise the installed Codex app-server against local fixtures, never a paid API."""
import os
from pathlib import Path
import json
import subprocess
import threading
import tempfile
import select
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
BINS = ROOT/"native/target/release"


class Fixture(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(request)
        if request["model"]=="busy":
            self.send_error(429)
            return
        if self.server.gate:
            self.server.gate.wait(timeout=10)
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream")
        self.end_headers()
        chunks = [({"role":"assistant"},None),({"content":"VG_LOCAL_OK"},"stop")]
        if self.server.use_tool and not any(m["role"]=="tool" for m in request["messages"]):
            tool = dict(index=0,id="call_plan",type="function",function=dict(name="get_goal",
                        arguments="{}"))
            chunks = [({"tool_calls":[tool]},"tool_calls")]
        for delta, stop in chunks:
            data = dict(choices=[dict(delta=delta,finish_reason=stop)])
            self.wfile.write(("data: "+json.dumps(data)+"\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root/"profile"
        self.home.mkdir()
        self.data = self.root/"vibegateway-native"
        (self.data/"providers").mkdir(parents=True)
        accounts = [dict(id="local",home=str(self.home))]
        (self.data/"profiles.json").write_text(json.dumps(dict(profiles=accounts)))
        (self.data/"library.json").write_text(json.dumps(dict(accounts=accounts)))
        self.http = ThreadingHTTPServer(("127.0.0.1",0),Fixture)
        self.http.requests = []
        self.http.use_tool = False
        self.http.gate = None
        threading.Thread(target=self.http.serve_forever,daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def agent(self, client):
        rows = [dict(id=model,provider="custom",url=f"http://127.0.0.1:{self.http.server_port}/v1",
                     enabled=True,root=str(self.root),client=client,group=model,label=model,authenticated=False,
                     protocol="chat",model=model,rpm=0,daily=0) for model in (("a","b") if self.http.gate else ("busy","local-model"))]
        (self.data/"providers/accounts.json").write_text(json.dumps(rows))
        env=dict(HOME=str(self.root),XDG_CONFIG_HOME=str(self.root),XDG_DATA_HOME=str(self.root),
                 CODEX_HOME=str(self.home),PATH="/usr/bin",LANG="C.UTF-8")
        if client=="Orca":
            cmd=[BINS/"vibegateway-orca","app-server"]
        else:
            env["VIBEGATEWAY_LIBRARY"]="1"
            cmd=[BINS/"vibegateway-bridge","app-server"]
        self.p = subprocess.Popen(cmd,env=env,cwd=self.root,stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0)
        self.addCleanup(self.close_agent,self.p)
        self.rpc(1,"initialize",clientInfo=dict(name="vibegateway_test",title="test",version="1"))
        self.send(dict(method="initialized"))

    def close_agent(self,p):
        p.stdin.close()
        try:
            p.wait(timeout=6)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stdout.close()

    def send(self,msg):
        self.p.stdin.write((json.dumps(msg)+"\n").encode())

    def receive(self):
        self.assertTrue(select.select([self.p.stdout],[],[],15)[0],"RPC timeout")
        line=self.p.stdout.readline()
        self.assertTrue(line,"Unexpected EOF")
        return json.loads(line)

    def rpc(self,rid,method,**params):
        self.send(dict(id=rid,method=method,params=params))
        while True:
            msg=self.receive()
            if msg.get("id")==rid:
                self.assertNotIn("error",msg)
                return msg["result"]

    def run_chat(self,client):
        self.agent(client)
        result=self.rpc(2,"thread/start",cwd=str(self.root),approvalPolicy="never",sandbox="read-only")
        self.assertEqual(result["modelProvider"],"vgexternal")
        tid=result["thread"]["id"]
        self.rpc(3,"turn/start",threadId=tid,input=[dict(type="text",text="Test local only")])
        output=""
        while True:
            msg=self.receive()
            if msg.get("method")=="item/agentMessage/delta":
                output+=msg["params"]["delta"]
            if msg.get("method")=="turn/completed":
                self.assertEqual(msg["params"]["turn"]["status"],"completed",msg)
                break
        self.assertEqual(output,"VG_LOCAL_OK")
        self.assertEqual([r["model"] for r in self.http.requests],["busy"]+["local-model"]*(2 if self.http.use_tool else 1))
        if self.http.use_tool:
            result = next(m["content"] for m in self.http.requests[-1]["messages"] if m.get("tool_call_id")=="call_plan")
            self.assertNotIn("unsupported",result.lower())
            self.assertTrue(result)
        self.close_agent(self.p)
        self.agent(client)
        if client=="Desktop":
            chats = self.rpc(4,"thread/list",cwd=str(self.root))["data"]
            self.assertIn(tid,[c["id"] for c in chats])
        resumed = self.rpc(5,"thread/resume",threadId=tid,cwd=str(self.root))
        self.assertEqual(resumed["thread"]["id"],tid)
        self.assertEqual(resumed["modelProvider"],"vgexternal")

    def test_parallel_clients(self):
        self.http.gate = threading.Barrier(2)
        self.agent("Orca")
        tids = [self.rpc(i,"thread/start",cwd=str(self.root),approvalPolicy="never",sandbox="read-only")["thread"]["id"]
                for i in (2,3)]
        for i,tid in enumerate(tids,4):
            self.rpc(i,"turn/start",threadId=tid,input=[dict(type="text",text="Test local only")])
        while tids:
            msg = self.receive()
            if msg.get("method")=="turn/completed":
                self.assertEqual(msg["params"]["turn"]["status"],"completed")
                tids.remove(msg["params"]["threadId"])
        self.assertCountEqual([r["model"] for r in self.http.requests],["a","b"])

    def test_orca(self):
        self.http.use_tool=True
        self.run_chat("Orca")

    def test_desktop(self):
        self.run_chat("Desktop")


if __name__=="__main__":
    unittest.main()
