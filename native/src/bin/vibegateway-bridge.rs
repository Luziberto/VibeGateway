// Linux Desktop adapter. stdin/stdout belong exclusively to the JSON-RPC protocol.
use anyhow::{ensure, Context, Result};
use futures_util::StreamExt;
use serde_json::{json, Value};
use std::{
    env,
    ffi::OsString,
    fs,
    io::{self, BufRead, Write},
    os::unix::process::CommandExt,
    path::{Path, PathBuf},
    process::Command,
    thread,
};
use tokio::signal::unix::{signal, SignalKind};
#[path = "../server.rs"]
mod server;
#[path = "../ssh.rs"]
#[allow(dead_code)]
mod ssh;
#[path = "../managed_ssh.rs"]
mod managed_ssh;

const OFFICIAL: &str = "/usr/lib/chatgpt/resources/codex";
const DESKTOP: &str = "/usr/lib/chatgpt/ChatGPT";

#[path = "../alternate.rs"]
mod alternate;
#[path = "../desktop_profile.rs"]
mod desktop_profile;
use desktop_profile::{profile, read_status};
fn configure(dir: &Path, chat: &str) -> Result<()> {
    let path = dir.join("alternate.json");
    if chat == "off" {
        if path.exists() {
            fs::remove_file(path)?;
        }
        return Ok(());
    }
    ensure!(
        chat.len() == 36
            && chat.bytes().enumerate().all(|(i, c)| {
                if matches!(i, 8 | 13 | 18 | 23) {
                    c == b'-'
                } else {
                    c.is_ascii_hexdigit()
                }
            }),
        "Informe o ID completo do chat."
    );
    let status = read_status(dir);
    ensure!(
        status["ready"] == true,
        "Abra o Desktop pelo Bridge primeiro."
    );
    let mut tmp = tempfile::NamedTempFile::new_in(dir)?;
    writeln!(tmp, "{}", json!({"pid":status["pid"],"thread":chat}))?;
    tmp.persist(path)?;
    Ok(())
}

fn draft_desktop() -> Command {
    let mut cmd = Command::new("/usr/bin/python3");
    cmd.args(["-I", "-B", "-c", include_str!("../draft.py"), DESKTOP]);
    cmd
}

#[path = "../provider_embed.rs"]
mod provider_embed;
const TRANSPORT: &str = concat!(
    "import sys\nexec(sys.argv.pop(1))\n",
    include_str!("../library.py"),
    "\n",
    include_str!("../failover.py"),
    "\n", include_str!("../quota_wait.py"),
    "\n",
    include_str!("../desktop.py")
);

fn launch(required: bool) -> Result<()> {
    let root = profile()?;
    let endpoint = server::endpoint(&root)?;
    ensure!(
        !required || endpoint.is_some(),
        "Inicie o VibeGateway com --server."
    );
    // Electron reads the sidebar before it starts the app-server.
    let status = Command::new("/usr/bin/python3")
        .args(["-I", "-B", "-c", TRANSPORT, provider_embed::PROVIDERS, "desktop", "sidebar"])
        .status()?;
    ensure!(status.success(), "Falha ao preparar a barra lateral compartilhada.");
    let mut desktop = draft_desktop();
    desktop.env_remove("VIBEGATEWAY_SERVER_PID");
    desktop.env("VIBEGATEWAY_LIBRARY", "1");
    managed_ssh::install(&mut desktop, &root)?;
    let dir = if let Some(info) = endpoint {
        let pid = info["codexPid"].as_u64().context("Servidor sem PID.")?;
        desktop.env("VIBEGATEWAY_SERVER_PID", pid.to_string());
        root.join("electron-server")
    } else {
        root.join("electron")
    };
    ensure!(Path::new(OFFICIAL).is_file(), "CLI do Desktop ausente");
    let err = desktop
        .env("CODEX_CLI_PATH", env::current_exe()?)
        .env("CODEX_ELECTRON_USER_DATA_PATH", &dir)
        .env_remove("ELECTRON_RUN_AS_NODE")
        .arg(format!("--user-data-dir={}", dir.display()))
        .exec();
    Err(err.into())
}
// Auxiliary CLI invocations must retain their original transport and exit code.
fn main_session(args: &[OsString]) -> bool {
    args.iter().any(|a| a == "app-server")
        && !args.iter().any(|a| {
            let x = a.to_string_lossy();
            matches!(
                x.as_ref(),
                "--print-startup-config"
                    | "--startup-oauth"
                    | "--startup-sign-out"
                    | "--listen"
                    | "--stdio"
                    | "proxy"
                    | "daemon"
                    | "--help"
                    | "-h"
                    | "generate-json-schema"
                    | "generate-ts"
            ) || x.starts_with("--listen=")
        })
}

