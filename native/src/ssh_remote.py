"""One-shot metadata and file operations over SSH. No daemon, config or credential copies."""
import re
import shutil

if __name__ == "remote_helper":
    CLI = shutil.which("codex") or str(Path.home()/".local/bin/codex")
def remote_profiles():
    for h in sorted(Path.home().glob(".codex*")):
        if not re.fullmatch(r"\.codex(?:-[a-zA-Z0-9_-]+)?", h.name) or h.is_symlink():
            continue
        if (h/"auth.json").is_file() and (h/"state_5.sqlite").is_file():
            yield (h.name, h.name, h)

def remote_request(data):
    if "central" in data:
        root = Path.home()/".local/share/vibegateway-codex"
        profiles = []
        for key in data["central"]:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}",key) or (root/key).is_symlink():
                raise ValueError("Perfil inválido")
            profiles.append((key,key,root/key))
    else:
        profiles = list(remote_profiles())
    homes = {k:h for k,_,h in profiles}
    op = data["op"]
    if op == "projects":
        return collect(profiles,projects_only=True)[0]
    if op == "scan":
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            rows = list(pool.map(account, profiles))
        return dict(accounts=rows, projects=collect(profiles,projects_only=True)[0], host=os.uname().nodename, home=str(Path.home()))
    if op == "catalog":
        selected = [p for p in profiles if p[0] in data["profiles"]]
        cat = Catalog(selected, data["primary"])
        return dict(chats=cat.chats, rows={k:dict(v) for k,v in cat.rows.items()},
                    projects=cat.projects, members=cat.members, owners=cat.owners,
                    attachments=list(cat.attachments))
    if op == "eligible":
        return Failover.can_receive(homes[data["target"]],data["id"])
    if op == "copy":
        src, dst = homes[data["source"]], homes[data["target"]]
        tid = data["id"]
        if src == dst or not Failover.can_receive(dst, tid):
            raise ValueError("Destino ocupado")
        with contextlib.closing(database(src)) as db:
            path, = db.execute("select rollout_path from threads where id=?", (tid,)).fetchone()
        if path != data["path"]:
            raise ValueError("Origem divergente")
        try:
            return str(stage_history(src,dst,path,tid))
        except HistoryConflict:
            return {"historyConflict": True}
    raise ValueError("Consulta inválida")
