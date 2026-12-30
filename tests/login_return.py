"""No real browser, desktop settings or sign-in required."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1]/"native/src/login_return.py"
router = runpy.run_path(str(SRC))


class ReturnTests(unittest.TestCase):
    def test_routes(self):
        for path in ["auth/callback?code=fake&state=example","login","oauth/callback#test","auth/complete"]:
            self.assertTrue(router["authentication"]("codex://"+path))
        for url in ["codex://thread/auth?code=fake","codex://open?next=login",
                    "codex://auth@other/callback","https://auth/callback","codex://auth/callback/x"]:
            self.assertFalse(router["authentication"](url))

    def test_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            flag="--user-data-dir="+str(root/"electron")
            with subprocess.Popen(["/usr/bin/python3","-c","import time; time.sleep(8)",flag]) as child:
                try:
                    fn=router["destination"]
                    url="codex://auth/callback?state=example"
                    with patch.dict(fn.__globals__,OFFICIAL="/usr/bin/python3"):
                        args,env=fn(url,root,child.pid,"old.desktop")
                        self.assertEqual(args,["/usr/bin/python3",flag,url])
                        self.assertEqual(env["CODEX_HOME"],str(root/"codex-home"))
                        self.assertEqual(env["CODEX_ELECTRON_USER_DATA_PATH"],str(root/"electron"))
                        with self.assertRaises(ValueError):
                            fn(url,root/"wrong",child.pid,"old.desktop")
                        args,env=fn("codex://thread/example",root,child.pid,"old.desktop")
                        self.assertEqual(args[1:3],["launch","old.desktop"])
                        self.assertEqual(env,{})
                finally:
                    child.terminate()

    def test_preserve_new_default(self):
        text="[Default Applications]\nx-scheme-handler/codex=manual.desktop\n"
        self.assertEqual(router["association"](text,"ours.desktop",None),(text,False))

    def test_real_xdg_registration_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            env=dict(HOME=tmp,PATH="/usr/bin:/bin",XDG_CONFIG_HOME=tmp+"/cfg",
                     XDG_DATA_HOME=tmp+"/data",XDG_DATA_DIRS="/usr/share",LC_ALL="C")
            apps=root/"data/applications"
            apps.mkdir(parents=True)
            (apps/"old.desktop").write_text("[Desktop Entry]\nName=Old\nType=Application\nExec=/bin/true %u\nMimeType=x-scheme-handler/codex;\n")
            prefs=root/"cfg/mimeapps.list"
            prefs.parent.mkdir()
            before="[Default Applications]\nx-scheme-handler/codex=old.desktop\n"
            prefs.write_text(before)
            script=root/"return.py"
            shutil.copyfile(SRC,script)
            def current():
                return subprocess.check_output(["xdg-mime","query","default","x-scheme-handler/codex"],env=env,text=True).strip()
            self.assertEqual(current(),"old.desktop")
            with subprocess.Popen(["/usr/bin/python3","-IB",str(script),"guard",str(os.getpid())],
                                  env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as guard:
                self.assertEqual(guard.stdout.readline(),b"ready\n")
                self.assertEqual(current(),"vibegateway-login-"+root.name+".desktop")
                with prefs.open("a") as out:
                    out.write("text/plain=other.desktop\n")
                guard.stdin.close()
                self.assertEqual(guard.wait(timeout=8),0)
            self.assertEqual(current(),"old.desktop")
            self.assertEqual(prefs.read_text(),before+"text/plain=other.desktop\n")
            self.assertFalse(script.exists())
            self.assertEqual(list(apps.glob("vibegateway-login*")),[])

if __name__=="__main__":
    unittest.main()
