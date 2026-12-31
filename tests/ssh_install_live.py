"""Opt-in Debian test. Only create installations under a temporary HOME."""
import re,shlex,subprocess,time
from pathlib import Path
src=Path(__file__).resolve().parents[1]/"native/src"
env={"__name__":"test"}
exec((src/"ssh_bootstrap.py").read_text(),env)
ssh=env["SSH"]
script=(src/"ssh_install.py").read_text()
root=subprocess.check_output(ssh+["mktemp -d /tmp/vg-cli-live.XXXXXXXX"],text=True).strip()
assert re.fullmatch(r"/tmp/vg-cli-live\.[a-zA-Z0-9]{8}",root)
print(root,flush=True)
def run(cmd):
    return subprocess.check_output(ssh+[cmd],text=True).strip()
def test(folder,upgrade):
    home=root+"/"+folder
    run("mkdir -p "+home+"/.local/bin")
    if upgrade:
        # Reuse the prior installation retained by the managed upgrade.
        run('set -eu; for cli in "$HOME"/.local/bin/codex.before-vibegateway-* "$HOME"/.local/bin/codex; do '
            'if test -x "$cli"; then ln -s "$cli" '+home+'/.local/bin/codex; break; fi; done; '
            'test -x '+home+'/.local/bin/codex')
    run('mkdir -p '+home+'/.cache/vibegateway-native/cli; '
        'for f in "$HOME"/.cache/vibegateway-native/cli/*.tgz; do '
        'if test -f "$f"; then cp "$f" '+home+'/.cache/vibegateway-native/cli/; fi; done')
    target=ssh+["env","HOME="+home,"PATH=/usr/bin:/bin"]
    start=time.monotonic()
    action,version=env["ensure_cli"](script,target)
    print(action,version,round(time.monotonic()-start,1),"seconds",flush=True)
    assert action==("updated" if upgrade else "installed")
    assert env["ensure_cli"](script,target)==("current",version)
    assert run("env HOME="+home+" "+home+"/.local/bin/codex --version")=="codex-cli "+version
    assert run("find "+home+" -name auth.json")==""
    print("reconnect OK, no auth.json",flush=True)
try:
    test("fresh",False)
    test("old",True)
finally:
    run("python3 -I -c "+shlex.quote("import shutil;shutil.rmtree("+repr(root)+")"))