struct Status {
    dir: PathBuf,
    ready: bool,
    started: u64,
    completed: u64,
    failed: u64,
}
impl Status {
    fn publish(&self) -> Result<()> {
        let mut tmp = tempfile::NamedTempFile::new_in(&self.dir)?;
        let mut value = json!({"pid":std::process::id(),"ready":self.ready,"started":self.started,"completed":self.completed,"failed":self.failed});
        if let Ok(pid) = env::var("VIBEGATEWAY_SERVER_PID") {
            value["codexPid"] = json!(pid.parse::<u32>()?);
        }
        writeln!(tmp, "{value}")?;
        tmp.persist(self.dir.join("bridge.json"))?;
        Ok(())
    }
    fn observe(&mut self, line: &str) {
        if self.ready && !line.contains("turn/started") && !line.contains("turn/completed") {
            return;
        }
        let Ok(m) = serde_json::from_str::<Value>(line) else {
            return;
        };
        match m["method"].as_str() {
            Some("turn/started") => self.started += 1,
            Some("turn/completed") => {
                if m["params"]["turn"]["status"] == "completed" {
                    self.completed += 1
                } else {
                    self.failed += 1
                }
            }
            None if m["result"]["userAgent"].is_string() => self.ready = true,
            _ => return,
        }
        let _ = self.publish();
    }
}
impl Drop for Status {
    fn drop(&mut self) {
        let path = self.dir.join("bridge.json");
        if read_status(&self.dir)["pid"] == std::process::id() {
            let _ = fs::remove_file(path);
            let _ = fs::remove_file(self.dir.join("alternate.json"));
        }
    }
}
async fn relay(args: Vec<OsString>) -> Result<()> {
    let mut term = signal(SignalKind::terminate())?;
    let mut interrupt = signal(SignalKind::interrupt())?;
    let mut status = Status {
        dir: profile()?,
        ready: false,
        started: 0,
        completed: 0,
        failed: 0,
    };
    let mut local = None;
    let ws = if let Ok(pid) = env::var("VIBEGATEWAY_SERVER_PID") {
        server::attach(&status.dir, &pid).await?
    } else {
        let owned = server::Server::start(args).await?;
        let ws = owned.connect().await?;
        local = Some(owned);
        ws
    };
    // A bounded queue applies backpressure and lets shutdown proceed even with stdin open.
    let (tx, mut rx) = tokio::sync::mpsc::channel(8);
    thread::spawn(move || {
        for line in io::stdin().lock().lines() {
            if tx.blocking_send(line).is_err() {
                break;
            }
        }
    });
    let mut stdout = io::stdout().lock();
    let mut relay = alternate::Relay {
        socket: ws,
        status: &mut status,
        output: &mut stdout,
        seq: 0,
    };
    let exchange = async {
        loop {
            tokio::select! {
                line=rx.recv()=>match line {
                    Some(Ok(line)) if !line.is_empty()=>relay.outgoing(line).await?,
                    Some(Err(e))=>return Err(e.into()),
                    None=>{let _=relay.socket.close(None).await; break},
                    _=>{}
                },
                msg=relay.socket.next()=>match msg {
                    Some(msg)=>if !relay.incoming(msg?)? { break },
                    None=>break
                }
            }
        }
        Ok::<(), anyhow::Error>(())
    };
    let result = tokio::select! {
      r=exchange=>r,
      _=term.recv()=>Ok(()),_=interrupt.recv()=>Ok(()),
    };
    if let Some(mut owned) = local {
        owned.stop().await;
    }
    result
}
fn main() -> Result<()> {
    let args = env::args_os().skip(1).collect::<Vec<_>>();
    if env::args_os().next().is_some_and(|arg| Path::new(&arg).file_name().is_some_and(|s| s == "ssh")) {
        return managed_ssh::run(args);
    }
    if args.len() == 2 && args[0] == "--alternate-chat" {
        return configure(&profile()?, args[1].to_str().context("ID inválido.")?);
    }
    if args == ["--desktop-ssh"] {
        let dir = env::var_os("XDG_DATA_HOME").map(PathBuf::from)
            .unwrap_or(PathBuf::from(env::var_os("HOME").context("HOME ausente")?).join(".local/share"))
            .join("vibegateway-native/ssh/debian-local")
            .join(if env::var("VIBEGATEWAY_CENTRAL").as_deref() == Ok("1") { "central/electron" } else { "electron" });
        fs::create_dir_all(dir.join("codex-home"))?;
        let mut desktop = draft_desktop();
        for key in ["VIBEGATEWAY_LIBRARY", "VIBEGATEWAY_SERVER_PID", "OPENAI_API_KEY",
                    "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "ELECTRON_RUN_AS_NODE"] {
            desktop.env_remove(key);
        }
        return Err(desktop.env("VIBEGATEWAY_SSH", "debian-local")
            .env("CODEX_HOME", dir.join("codex-home"))
            .env("CODEX_CLI_PATH", env::current_exe()?)
            .env("CODEX_ELECTRON_USER_DATA_PATH", &dir)
            .arg(format!("--user-data-dir={}", dir.display())).exec().into());
    }
    if args == ["--ssh-integration"] {
        return Err(ssh::controller("integration").env("VIBEGATEWAY_CENTRAL","1").exec().into());
    }
    if args == ["--ssh-stdio"] {
        return Err(ssh::controller("serve").exec().into());
    }
    if args == ["--ssh-check"] {
        return Err(ssh::controller("check").exec().into());
    }
    if args == ["--ssh-rules"] {
        return Err(ssh::controller("save").exec().into());
    }
    if args == ["--ssh-scan"] {
        return Err(ssh::controller("scan").exec().into());
    }
    if args == ["--desktop"] || args == ["--desktop-server"] {
        return launch(args == ["--desktop-server"]);
    }
    if args == ["--server"] || args == ["--server-status"] {
        let rt = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()?;
        if args == ["--server"] {
            return rt.block_on(server::run());
        }
        println!("{}", rt.block_on(server::status())?);
        return Ok(());
    }
    if args == ["--status"] {
        println!("{}", read_status(&profile()?));
        return Ok(());
    }
    if !main_session(&args) {
        return Err(Command::new(OFFICIAL)
            .args(args)
            .env_remove("CODEX_CLI_PATH")
            .exec()
            .into());
    }
    if env::var("VIBEGATEWAY_SSH").as_deref() == Ok("debian-local") {
        return Err(ssh::controller("serve").exec().into());
    }
    if env::var_os("VIBEGATEWAY_LIBRARY").is_some() {
        return Err(Command::new("/usr/bin/python3")
            .args([
                "-I",
                "-B",
                "-c",
                TRANSPORT,
                provider_embed::PROVIDERS,
                "desktop",
            ])
            .arg(env::current_exe()?)
            .args(args)
            .env("VIBEGATEWAY_ROUTES", profile()?)
            .env_remove("VIBEGATEWAY_LIBRARY")
            .exec()
            .into());
    }
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?
        .block_on(relay(args))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_interactive_server() {
        for (args, yes) in [
            ("app-server --analytics-default-enabled", true),
            ("-c foo=true app-server", true),
            ("app-server proxy", false),
            ("app-server --print-startup-config", false),
            ("app-server --listen=stdio://", false),
            ("app-server --listen stdio://", false),
            ("app-server daemon version", false),
            ("--version", false),
        ] {
            assert_eq!(
                main_session(
                    &args
                        .split_whitespace()
                        .map(OsString::from)
                        .collect::<Vec<_>>()
                ),
                yes
            );
        }
    }

    #[test]
    fn status_does_not_store_messages() {
        let dir = tempfile::tempdir().unwrap();
        let mut st = Status {
            dir: dir.path().into(),
            ready: false,
            started: 0,
            completed: 0,
            failed: 0,
        };
        for msg in [
            json!({"result":{"userAgent":"fake"}}),
            json!({"method":"turn/started","params":{"turn":{"input":"secret"}}}),
            json!({"method":"turn/completed","params":{"turn":{"status":"completed","response":"secret"}}}),
            json!({"method":"turn/completed","params":{"turn":{"status":"interrupted"}}}),
            json!({"method":"item/agentMessage/delta","params":{"delta":"secret"}}),
        ] {
            st.observe(&msg.to_string())
        }
        let file = fs::read_to_string(dir.path().join("bridge.json")).unwrap();
        assert_eq!(
            serde_json::from_str::<Value>(&file).unwrap(),
            json!({"pid":std::process::id(),"ready":true,"started":1,"completed":1,"failed":1})
        );
    }
}
