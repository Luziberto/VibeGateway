// The supervisor owns the official process and the private socket directory.
// Desktop adapters only own their individual WebSocket connections.
use super::{profile, OFFICIAL};
use anyhow::{ensure, Context, Result};
use fs2::FileExt;
use serde_json::{json, Value};
use std::{
    ffi::OsString,
    fs::{self, File, OpenOptions},
    io::Write,
    os::unix::fs::{OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
    process::Stdio,
    time::Duration,
};
use tokio::{
    net::UnixStream,
    process::{Child, Command},
    signal::unix::{signal, SignalKind},
    time::{sleep, timeout},
};
use tokio_tungstenite::{client_async, WebSocketStream};

pub type Socket = WebSocketStream<UnixStream>;

pub struct Server {
    _dir: tempfile::TempDir,
    path: PathBuf,
    child: Child,
}

impl Server {
    pub async fn start(args: Vec<OsString>) -> Result<Self> {
        let dir = tempfile::Builder::new()
            .prefix("vg-")
            .permissions(fs::Permissions::from_mode(0o700))
            .tempdir_in("/tmp")?;
        let path = dir.path().join("app.sock");
        let mut child = Command::new(OFFICIAL)
            .args(args)
            .arg(format!("--listen=unix://{}", path.display()))
            .env_remove("CODEX_CLI_PATH")
            .env_remove("VIBEGATEWAY_SERVER_PID")
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .kill_on_drop(true)
            .spawn()
            .context("Não foi possível iniciar o Codex oficial.")?;
        let ready = async {
            while !path.exists() {
                sleep(Duration::from_millis(30)).await;
            }
        };
        tokio::select! {
            r=timeout(Duration::from_secs(18),ready)=>r.context("Tempo esgotado aguardando socket do Codex.")?,
            ended=child.wait()=>anyhow::bail!("Codex encerrou durante a inicialização: {}",ended?),
        }
        Ok(Self {
            _dir: dir,
            path,
            child,
        })
    }

    fn endpoint(&self) -> Value {
        json!({"pid":std::process::id(),"codexPid":self.child.id(),"socket":self.path})
    }

    pub async fn connect(&self) -> Result<Socket> {
        connect(&self.endpoint()).await
    }

    pub async fn stop(&mut self) {
        if let Some(pid) = self.child.id() {
            let _ = Command::new("/usr/bin/kill")
                .args(["-TERM", &pid.to_string()])
                .status()
                .await;
            if timeout(Duration::from_secs(3), self.child.wait())
                .await
                .is_err()
            {
                let _ = self.child.kill().await;
            }
        }
    }
}

async fn connect(info: &Value) -> Result<Socket> {
    let path = info["socket"].as_str().context("Socket não informado.")?;
    timeout(Duration::from_secs(8), async {
        let stream = UnixStream::connect(path)
            .await
            .context("Servidor local indisponível.")?;
        let peer = stream.peer_cred()?;
        ensure!(
            peer.pid().is_some_and(|p| info["codexPid"] == p),
            "O processo do socket mudou."
        );
        let (ws, _) = client_async("ws://localhost/", stream).await?;
        Ok(ws)
    })
    .await
    .context("Tempo esgotado conectando ao servidor.")?
}

fn lock(dir: &Path) -> Result<File> {
    Ok(OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .mode(0o600)
        .open(dir.join("server.lock"))?)
}

pub fn endpoint(dir: &Path) -> Result<Option<Value>> {
    match lock(dir)?.try_lock_exclusive() {
        Ok(()) => Ok(None),
        Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => {
            let data = fs::read(dir.join("server.json")).context("Servidor em inicialização.")?;
            Ok(Some(serde_json::from_slice(&data)?))
        }
        Err(e) => Err(e.into()),
    }
}

pub async fn attach(dir: &Path, expected: &str) -> Result<Socket> {
    let info = endpoint(dir)?.context("Inicie o VibeGateway com --server.")?;
    ensure!(
        info["codexPid"]
            .as_u64()
            .is_some_and(|pid| pid.to_string() == expected),
        "O servidor mudou. Reabra o Desktop pelo VibeGateway."
    );
    connect(&info).await
}

pub async fn status() -> Result<Value> {
    let Some(info) = endpoint(&profile()?)? else {
        return Ok(json!({"ready":false}));
    };
    let mut client = connect(&info).await?;
    client.close(None).await?;
    Ok(json!({"ready":true,"pid":info["pid"],"codexPid":info["codexPid"]}))
}

pub async fn run() -> Result<()> {
    let dir = profile()?;
    let guard = lock(&dir)?;
    guard
        .try_lock_exclusive()
        .context("Já existe um servidor neste perfil.")?;
    let file = dir.join("server.json");
    if file.exists() {
        fs::remove_file(&file)?;
    }
    let mut term = signal(SignalKind::terminate())?;
    let mut interrupt = signal(SignalKind::interrupt())?;
    let mut server = Server::start(vec!["app-server".into()]).await?;
    let mut probe = server.connect().await?;
    probe.close(None).await?;
    let mut tmp = tempfile::NamedTempFile::new_in(&dir)?;
    writeln!(tmp, "{}", server.endpoint())?;
    tmp.persist(&file)?;
    println!(
        "{}",
        json!({"ready":true,"pid":std::process::id(),"codexPid":server.child.id()})
    );
    let ended = tokio::select! {
        r=server.child.wait()=>Some(r),
        _=term.recv()=>None,
        _=interrupt.recv()=>None,
    };
    let removed = fs::remove_file(file);
    server.stop().await;
    removed?;
    if let Some(result) = ended {
        anyhow::bail!("App Server encerrou: {}", result?)
    }
    Ok(())
}
