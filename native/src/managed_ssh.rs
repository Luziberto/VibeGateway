// Only the Gateway-launched Desktop gets this PATH entry. Keep the original
// SSH handshake and reverse forward for desktop tools, then bridge its WebSocket.
use super::ssh;
use anyhow::{ensure, Context, Result};
use futures_util::{SinkExt, StreamExt};
use std::{
    env,
    ffi::OsString,
    fs,
    os::unix::{fs::symlink, process::CommandExt},
    path::Path,
    process::{Command, Stdio},
};
use tokio::{
    io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader},
    process::Command as Child,
};
use tokio_tungstenite::{accept_async, tungstenite::Message};

pub fn install(cmd: &mut Command, root: &Path) -> Result<()> {
    if env::var_os("VIBEGATEWAY_NATIVE_SSH").as_deref() == Some("0".as_ref()) {
        return Ok(());
    }
    let dir = root.join("managed-bin");
    fs::create_dir_all(&dir)?;
    let link = dir.join("ssh");
    let exe = env::current_exe()?;
    if fs::read_link(&link).ok().as_ref() != Some(&exe) {
        let tmp = dir.join(format!("ssh-{}", std::process::id()));
        symlink(exe, &tmp)?;
        fs::rename(tmp, link)?;
    }
    let path = env::var_os("PATH").unwrap_or_default();
    cmd.env(
        "PATH",
        env::join_paths(std::iter::once(dir).chain(env::split_paths(&path)))?,
    );
    Ok(())
}

fn probe(command: &str) -> bool {
    command.ends_with("command -v codex >/dev/null 2>&1 || exit 86; codex --version || exit 87'")
}

fn managed(args: &[OsString], target: &str) -> bool {
    let [opts @ .., host, command] = args else {
        return false;
    };
    let Some(command) = command.to_str() else {
        return false;
    };
    // Desktop also emits a bare IP when its SSH connection omits User.
    let pinned_ip = target.rsplit_once('@').is_some_and(|(_, addr)| {
        addr.parse::<std::net::IpAddr>().is_ok() && host == addr
    });
    (host == "debian-local" || host == target || pinned_ip)
        && !opts.iter().any(|s| s == "-p" || s == "-J" || s == "-F")
        && opts.iter().any(|s| s == "BatchMode=yes")
        && command.starts_with("sh -c ")
        && command.contains("CODEX_REMOTE_PAYLOAD=")
        && command.contains("printf ")
        && (probe(command)
            || (opts.first().is_some_and(|s| s == "-T")
                && command.ends_with(" && exec codex app-server proxy'")))
}

fn verify_target(output: std::process::Output, target: &str) -> Result<()> {
    ensure!(
        output.status.success() && matches_target(&String::from_utf8(output.stdout)?, target),
        "Destino SSH alterado. Reative a integração."
    );
    Ok(())
}

fn matches_target(config: &str, target: &str) -> bool {
    let field = |key: &str| {
        config
            .lines()
            .find_map(|line| line.strip_prefix(key))
            .unwrap_or("")
    };
    field("port ") == "22" && target == format!("{}@{}", field("user "), field("hostname "))
}

pub fn run(args: Vec<OsString>) -> Result<()> {
    let data = env::var_os("XDG_DATA_HOME")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(|| {
            std::path::PathBuf::from(env::var_os("HOME").unwrap_or_default()).join(".local/share")
        });
    let pin = data.join("vibegateway-native/ssh/debian-local/central/managed-target");
    let target = fs::read_to_string(pin).unwrap_or_default();
    if target.is_empty() || !managed(&args, &target) {
        return Err(Command::new("/usr/bin/ssh").args(args).exec().into());
    }
    // The forwarding tunnel and the controller must reach the same machine.
    verify_target(Command::new("/usr/bin/ssh").args(["-G", "-T", "debian-local"]).output()?, &target)?;
    // Resolve the actual tunnel too, including user/port overrides. Never
    // supply the remote command to this local configuration query.
    let tunnel = Command::new("/usr/bin/ssh")
        .arg("-G")
        .args(&args[..args.len() - 1])
        .output()?;
    verify_target(tunnel, &target)?;
    // Desktop probes the CLI before opening the WebSocket. Some reconnects
    // skip the probe, so both paths share the same idempotent installer.
    let probing = probe(args.last().unwrap().to_str().unwrap());
    let status = Command::new("/usr/bin/python3")
        .args([
            "-I",
            "-B",
            "-c",
            include_str!("ssh_bootstrap.py"),
            include_str!("ssh_install.py"),
            &target,
        ])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .status()?;
    ensure!(status.success(), "Falha ao preparar o Codex CLI remoto.");
    if probing {
        return Err(Command::new("/usr/bin/ssh").args(args).exec().into());
    }
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?;
    let result = rt.block_on(proxy(args));
    rt.shutdown_background();
    result
}

