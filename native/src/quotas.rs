#[path = "login_window.rs"]
mod login_window;
#[path = "device.rs"]
mod device;
use crate::codex::Codex;
use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::{
    process::Command,
    sync::{Arc, Mutex, atomic::{AtomicBool, Ordering}},
    os::unix::fs::DirBuilderExt,
    thread::{self, JoinHandle},
};

#[derive(Default)]
struct Login {
    label: String,
    device: bool,
    code: Mutex<Option<String>>,
    cancelled: AtomicBool,
    verifying: AtomicBool,
}

#[derive(Default)]
pub struct Monitor {
    worker: Option<JoinHandle<Result<Value>>>,
    last: Option<Value>,
    login: Option<Arc<Login>>,
}

impl Monitor {
    pub fn busy(&self) -> bool {
        self.worker.as_ref().is_some_and(|w| !w.is_finished())
    }

    pub fn poll(&mut self, data: &Value, home: Option<std::path::PathBuf>) -> Result<Value> {
        if data["op"] == "openDevice" {
            ensure!(self.login.as_ref().is_some_and(|l| l.code.lock().unwrap().is_some()
                && !l.verifying.load(Ordering::Acquire)) && self.busy(), "Login expirou.");
            open_browser(device::PAGE)?;
            return Ok(Value::Null);
        }
        if data["op"] == "cancelLogin" {
            if let Some(login) = &self.login {
                login.cancelled.store(true, Ordering::Release);
            }
            return Ok(json!({"busy":self.worker.is_some()}));
        }
        if self.worker.as_ref().is_some_and(|w| w.is_finished()) {
            let worker = self.worker.take().unwrap();
            let adding = self.login.take().is_some();
            let result = worker.join().map_err(|_| anyhow::anyhow!("Consulta interrompida."))??;
            if adding {
                return Ok(json!({"busy":false,"added":true,"rows":self.last}));
            }
            self.last = Some(result);
        }
        if let Some(op) = data["op"].as_str() {
            if self.worker.is_some() && op == "list" && self.login.is_none() {
                return Ok(json!({"busy":true}));
            }
            if op == "list" && self.login.is_some() {
                return Ok(self.status());
            }
            ensure!(self.worker.is_none(), "Aguarde a operação atual.");
            ensure!(
                matches!(op, "list" | "switch" | "login" | "sync" | "refresh"),
                "Operação inválida."
            );
            if op == "login" {
                let label = data["label"].as_str().unwrap_or("").trim();
                ensure!(!label.is_empty() && label.chars().count()<=48 && !label.contains('@'), "Nome inválido ou já utilizado.");
                let login = Arc::new(Login {
                    label: label.to_owned(),
                    device: data["device"] == true,
                    ..Login::default()
                });
                self.login = Some(login.clone());
                self.worker = Some(thread::spawn(move || add_account(login)));
                return Ok(self.status());
            }
            let data = data.clone();
            self.worker = Some(thread::spawn(move || {
                if data["op"] == "sync" || data["op"] == "refresh" {
                    let result = Command::new("/usr/bin/python3")
                        .args(["-I", "-B", "-c", include_str!("library.py"), if data["op"] == "sync" { "projects" } else { "quotas" }])
                        .output()?;
                    ensure!(
                        result.status.success(),
                        "Não foi possível atualizar o índice de perfis."
                    );
                }
                let mut client = Codex::manager(home.as_deref())?;
                run(&mut client, &data)
            }));
        }
        Ok(self.status())
    }

    fn status(&self) -> Value {
        let code = self.login.as_ref().and_then(|l| l.code.lock().ok()?.clone());
        let verifying = self.login.as_ref().is_some_and(|l| l.verifying.load(Ordering::Acquire));
        let device = self.login.as_ref().is_some_and(|l| l.device);
        json!({"device":device,"verifying":verifying,"busy":self.worker.is_some(),"rows":self.last,"login":self.login.is_some(),"code":code})
    }
}

fn open_browser(url: &str) -> Result<()> {
    ensure!(
        url.starts_with("https://auth.openai.com/") || url.starts_with("https://chatgpt.com/"),
        "URL de login inesperada."
    );
    let mut browser = Command::new("xdg-open").arg(url).spawn()
        .context("Não foi possível abrir o navegador.")?;
    thread::spawn(move || { let _ = browser.wait(); });
    Ok(())
}

fn login(client: &mut Codex, url: &str, id: &str) -> Result<()> {
    open_browser(url)?;
    client.wait_login(id)
}

