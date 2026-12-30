"""Read-only audit of an imported library. Print counts only."""
import collections
import contextlib
import json
import runpy
from pathlib import Path

lib = runpy.run_path(str(Path(__file__).resolve().parents[1]/"native/src/library.py"))
index = json.loads(lib["INDEX"].read_text())
counts = collections.Counter()
by_id = {c['id']:c for c in index['chats']}
assert len(by_id) == len(index["chats"])
assert not lib["TESTS"].intersection(by_id)
assert index["chats"] == sorted(index["chats"],key=lambda c:(c["updatedMs"],c["id"]),reverse=True)
assert len({p["name"].casefold() for p in index["projects"]}) == len(index["projects"])
for key, _, home in lib['sources']():
    with contextlib.closing(lib["database"](home)) as db:
        for tid, path, archived, source in db.execute("select id, rollout_path, archived, source from threads"):
            if tid in lib["TESTS"]:
                continue
            if tid not in by_id:
                counts["created_after_import"] += 1
                continue
            if by_id[tid]["account"] != key:
                continue
            f = lib["rollout"](home,key,path)
            assert f is not None
            counts['checked'] += 1
            try:
                n = sum(1 for _ in lib["messages"](f))
                counts['messages'] += n
                if not n:
                    counts["empty_agent" if "subagent" in source else "empty_other"] += 1
            except Exception as e:
                counts[type(e).__name__] += 1
print(dict(counts))
assert counts["checked"] == len(by_id)
assert not set(counts) - {"checked","messages","empty_agent","empty_other","created_after_import"}