async fn proxy(mut args: Vec<OsString>) -> Result<()> {
    let command = args.pop().unwrap().into_string().unwrap();
    // Leave the original SSH process holding its forwarding socket. Only its
    // eight-byte startup marker is part of the Desktop protocol.
    let mut tunnel = Child::new("/usr/bin/ssh")
        .args(args)
        .arg(command.replace(
            " && exec codex app-server proxy'",
            " && exec cat >/dev/null'",
        ))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .kill_on_drop(true)
        .spawn()?;
    let _forward_input = tunnel.stdin.take().unwrap();
    let mut marker = [0; 8];
    tunnel
        .stdout
        .take()
        .unwrap()
        .read_exact(&mut marker)
        .await
        .context("SSH handshake")?;
    let mut out = tokio::io::stdout();
    out.write_all(&marker).await?;
    out.flush().await?;
    let mut ws = accept_async(tokio::io::join(tokio::io::stdin(), out)).await?;
    let mut bridge = Child::from(ssh::controller("managed"))
        .env("VIBEGATEWAY_CENTRAL", "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .kill_on_drop(true)
        .spawn()?;
    let mut input = bridge.stdin.take().unwrap();
    let mut lines = BufReader::new(bridge.stdout.take().unwrap()).lines();
    loop {
        tokio::select! {
            status = tunnel.wait() => anyhow::bail!("SSH desconectado: {}",status?),
            msg = ws.next() => match msg.transpose()? {
                Some(Message::Text(text)) => {
                    let text = text.trim_end();
                    ensure!(!text.contains('\n'),"RPC inválido");
                    input.write_all(text.as_bytes()).await?;
                    input.write_all(b"\n").await?;
                }
                Some(Message::Ping(_)) => ws.flush().await?,
                Some(Message::Close(_)) | None => break,
                Some(Message::Pong(_)) => (),
                _ => anyhow::bail!("Quadro SSH inválido"),
            },
            line = lines.next_line() => {
                let Some(line) = line? else {break};
                ws.send(Message::text(line)).await?;
            }
        }
    }
    drop(input);
    let _ = tokio::time::timeout(std::time::Duration::from_secs(4), bridge.wait()).await;
    Ok(())
}

#[test]
fn only_managed_debian_proxy() {
    let mut args: Vec<_> = [
        "-T",
        "-o",
        "BatchMode=yes",
        "debian-local",
        "sh -c 'CODEX_REMOTE_PAYLOAD=1; printf x && exec codex app-server proxy'",
    ]
    .map(OsString::from)
    .into();
    assert!(managed(&args, "user@host"));
    let check: Vec<_> = ["-o","BatchMode=yes","user@host","sh -c 'CODEX_REMOTE_PAYLOAD=1; printf x; command -v codex >/dev/null 2>&1 || exit 86; codex --version || exit 87'"].map(OsString::from).into();
    assert!(managed(&check, "user@host"));
    assert!(!managed(&check, "other@host"));
    args[3] = "another-host".into();
    assert!(!managed(&args, "user@host"));
    args[3] = "debian-local".into();
    args[4] = "exec codex app-server proxy".into();
    assert!(!managed(&args, "user@host"));
}

#[test]
fn desktop_ip_requires_pinned_destination() {
    let pin = "user@192.0.2.10";
    let mut args = ["-T", "-o", "BatchMode=yes", "192.0.2.10",
        "sh -c 'CODEX_REMOTE_PAYLOAD=1; printf x && exec codex app-server proxy'"]
        .map(OsString::from);
    assert!(managed(&args, pin));
    args[4] = "sh -c 'CODEX_REMOTE_PAYLOAD=1; printf x; command -v codex >/dev/null 2>&1 || exit 86; codex --version || exit 87'".into();
    assert!(managed(&args, pin));
    args[3] = "192.0.2.11".into();
    assert!(!managed(&args, pin));
    args[3] = "other@192.0.2.10".into();
    assert!(!managed(&args, pin));
    let valid = "user user\nhostname 192.0.2.10\nport 22\n";
    assert!(matches_target(valid, pin));
    assert!(!matches_target(&valid.replace("user user", "user other"), pin));
    assert!(!matches_target(&valid.replace("port 22", "port 2222"), pin));
    assert!(!matches_target(&valid.replace(".10", ".11"), pin));
}
