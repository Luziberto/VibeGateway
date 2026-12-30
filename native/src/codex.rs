use anyhow::{bail, ensure, Context, Result};
use serde_json::{json, Value as V};
use std::{
    collections::HashMap,
    io::{BufRead, BufReader, Write},
    path::Path,
    process::{Child, ChildStdin, Command, Stdio},
    sync::mpsc::{sync_channel, Receiver, TryRecvError},
    thread,
    time::{Duration, Instant},
};

#[derive(Default)]
struct Turn {
    id: String,
    item: String,
    text: String,
}
pub struct Codex {
    child: Child,
    stdin: Option<ChildStdin>,
    incoming: Receiver<V>,
    seq: u64,
    cwd: String,
    #[cfg(test)]
    known: std::collections::HashSet<String>,
    running: HashMap<String, Turn>,
    identity: Option<V>,
    changed: bool,
    limits: V,
    last: Option<Instant>,
    version: String,
}
fn s(v: &V) -> &str {
    v.as_str().unwrap_or_default()
}
#[cfg(test)]
fn transcript(data: &V) -> Vec<V> {
    let mut result = vec![];
    for turn in data.as_array().into_iter().flatten().rev() {
        for item in item_list(turn) {
            match s(&item["type"]) {
                "agentMessage" => result.push(json!({"role":"agent","text":item["text"]})),
                "userMessage" => {
                    let text = item["content"]
                        .as_array()
                        .into_iter()
                        .flatten()
                        .map(|c| {
                            if c["type"] == "text" {
                                s(&c["text"])
                            } else {
                                "[Anexo]"
                            }
                        })
                        .collect::<Vec<_>>()
                        .join("\n");
                    result.push(json!({"role":"user","text":text}))
                }
                _ => {}
            }
        }
        let error = match s(&turn["status"]) {
            "interrupted" => "Execução interrompida.",
            "failed" if turn["error"]["codexErrorInfo"] == "usageLimitExceeded" => {
                "Limite atingido. Aguarde a renovação para continuar."
            }
            "failed" => "A execução falhou. Confira o Codex antes de reenviar.",
            _ => continue,
        };
        result.push(json!({"role":"error","text":error}))
    }
    result
}
#[cfg(test)]
fn item_list(turn: &V) -> impl Iterator<Item = &V> {
    turn["items"].as_array().into_iter().flatten()
}
pub fn use_profile(command: &mut Command, home: Option<&Path>) {
    if let Some(home) = home {
        command.env("CODEX_HOME", home);
        for key in ["CODEX_API_KEY", "OPENAI_API_KEY", "CODEX_ACCESS_TOKEN", "CODEX_CLI_PATH"] {
            command.env_remove(key);
        }
    }
}
impl Codex {
    pub fn start(cwd: &str, home: Option<&Path>) -> Result<Self> {
        ensure!(
            Path::new(cwd).is_absolute() && Path::new(cwd).is_dir(),
            "Escolha uma pasta de projeto existente."
        );
        let mut command = Command::new("codex");
        use_profile(&mut command, home);
        Self::spawn(cwd, command)
    }

    pub fn manager(home: Option<&Path>) -> Result<Self> {
        let mut command = Command::new("/usr/lib/chatgpt/resources/codex");
        for key in [
            "CODEX_API_KEY",
            "OPENAI_API_KEY",
            "CODEX_CLI_PATH",
            "CODEX_ACCESS_TOKEN",
        ] {
            command.env_remove(key);
        }
        use_profile(&mut command, home);
        Self::spawn("/", command)
    }

    pub fn wait_login(&mut self, id: &str) -> Result<()> {
        let end = Instant::now() + Duration::from_secs(180);
        while Instant::now() < end {
            let v = self.incoming.recv_timeout(end.saturating_duration_since(Instant::now()))
                .context("Login expirou.")?;
            if v["method"] == "account/login/completed" && v["params"]["loginId"] == id {
                ensure!(
                    v["params"]["success"] == true,
                    "Login cancelado ou recusado."
                );
                return Ok(());
            }
            self.event(v)?;
        }
        bail!("Login expirou.")
    }

    pub fn quota_report(&mut self) -> Result<(V, V)> {
        let plan = self.account()?;
        let limits = self.fetch_limits()?;
        let identity = self.identity().context("Identidade indisponível.")?;
        let windows: Vec<_> = limits
            .as_array()
            .into_iter()
            .flatten()
            .filter(|w| w["usedPercent"].as_f64().is_some_and(|v| v >= 0.0))
            .map(|w| {
                json!({
                    "usedPercent": w["usedPercent"],
                    "windowDurationMins": w["windowDurationMins"],
                    "resetsAt": w["resetsAt"]
                })
            })
            .collect();
        ensure!(!windows.is_empty(), "Cotas indisponíveis.");
        Ok((identity, json!({"plan": plan, "limits": windows})))
    }

