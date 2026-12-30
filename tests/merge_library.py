"""Check project grouping and timestamp ordering without touching user profiles."""
from pathlib import Path
import runpy
import sqlite3
import tempfile

lib = runpy.run_path(str(Path(__file__).resolve().parents[1]/"native/src/library.py"))
with tempfile.TemporaryDirectory() as tmp:
    profiles = []
    for key, project, roots, chats in [
        ('a','Alpha',['/srv/alpha'],[('one', 10),('duplicate', 15)]),
        ('b','ALPHA',['/srv/other'],[('two', 20),('duplicate', 17)]),
        ('c','Alias',['/srv/alpha'],[('three', 30)]),
        ('d','Beta',['/srv/beta'],[('four', 25)]),
    ]:
        home = Path(tmp)/key
        (home/'sessions').mkdir(parents=True)
        profiles.append((key,key,home))
        db = sqlite3.connect(home/'state_5.sqlite')
        db.executescript("""
            create table projects(id,name,position);
            create table project_roots(project_id,path);
            create table threads(id,name,title,first_user_message,rollout_path,updated_at,
              archived,project_id,cwd,created_at,thread_source,source,updated_at_ms);
        """)
        db.execute("insert into projects values(1,?,0)", (project,))
        db.executemany("insert into project_roots values(1,?)", [(r,) for r in roots])
        for tid, seconds in chats:
            path = home/'sessions'/(tid+'.jsonl')
            path.touch()
            db.execute("insert into threads values(?,null,'Same title','',?,?,0,?,?,1,'user','vscode',null)",
                       (tid,str(path),seconds,None if key=='c' else 1,roots[0]))
        db.commit()
        db.close()
    metadata, empty = lib['collect'](profiles, projects_only=True)
    assert not empty and len(metadata) == 2
    projects, chats = lib['collect'](profiles)
    assert len(projects) == 2
    assert [c['id'] for c in chats] == ['three','four','two','duplicate','one']
    assert chats[3]['account'] == 'b'
    assert chats[0]['inferred']
    assert [c['id'] for c in chats if c['project']==chats[0]['project']] == ['three','two','duplicate','one']
    print("OK: nomes, pastas, ID duplicado, atualização e inferência.")
