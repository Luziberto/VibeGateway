"""Offline tests. Never read real profiles or start the CLI."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

src = Path(__file__).resolve().parents[1]/"native/src"
script = (src/"warmup.py").read_text()+"\n"+(src/"library.py").read_text()

def row(t, reset=None, **kwargs):
    return dict(id="a", connected=True, quotaId="q", at=t*1000, limits=[
        dict(windowDurationMins=10080, resetsAt=604800+(reset or t), usedPercent=0)], **kwargs)

class Warmup(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.prefs = root/"vibegateway-native/preferences.json"
        self.prefs.parent.mkdir()
        self.prefs.write_text('{"warmup":true}')
        self.state = root/"warmup.json"
        index = root/"library.json"
        index.write_text(json.dumps(dict(accounts=[row(1),dict(row(1),id="b")])))
        self.m = {"__name__":"test"}
        exec(script,self.m)
        self.send = Mock(return_value=True)
        self.clock = Mock()
        self.clock.time.return_value=130
        self.m.update(INDEX=index, CONFIG=root, sources=lambda:[(k,k,root) for k in "ab"],
                      ping=self.send, time=self.clock, sys=Mock(argv=["","warmup",str(os.getppid())]))

    def scan(self,*reads):
        self.m["account"]=Mock(side_effect=reads)
        self.m["warmup"]()

    def test_shared_and_restart(self):
        self.scan(row(100),row(108),row(120,110),row(128,110))
        self.assertEqual(json.loads(self.state.read_text())["q"]["status"],"confirmed")
        self.scan()
        self.send.assert_called_once()

    def test_fallback_only_if_still_floating(self):
        self.clock.time.return_value=170
        self.scan(row(100),row(108),row(120),row(128),row(130),row(138),row(150,140),row(158,140))
        self.assertEqual([c.args[1] for c in self.send.call_args_list],["gpt-5.6-luna","gpt-6.3-astra"])
        state=json.loads(self.state.read_text())
        self.assertTrue(state["q"]["fallback"])
        self.assertEqual(state["q"]["status"],"confirmed")
        self.assertEqual(self.m["preferred_model"](state),"gpt-6.3-astra")

    def test_ambiguous_trial(self):
        self.scan(row(100),row(108),{}, {})
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.args[1],"gpt-5.6-luna")
        self.assertEqual(self.m["preferred_model"](json.loads(self.state.read_text())),"gpt-6.3-astra")

    def test_fixed_zero(self):
        self.scan(row(100),row(108,100))
        self.send.assert_not_called()

    def test_unknown_or_stale(self):
        for first in [{},row(100,stale=True),dict(row(100),quotaId="other"),dict(row(100),limits=[])]:
            self.scan(first)
        self.send.assert_not_called()

    def test_disabled(self):
        self.prefs.write_text('{}')
        self.scan()
        self.send.assert_not_called()

    def test_unconfirmed(self):
        self.scan(row(100),row(108),row(120),row(128),{})
        self.assertEqual(json.loads(self.state.read_text())["q"]["status"],"unconfirmed")
        self.scan()
        self.send.assert_called_once()

    def test_timeout(self):
        self.send.side_effect=self.m["subprocess"].TimeoutExpired("ping",90)
        self.scan(row(100),row(108),{}, {})
        self.scan()
        self.send.assert_called_once()

if __name__=="__main__":
    unittest.main()
