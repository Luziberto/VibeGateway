"""Offline tests for the Linux provider registry, quotas and wire translation."""
from pathlib import Path
import json
import tempfile
import unittest
import urllib.error
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
ns = {}
for module in ("providers","provider_stream","provider_bridge"):
    path = ROOT/"native"/"src"/(module+".py")
    exec(compile(path.read_text(),str(path),"exec"),ns)
catalog = json.loads((ROOT/"shared/providers.json").read_text())


class Providers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        ns["PROVIDER_DIR"] = self.root/"providers"
        self.data = dict(root=str(self.root), client="Orca", label="A", model="test", group="a",
                         provider="ollama-local", protocol="chat", rpm=2, daily=10)
        self.secret = ns["credential"]
        self.addCleanup(ns.update,credential=self.secret,provider_http=ns["provider_http"])

    def action(self,op,**data):
        return ns["provider_action"](dict(data,op=op),catalog)["rows"]

    def add(self,**extra):
        row = self.action("add",**dict(self.data,**extra))[-1]
        self.assertFalse(row["enabled"])
        return self.action("toggle",id=row["id"])[-1]

    def turn(self):
        turn = ns["ProviderTurn"](ns["external_accounts"](str(self.root),"Orca"))
        self.addCleanup(turn.close)
        return turn

    def test_exclusive_groups_and_release(self):
        self.add()
        self.add(label="same quota")
        self.add(label="B",group="b")
        a,b,c = self.turn(), self.turn(), self.turn()
        self.assertTrue(a.select())
        self.assertTrue(b.select())
        self.assertEqual((a.row["label"],b.row["label"]),("A","B"))
        self.assertFalse(c.select())
        a.close()
        self.assertTrue(c.select())
        self.assertEqual(c.row["label"],"A")
        self.assertFalse(ns["external_accounts"](str(self.root),"Desktop"))
        self.assertFalse(ns["external_accounts"](str(self.root/"other"),"Orca"))

    def test_order_and_limits(self):
        self.add()
        b=self.add(label="B",group="b",rpm=1)
        self.action("up",id=b["id"])
        turn=self.turn()
        self.assertTrue(turn.select())
        ns["provider_http"]=Mock(return_value=object())
        turn.open({})
        self.assertEqual(turn.row["label"],"B")
        turn.open({})
        self.assertEqual(turn.row["label"],"A")
        self.assertEqual(self.action("list")[0]["usage"]["count"],1)
        self.action("remove",id=b["id"])
        self.assertEqual(len(self.action("list")),1)

    def test_secret_is_not_returned_or_stored_in_json(self):
        ns["credential"]=Mock()
        row=self.add(provider="groq",secret="mock-secret")
        ns["credential"].assert_called_once()
        self.assertNotIn("mock-secret",json.dumps(row))
        self.assertNotIn("mock-secret",(ns["PROVIDER_DIR"]/"accounts.json").read_text())
        self.assertEqual((ns["PROVIDER_DIR"]/"accounts.json").stat().st_mode & 0o777,0o600)

    def test_unsafe_urls(self):
        for url in ("http://external.test","https://key@example.com","file:///tmp/key","https://example.com?key=x",
                    "http://localhost.example.org","http://127.0.0.1:invalid"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.add(provider="custom",url=url,secret="mock")

    def test_no_replay_after_auth_failure(self):
        self.add()
        self.add(group="b")
        turn=self.turn()
        self.assertTrue(turn.select())
        ns["provider_http"]=Mock(side_effect=urllib.error.HTTPError("",401,"",{},None))
        with self.assertRaises(urllib.error.HTTPError):
            turn.open({})
        self.assertEqual(ns["provider_http"].call_count,1)

    def test_responses(self):
        self.add(protocol="responses")
        turn=self.turn()
        self.assertTrue(turn.select())
        ns["provider_http"]=Mock(return_value=object())
        _,chat=turn.open(dict(input="hi",model="wrong"))
        self.assertFalse(chat)
        self.assertEqual(ns["provider_http"].call_args.args[1:],("/responses",dict(input="hi",model="test",stream=True)))

    def test_stream_split_tool_calls_and_truncation(self):
        chunks = [dict(role="assistant"),dict(tool_calls=[dict(index=0,id="a",function=dict(name="list",arguments="{"))]),
                  dict(tool_calls=[dict(index=0,function=dict(arguments="}"))])]
        wire = [b"data: "+json.dumps(dict(choices=[dict(delta=d,finish_reason="tool_calls" if i==2 else None)])).encode()
                for i,d in enumerate(chunks)]
        events=list(ns["chat_events"](wire,"sample"))
        self.assertEqual(sum(e["type"]=="response.created" for e in events),1)
        self.assertEqual(events[-1]["response"]["output"][0]["arguments"],"{}")
        with self.assertRaises(ValueError):
            list(ns["chat_events"](wire[:-1],"sample"))


if __name__=="__main__":
    unittest.main()