    fn spawn(cwd: &str, mut command: Command) -> Result<Self> {
        let child = command
            .args(["app-server", "--listen", "stdio://"])
            .current_dir(cwd)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .context("Codex CLI indisponível. Verifique o PATH.")?;
        Self::from_child(cwd, child)
    }
    fn from_child(cwd: &str, mut child: Child) -> Result<Self> {
        let stdin = child.stdin.take();
        let out = child.stdout.take().unwrap();
        let (tx, incoming) = sync_channel(128);
        thread::spawn(move || {
            for line in BufReader::new(out).lines().map_while(Result::ok) {
                if let Ok(v) = serde_json::from_str(&line) {
                    if tx.send(v).is_err() {
                        break;
                    }
                }
            }
        });
        let mut c = Self {
            child,
            stdin,
            incoming,
            seq: 0,
            cwd: cwd.into(),
            #[cfg(test)]
            known: std::collections::HashSet::new(),
            running: HashMap::new(),
            identity: None,
            changed: false,
            limits: json!([]),
            last: None,
            version: String::new(),
        };
        let info=c.call("initialize",json!({"clientInfo":{"name":"vibegateway","title":"VibeGateway","version":env!("CARGO_PKG_VERSION")},"capabilities":{"experimentalApi":true}}))?;
        c.version = s(&info["userAgent"])
            .split_whitespace()
            .next()
            .unwrap_or("Codex")
            .into();
        c.write(json!({"method":"initialized"}))?;
        Ok(c)
    }
    fn write(&mut self, v: V) -> Result<()> {
        writeln!(self.stdin.as_mut().unwrap(), "{v}")?;
        Ok(())
    }
    fn event(&mut self, v: V) -> Result<()> {
        if !v["id"].is_null() {
            if v["method"].is_string() {
                self.write(json!({"id":v["id"],"error":{"code":-32601,"message":"Interactive tools disabled"}}))?;
            }
            return Ok(());
        }
        let p = &v["params"];
        let id = s(&p["threadId"]);
        match s(&v["method"]) {
            "turn/started" => {
                self.running.insert(
                    id.into(),
                    Turn {
                        id: s(&p["turn"]["id"]).into(),
                        ..Default::default()
                    },
                );
            }
            "turn/completed" => {
                if self
                    .running
                    .get(id)
                    .is_some_and(|t| t.id == p["turn"]["id"])
                {
                    self.running.remove(id);
                }
            }
            "item/agentMessage/delta" => {
                if let Some(t) = self.running.get_mut(id).filter(|t| t.id == p["turnId"]) {
                    if t.item != p["itemId"] {
                        t.item = s(&p["itemId"]).into();
                        t.text.clear();
                    }
                    t.text.push_str(s(&p["delta"]));
                    if t.text.len() > 128000 {
                        let mut n = t.text.len() - 128000;
                        while !t.text.is_char_boundary(n) {
                            n += 1
                        }
                        t.text.drain(..n);
                    }
                }
            }
            "account/updated" if self.identity.is_some() => self.changed = true,
            "account/rateLimits/updated" => self.last = None,
            _ => {}
        }
        Ok(())
    }
    pub fn pump(&mut self) -> Result<()> {
        for _ in 0..256 {
            match self.incoming.try_recv() {
                Ok(v) => self.event(v)?,
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) => {
                    self.running.clear();
                    bail!("Codex encerrado. Reconecte o projeto.")
                }
            }
        }
        Ok(())
    }
    pub fn call(&mut self, method: &str, params: V) -> Result<V> {
        self.seq += 1;
        self.write(json!({"id":self.seq,"method":method,"params":params}))?;
        let end = Instant::now() + Duration::from_secs(25);
        loop {
            let v = self
                .incoming
                .recv_timeout(end.saturating_duration_since(Instant::now()))
                .context("Codex sem resposta. Confira o chat antes de reenviar.")?;
            if v["id"] == self.seq && v["method"].is_null() {
                ensure!(
                    v["error"].is_null(),
                    "Codex recusou {method} ({}). Confira o login e a versão.",
                    v["error"]["code"]
                );
                ensure!(
                    !self.changed,
                    "A conta mudou. Desconecte antes de continuar."
                );
                return Ok(v["result"].clone());
            }
            self.event(v)?;
            ensure!(Instant::now() < end, "Tempo de resposta esgotado.")
        }
    }
    fn account(&mut self) -> Result<V> {
        let r = self.call("account/read", json!({"refreshToken":false}))?;
        let a = &r["account"];
        ensure!(
            a["type"] == "chatgpt" && !s(&a["email"]).is_empty(),
            "Faça login no Codex CLI com o ChatGPT."
        );
        let key = json!([r["userId"], a["email"], a["workspaceName"]]);
        if self.identity.as_ref().is_some_and(|k| k != &key) {
            self.changed = true;
            bail!("A conta mudou. Reconecte o projeto.")
        }
        self.identity = Some(key);
        Ok(a["planType"].clone())
    }
    pub fn identity(&self) -> Option<V> {
        if self.changed {
            None
        } else {
            self.identity.clone()
        }
    }
    pub fn busy(&self) -> bool {
        !self.running.is_empty()
    }
    pub fn usage(&mut self) -> Result<V> {
        self.account()?;
        self.fetch_limits()
    }
    fn fetch_limits(&mut self) -> Result<V> {
        if !self.last.is_some_and(|t| t.elapsed().as_secs() < 60) {
            let r = self.call("account/rateLimits/read", json!({}));
            ensure!(!self.changed, "A conta mudou.");
            let r = r.unwrap_or_default();
            self.limits = V::Array(
                ["primary", "secondary"]
                    .iter()
                    .map(|k| r["rateLimits"][*k].clone())
                    .filter(V::is_object)
                    .collect(),
            );
            self.last = Some(Instant::now());
        }
        Ok(self.limits.clone())
    }
    pub fn panel_snapshot(&mut self) -> Result<V> {
        self.pump()?;
        let plan = self.account()?;
        let limits = self.fetch_limits()?;
        Ok(json!({"sessions":[], "project":self.cwd, "version":self.version,
                  "demo":false, "plan":plan, "limits":limits}))
    }

    #[cfg(test)]
    pub fn snapshot(&mut self) -> Result<V> {
        let plan = self.account()?;
        let r=self.call("thread/list",json!({"cwd":self.cwd,"currentAccountOnly":true,"archived":false,"limit":100,"sortKey":"updated_at"}))?;
        let project = Path::new(&self.cwd)
            .file_name()
            .unwrap_or_default()
            .to_string_lossy()
            .into_owned();
        let mut sessions = vec![];
        for t in r["data"].as_array().context("Lista de sessões inválida")? {
            if t["cwd"] != self.cwd {
                continue;
            }
            let id = s(&t["id"]);
            if id.is_empty() {
                continue;
            }
            self.known.insert(id.into());
            let title = [s(&t["name"]), s(&t["preview"]), "Sem título"]
                .into_iter()
                .find(|v| !v.is_empty())
                .unwrap()
                .chars()
                .take(100)
                .collect::<String>();
            let status = if self.running.contains_key(id) || t["status"]["type"] == "active" {
                "active"
            } else if t["status"]["type"] == "systemError" {
                "error"
            } else {
                "idle"
            };
            sessions.push(json!({"id":id,"title":title,"status":status,"project":project,"model":t["model"],"created":t["createdAt"].as_u64().unwrap_or(0)*1000,"updated":t["updatedAt"].as_u64().unwrap_or(0)*1000}))
        }
        let limits = self.fetch_limits()?;
        Ok(
            json!({"sessions":sessions,"project":project,"version":self.version,"demo":false,"plan":plan,"limits":limits,"more":r["nextCursor"].is_string()}),
        )
    }
    #[cfg(test)]
    pub fn request(&mut self, name: &str, data: &V) -> Result<V> {
        self.pump()?;
        if name == "snapshot" {
            return self.snapshot();
        }
        let id = s(&data["id"]);
        ensure!(
            !self.changed && ((name == "send" && id.is_empty()) || self.known.contains(id)),
            "Sessão indisponível nesta conta e projeto."
        );
        if name == "progress" {
            let t = self.running.get(id);
            return Ok(
                json!({"active":t.is_some(),"text":t.map(|t|t.text.as_str()).unwrap_or_default()}),
            );
        }
        self.account()?;
        match name {
            "history" => {
                let r=self.call("thread/turns/list",json!({"threadId":id,"itemsView":"full","sortDirection":"desc","limit":20,"cursor":data["cursor"]}))?;
                Ok(
                    json!({"messages":transcript(&r["data"]),"active":self.running.contains_key(id)||r["data"][0]["status"]=="inProgress","cursor":r["nextCursor"]}),
                )
            }
            "send" => {
                let text = s(&data["text"]).trim();
                ensure!(
                    !text.is_empty() && text.chars().count() <= 16000,
                    "Mensagem inválida."
                );
                ensure!(!self.running.contains_key(id), "Execução em andamento.");
                let r = if id.is_empty() {
                    self.call(
                        "thread/start",
                        json!({"cwd":self.cwd,"sandbox":"read-only","approvalPolicy":"never"}),
                    )?
                } else {
                    self.call("thread/resume",json!({"threadId":id,"excludeTurns":true,"sandbox":"read-only","approvalPolicy":"never"}))?
                };
                let t = &r["thread"];
                let new_id = s(&t["id"]);
                ensure!(
                    !new_id.is_empty()
                        && t["cwd"] == self.cwd
                        && (id.is_empty() || new_id == id)
                        && t["status"]["type"] != "active",
                    "Projeto diferente ou sessão ocupada."
                );
                self.known.insert(new_id.into());
                let turn=self.call("turn/start",json!({"threadId":new_id,"approvalPolicy":"never","sandboxPolicy":{"type":"readOnly","networkAccess":false},"input":[{"type":"text","text":text,"text_elements":[]}]}))?;
                if turn["turn"]["status"] == "inProgress" {
                    self.running.entry(new_id.into()).or_insert_with(|| Turn {
                        id: s(&turn["turn"]["id"]).into(),
                        ..Default::default()
                    });
                }
                Ok(json!({"id":new_id}))
            }
            "stop" => {
                let t = self
                    .running
                    .get(id)
                    .context("Nenhuma execução do gateway para interromper.")?;
                self.call("turn/interrupt", json!({"threadId":id,"turnId":t.id}))?;
                Ok(json!({}))
            }
            _ => bail!("Operação desconhecida."),
        }
    }
}
impl Drop for Codex {
    fn drop(&mut self) {
        self.stdin.take();
        for _ in 0..30 {
            if let Ok(Some(_)) = self.child.try_wait() {
                return;
            }
            thread::sleep(Duration::from_millis(50))
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn text_only_in_chronological_order() {
        let turns = json!([{"status":"failed","error":{"codexErrorInfo":"usageLimitExceeded"},"items":[{"type":"reasoning","text":"private"}]},{"items":[{"type":"userMessage","content":[{"type":"text","text":"Teste"}]}]}]);
        let m = transcript(&turns);
        assert_eq!(m.len(), 2);
        assert_eq!(m[0]["text"], "Teste");
        assert_eq!(m[1]["role"], "error")
    }

    #[test]
    fn switch_session_in_same_server() -> Result<()> {
        let child = Command::new("node")
            .arg("../tests/fixture-native.mjs")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()?;
        let mut client = Codex::from_child("/fixture", child)?;
        assert!(
            crate::quotas::run(&mut client, &json!({"op":"switch","sessionId":"unknown"})).is_err()
        );
        let rows = crate::quotas::run(&mut client, &json!({"op":"switch","sessionId":"b"}))?;
        assert_eq!(rows[0]["active"], false);
        assert!(rows[0]["limits"].is_null());
        assert_eq!(rows[1]["active"], true);
        assert_eq!(rows[1]["limits"][0]["usedPercent"], 22);
        Ok(())
    }

    #[test]
    #[ignore = "consults the signed-in account without sending a prompt"]
    fn read_local_accounts() -> Result<()> {
        let rows = crate::quotas::run(&mut Codex::manager(None)?, &json!({"op":"list"}))?;
        let rows = rows.as_array().unwrap();
        eprintln!(
            "Contas: {}, ativas: {}, com cota: {}",
            rows.len(),
            rows.iter().filter(|r| r["active"] == true).count(),
            rows.iter().filter(|r| r["limits"].is_array()).count()
        );
        assert_eq!(rows.iter().filter(|r| r["active"] == true).count(), 1);
        assert!(rows.iter().any(|r| r["limits"].is_array()));
        Ok(())
    }

    #[test]
    fn protocol_and_scope() -> Result<()> {
        let child = Command::new("node")
            .arg("../tests/fixture-native.mjs")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()?;
        let mut c = Codex::from_child("/fixture", child)?;
        let (_, report) = c.quota_report()?;
        assert_eq!(report["limits"][0]["usedPercent"], 22);
        assert!(!report.to_string().contains("example.invalid"));
        let panel = c.panel_snapshot()?;
        assert_eq!(panel["sessions"], json!([]));
        assert_eq!(panel["limits"][0]["usedPercent"], 22);
        let snap = c.snapshot()?;
        assert_eq!(snap["sessions"].as_array().unwrap().len(), 1);
        assert_eq!(snap["limits"][0]["usedPercent"], 22);
        assert!(c.request("history", &json!({"id":"outside"})).is_err());
        for id in ["", "t"] {
            assert_eq!(
                c.request("send", &json!({"id":id,"text":"ping"}))?["id"],
                "t"
            );
            assert!(c.busy());
            assert!(c
                .request("send", &json!({"id":"t","text":"duplicate"}))
                .is_err());
            assert_eq!(c.request("progress", &json!({"id":"t"}))?["text"], "stream");
            c.request("stop", &json!({"id":"t"}))?;
            assert!(!c.busy());
            assert_eq!(
                c.request("history", &json!({"id":"t"}))?["messages"][0]["text"],
                "ok"
            );
        }
        c.event(json!({"method":"account/updated","params":{}}))?;
        assert!(c.request("history", &json!({"id":"t"})).is_err());
        Ok(())
    }
}
