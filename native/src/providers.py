"""Native provider accounts. Executed in isolation by the UI and local bridges."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

PROVIDER_DIR = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")/"vibegateway-native"/"providers"


def private_json(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
        json.dump(value, out)
    os.replace(out.name, path)


def provider_rows():
    try:
        return json.loads((PROVIDER_DIR/"accounts.json").read_text())
    except FileNotFoundError:
        return []


def credential(row, action="lookup", value=None):
    # Bind the secret to this endpoint even if the local account file is edited.
    if not row["authenticated"]:
        return ""
    args = ["/usr/bin/secret-tool", action]
    if action == "store":
        args.append("--label=VibeGateway · "+row["label"])
    args.extend(["application", "vibegateway", "id", row["id"], "endpoint", row["url"]])
    try:
        result = subprocess.run(args, input=value or "", text=True, capture_output=True, timeout=25)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("Secret Service indisponível. Verifique secret-tool e o chaveiro.") from None
    if result.returncode or (action == "lookup" and not result.stdout.strip()):
        raise ValueError("Não foi possível acessar a chave no chaveiro.")
    return result.stdout.strip()


def provider_account(data, catalog):
    platform = data["provider"]
    url = (catalog[platform][1] or data["url"]).strip().rstrip("/")
    parsed = urllib.parse.urlsplit(url)
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if (not parsed.hostname or parsed.username is not None or parsed.query or parsed.fragment
            or parsed.scheme != "https" and not (local and parsed.scheme == "http")
            or re.search(r"[\s\\]", url) or parsed.port == 0):
        raise ValueError("URL inválida. Use HTTPS ou uma API local.")
    if re.search(r"[\r\n\x00]", data.get("secret","")):
        raise ValueError("Chave inválida.")
    if not local and not data.get("secret", "").strip():
        raise ValueError("Informe a chave da API.")
    root = Path(data["root"])
    if not root.is_absolute() or not root.is_dir() or root.resolve() == Path("/"):
        raise ValueError("Escolha o caminho absoluto de uma pasta de projeto.")
    row = dict(id=uuid.uuid4().hex, provider=platform, url=url, root=str(root.resolve()),
               authenticated=bool(data.get("secret", "").strip()), enabled=False)
    for field in ("model", "label", "group"):
        value = data[field].strip()
        if not value or len(value)>200 or not value.isprintable():
            raise ValueError("Informe modelo, nome e grupo de cota válidos.")
        row[field] = value
    for field, options in (("client", ("Orca", "Desktop")), ("protocol", ("chat", "responses"))):
        if data[field] not in options:
            raise ValueError("Opção inválida.")
        row[field] = data[field]
    for field in ("rpm", "daily"):
        value = data.get(field, 0)
        if type(value) is not int or not 0 <= value <= 10000000:
            raise ValueError("Limite inválido.")
        row[field] = value
    return row


class NoProviderRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def provider_http(row, path, body=None):
    key = credential(row)
    headers = {"Content-Type":"application/json", "Accept":"text/event-stream" if body else "application/json"}
    if key:
        headers["Authorization"] = "Bearer "+key
    if row["provider"] == "openrouter":
        headers["X-Title"] = "VibeGateway"
    request = urllib.request.Request(row["url"]+path, json.dumps(body).encode() if body else None, headers)
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoProviderRedirect()).open(
        request, timeout=120 if body else 10)


def quota_file(row):
    return PROVIDER_DIR/"usage"/hashlib.sha256(row["group"].encode()).hexdigest()


def provider_usage(row):
    path = quota_file(row).with_suffix(".json")
    state = json.loads(path.read_text()) if path.exists() else {}
    now = time.time()
    if state.get("day") != int(now//86400):
        state.update(day=int(now//86400), count=0)
    state["recent"] = [t for t in state.get("recent", []) if t > now-60]
    return state


def provider_action(data, catalog):
    PROVIDER_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    op = data.get("op","list")
    if op == "models":
        row = next(r for r in provider_rows() if r["id"]==data["id"])
        with provider_http(row,"/models") as stream:
            models = json.loads(stream.read(4*1024*1024))["data"]
        return dict(models=sorted({m["id"] for m in models if isinstance(m.get("id"),str)}))
    with (PROVIDER_DIR/"edit.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = provider_rows()
        if op == "add":
            row = provider_account(data, catalog)
            if any(r["group"] == row["group"] and (r["rpm"],r["daily"]) != (row["rpm"],row["daily"]) for r in rows):
                raise ValueError("Use os mesmos limites para todas as contas deste grupo.")
            credential(row, "store", data.get("secret","").strip())
            rows.append(row)
        elif op != "list":
            i = next(i for i,r in enumerate(rows) if r["id"]==data["id"])
            row = rows[i]
            if op == "remove":
                credential(row,"clear")
                rows.pop(i)
            elif op == "toggle":
                row["enabled"] = not row["enabled"]
            elif op == "up" and i:
                rows[i-1], rows[i] = row, rows[i-1]
            elif op == "model" and data["model"].strip().isprintable() and data["model"].strip():
                row["model"] = data["model"].strip()
            else:
                raise ValueError("Operação inválida.")
        if op != "list":
            private_json(PROVIDER_DIR/"accounts.json", rows)
        return dict(rows=[dict(r, usage=provider_usage(r)) for r in rows])


def provider_ui(catalog):
    import sys
    try:
        result = provider_action(json.load(sys.stdin), catalog)
    except urllib.error.HTTPError as error:
        result = dict(error="HTTP "+str(error.code))
    except (ValueError, OSError, KeyError, TypeError, StopIteration) as error:
        result = dict(error=str(error) if type(error) is ValueError else "Não foi possível consultar a configuração ou a API.")
    print(json.dumps(result))
