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

def both(t, short=None, weekly=None, used=0):
    result = row(t, weekly)
    result["limits"][0]["usedPercent"] = used
    result["limits"].append(dict(windowDurationMins=300, resetsAt=18000+(short or t), usedPercent=0))
    return result

class Warmup(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.prefs = root/"vibegateway-native/preferences.json"
        self.prefs.parent.mkdir()
        self.prefs.write_text('{"warmup":true}')
        self.catalog = root/"models_cache.json"
        self.models("gpt-6.3-astra","gpt-6-luna","gpt-5.6-luna")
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

    def models(self, *names):
        self.catalog.write_text(json.dumps({"models":[dict(slug=name, visibility="list",
            supported_reasoning_levels=[dict(effort="low")]) for name in names]}))

    def scan(self,*reads):
        self.m["account"]=Mock(side_effect=reads)
        self.m["warmup"]()

    def test_shared_and_restart(self):
        self.scan(row(100),row(108),row(120,110),row(128,110))
        self.assertEqual(json.loads(self.state.read_text())["q"]["status"],"confirmed")
        self.scan(row(130))
        self.send.assert_called_once()

    def test_existing_weekly_and_next_five_hours(self):
        weekly = dict(status="confirmed", until=604810)
        self.state.write_text(json.dumps({"q":weekly}))
        self.scan(both(100),both(108),both(120,110),both(128,110))
        state = json.loads(self.state.read_text())
        self.assertEqual(state["q"],weekly)
        self.assertEqual(state["5h:q"]["until"],18110)
        self.assertEqual(state["5h:q"]["status"],"confirmed")
        self.scan()
        self.send.assert_called_once()
        self.clock.time.return_value = 18150
        self.scan(both(18111),both(18119),both(18130,18120),both(18138,18120))
        self.assertEqual(self.send.call_count,2)

    def test_one_ping_for_both_and_shared_profiles(self):
        self.scan(both(100),both(108),both(120,110,112),both(128,110,112))
        self.scan()
        self.send.assert_called_once()
        state = json.loads(self.state.read_text())
        self.assertEqual(state["q"]["until"],604912)
        self.assertEqual(state["5h:q"]["until"],18110)

    def test_fixed_short_or_exhausted_week(self):
        self.scan(both(100,90,80),both(108,90,80))
        self.scan(both(100,used=100))
        self.send.assert_not_called()

    def test_short_timeout_with_active_week(self):
        self.send.side_effect=self.m["subprocess"].TimeoutExpired("ping",90)
        self.scan(both(100,used=35),both(108,used=35),{}, {})
        self.scan(both(130,used=35))
        self.send.assert_called_once()
        state = json.loads(self.state.read_text())
        self.assertNotIn("q",state)
        self.assertEqual(state["5h:q"]["until"],18130)
        self.assertEqual(state["5h:q"]["status"],"unconfirmed")

    def test_no_upgrade_after_unconfirmed_ping(self):
        self.scan(both(100),both(108),both(120),both(128))
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.args[1],"gpt-5.6-luna")
        self.assertTrue(all(r["status"]=="unconfirmed" for r in json.loads(self.state.read_text()).values()))

    def test_next_basic_model(self):
        self.models("gpt-6.3-astra","gpt-6-luna")
        self.scan(both(100),both(108),both(120,110,110),both(128,110,110))
        self.assertEqual(self.send.call_args.args[1],"gpt-6-luna")

    def test_skip_without_basic_model(self):
        self.models("gpt-6.3-astra")
        self.scan()
        self.catalog.unlink()
        self.scan()
        self.send.assert_not_called()
        self.assertFalse(self.state.exists())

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
        self.scan(row(130))
        self.send.assert_called_once()

    def test_timeout(self):
        self.send.side_effect=self.m["subprocess"].TimeoutExpired("ping",90)
        self.scan(row(100),row(108),{}, {})
        self.scan(row(130))
        self.send.assert_called_once()

if __name__=="__main__":
    unittest.main()
