"""Offline packaging, integrity and rollback tests with disposable homes."""
import base64,hashlib,io,json,os,platform,subprocess,sys,tarfile,tempfile
from pathlib import Path
src=Path(__file__).resolve().parents[1]/'native/src'
install=src/'ssh_install.py'
bootstrap={'__name__':'test'}
exec((src/'ssh_bootstrap.py').read_text(),bootstrap)
def archive(version,fail=False,unsafe=False):
    package=io.BytesIO()
    with tarfile.open(fileobj=package,mode='w:gz') as out:
        path='package/vendor/'+platform.machine()+'-unknown-linux-musl/'
        name=path+('../../outside' if unsafe else 'bin/codex')
        info=tarfile.TarInfo(name)
        body=('#!/bin/sh\nif [ "$1" = "--version" ]; then echo "codex-cli '+version+'"; exit 0; fi\n'+
              ('exit 2' if fail else '''echo '{"id":1,"result":{}}' ''')).encode()
        info.mode=0o755
        info.size=len(body)
        out.addfile(info,io.BytesIO(body))
    return package.getvalue()

with tempfile.TemporaryDirectory() as tmp:
    home=Path(tmp)
    env={'HOME':tmp,'PATH':'/usr/bin:/bin'}
    def deploy(version,ok=True,bad_hash=False,**opts):
        raw=archive(version,**opts)
        digest='sha512-'+base64.b64encode(hashlib.sha512(raw).digest()).decode()
        proc=subprocess.run([sys.executable,'-IB',install,version,digest+'X' if bad_hash else digest],
            env=env,capture_output=True,input=raw)
        assert (proc.returncode==0)==ok,proc.stderr
        if ok:return json.loads(proc.stdout)['version']
    link=home/'.local/bin/codex'
    assert deploy('1.0.0')=='1.0.0'
    original=link.resolve()
    deploy('1.1.0',False,bad_hash=True)
    deploy('1.2.0',False,unsafe=True)
    deploy('1.3.0',False,fail=True)
    assert link.resolve()==original and not (home/'.codex/auth.json').exists()
    assert deploy('1.4.0')=='1.4.0' and link.resolve()!=original
    assert deploy('1.1.0')=='1.4.0'
    assert original.is_file()
    print("Install, upgrade, invalid digest, unsafe paths, failed launch and downgrade checks OK")