fn add_account(login: Arc<Login>) -> Result<Value> {
    use std::{env, path::PathBuf};
    let root = env::var_os("XDG_DATA_HOME").filter(|p| !p.is_empty()).map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|p| PathBuf::from(p).join(".local/share")))
        .context("Pasta de dados ausente.")?.join("vibegateway-native/profiles");
    std::fs::DirBuilder::new().mode(0o700).recursive(true).create(&root)?;
    let dir = tempfile::Builder::new().prefix("profile-").rand_bytes(12).tempdir_in(root)?;
    let root = dir.path();
    let home = root.join("codex-home");
    use std::os::unix::fs::PermissionsExt;
    std::fs::set_permissions(root, std::fs::Permissions::from_mode(0o700))?;
    std::fs::DirBuilder::new().mode(0o700).create(&home)?;
    std::fs::write(home.join("config.toml"), "cli_auth_credentials_store = \"file\"\n")?;
    let window = if login.device {
        device::start(&home, &login)?;
        None
    } else {
        Some(login_window::Window::open(root, &login)?)
    };
    login.verifying.store(true, Ordering::Release);
    login.code.lock().unwrap().take();
    ensure!(!login.cancelled.load(Ordering::Acquire), "Login cancelado.");
    let status = Command::new("/usr/bin/python3")
        .args(["-I","-B","-c",include_str!("library.py"),"register-login"])
        .arg(root.file_name().unwrap()).arg(&home).arg(&login.label).output()?.status;
    ensure!(status.code()!=Some(4), "Esta conta já está vinculada.");
    ensure!(status.success(), "Não foi possível confirmar a conta no Codex.");
    let _ = dir.keep();
    if let Some(window) = window { window.release(); }
    Ok(Value::Null)
}

pub fn run(client: &mut Codex, data: &Value) -> Result<Value> {
    ensure!(data["op"] != "login", "Use um perfil isolado.");
    let mut list = client.call(
        "accountSession/list",
        json!({"refreshWorkspaceMetadata":false}),
    )?;
    if data["op"] == "switch" {
        let target = data["sessionId"].as_str().context("Selecione uma conta.")?;
        let session = list["sessions"]
            .as_array()
            .into_iter()
            .flatten()
            .find(|s| s["sessionId"] == target)
            .context("Conta não encontrada.")?;
        let workspace = session["selectedWorkspaceAccountId"]
            .as_str()
            .or_else(|| {
                session["workspaces"]
                    .as_array()
                    .filter(|ws| ws.len() == 1)
                    .and_then(|ws| ws[0]["accountId"].as_str())
            })
            .context("Escolha o espaço de trabalho no Codex.")?;
        list = client.call(
            "accountSession/switch",
            json!({"sessionId":target,"accountId":workspace,"allowBrowserLogin":true}),
        )?;
        if let (Some(url), Some(id)) = (list["auth_url"].as_str(), list["login_id"].as_str()) {
            login(client, url, id)?;
            list = client.call("accountSession/list", json!({}))?;
        }
        ensure!(
            list["activeSessionId"] == target,
            "O Codex não confirmou a troca."
        );
    }
    let sessions = list["sessions"]
        .as_array()
        .context("Lista de contas indisponível.")?;
    let mut rows = vec![];
    for s in sessions {
        let active = s["isActive"] == true && list["activeSessionId"] == s["sessionId"];
        let mut row = json!({"id":s["sessionId"],"workspace":s["selectedWorkspaceAccountId"],
            "name":s["email"].as_str().or(s["displayName"].as_str()).unwrap_or("Conta ChatGPT"),"active":active});
        if active {
            if let Ok((identity, report)) = client.quota_report() {
                let matches = if s["userId"].is_string() && identity[0].is_string() {
                    identity[0] == s["userId"]
                } else {
                    identity[1].is_string() && identity[1] == s["email"]
                };
                if matches {
                    row["plan"] = report["plan"].clone();
                    row["limits"] = report["limits"].clone();
                }
            }
        }
        rows.push(row);
    }
    Ok(Value::Array(rows))
}

// Do not leave a pending CLI or a partial profile behind on a normal exit.
impl Drop for Monitor {
    fn drop(&mut self) {
        if let Some(login) = self.login.take() {
            login.cancelled.store(true, Ordering::Release);
            if let Some(worker) = self.worker.take() {
                let _ = worker.join();
            }
        }
    }
}
