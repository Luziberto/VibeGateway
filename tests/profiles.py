"""Offline tests for standalone profile registration."""
import json, runpy, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

class Profiles(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        lib = runpy.run_path(str(Path(__file__).resolve().parents[1]/"native/src/library.py"))
        self.index=root/"vibegateway-native/library.json"
        self.enterContext(patch.dict(lib["sources"].__globals__,CONFIG=root, DATA=root,INDEX=self.index))
        self.lib = lib
        self.home = root/"account"
        self.home.mkdir()

    def test_default_and_registration(self):
        default = list(self.lib["sources"]())
        self.assertEqual(default[0][2],(Path.home()/".codex").resolve())
        self.lib["register_profile"]("test",self.home)
        self.assertEqual(list(self.lib["sources"]()),default+[("test","test",self.home)])
        self.assertEqual(list(self.home.iterdir()),[])
        self.assertEqual((self.home.parent/"vibegateway-native/profiles.json").stat().st_mode & 0o077,0)

    def test_unlink_preserves_codex_home_and_other_profile(self):
        self.lib["register_profile"]("second",self.home)
        other=self.home.parent/"other"
        other.mkdir()
        self.lib["register_profile"]("other",other)
        folder=self.index.parent
        profiles=folder/"profiles.json"
        data=json.loads(profiles.read_text())
        data["profiles"]=data["profiles"][1:]
        profiles.write_text(json.dumps(data))
        marker=self.home/"session.jsonl"
        marker.write_text("preserved")
        self.index.write_text(json.dumps(dict(accounts=[dict(id=k) for k in ["second","other"]])))
        rules=folder/"failover.json"
        rules.write_text(json.dumps({"*":["second","other"],"project:one":["other","second"]}))
        prefs=folder/"model-preferences.json"
        prefs.write_text(json.dumps({"second":{"model":"a"},"other":{"effort":"low"}}))
        self.assertTrue(self.lib["remove_profile"]("second"))
        self.assertEqual(marker.read_text(),"preserved")
        self.assertEqual([p[0] for p in self.lib["sources"]()],["other"])
        self.assertEqual(json.loads(self.index.read_text())["accounts"],[dict(id="other")])
        self.assertEqual(json.loads(rules.read_text()),{"*":["other"],"project:one":["other"]})
        self.assertEqual(json.loads(prefs.read_text()),{"other":{"effort":"low"}})
        with self.assertRaises(ValueError):
            self.lib["remove_profile"]("second")
        self.lib["remove_profile"]("other")
        self.assertEqual(list(self.lib["sources"]()),[])

    def test_isolated_login(self):
        login=self.home.parent/"new"
        login.mkdir()
        current=self.home/"auth.json"
        current.write_text("unchanged")
        self.lib["register_profile"]("active",self.home)
        self.index.write_text(json.dumps(dict(accounts=[dict(id="active",name="A")],projects=[1],chats=[2])))
        def register(path,connected=True):
            row=dict(id=path.name,name="B",connected=connected,workspaceId="team")
            with patch.dict(self.lib["register_profile"].__globals__,account=lambda source:row):
                self.lib["register_profile"](path.name,path,signed_in=True)
        with self.assertRaises(SystemExit):
            register(login,False)
        register(login)
        other=self.home.parent/"duplicate"
        other.mkdir()
        with self.assertRaises(SystemExit):
            register(other)
        self.assertEqual(current.read_text(),"unchanged")
        self.assertEqual([p[0] for p in self.lib["sources"]()],["chatgpt-default","active","new"])
        catalog=json.loads(self.index.read_text())
        self.assertEqual([p["id"] for p in catalog["accounts"]],["active","new"])
        self.assertEqual(catalog["chats"],[2])
        self.assertEqual(catalog["projects"],[1])

    def test_label_preserves_identity(self):
        self.lib["register_profile"]("account",self.home,label="  Trabalho  ")
        self.assertEqual(self.lib["registry"]()["profiles"][-1]["label"],"Trabalho")
        self.lib["rename_profile"]({"id":"account","label":"Loja"})
        self.assertEqual(self.lib["registry"]()["profiles"][-1]["label"],"Loja")
        self.assertEqual(list(self.lib["sources"]())[-1],("account","account",self.home))
        for label in ["loja","me@example.test"," ","a"*49]:
            with self.assertRaises(ValueError):
                self.lib["rename_profile"]({"id":"chatgpt-default","label":label})

    def test_reject_duplicate_or_unsafe_profile(self):
        self.lib["register_profile"]("test",self.home)
        for key,home in [("test",self.home.parent),("other",self.home),("../bad",self.home.parent)]:
            with self.assertRaises(ValueError):
                self.lib["register_profile"](key,home)
        self.assertEqual(len(list(self.lib["sources"]())),2)

if __name__=="__main__":
    unittest.main()
