// One private WebSocket per local Orca TUI. No TCP port or account tokens.
use futures_util::{SinkExt, StreamExt};
use std::os::unix::fs::PermissionsExt;
use std::{env, ffi::OsString, io, process::Stdio};
use tokio::{
    io::{AsyncBufReadExt, AsyncWriteExt, BufReader},
    net::UnixListener,
    process::Command,
};
use tokio_tungstenite::{accept_async, tungstenite::Message};

pub fn interactive(args: &[OsString]) -> bool {
    if args
        .iter()
        .take_while(|a| *a != "--")
        .any(|a| a == "--remote" || a.to_string_lossy().starts_with("--remote=") || a == "--oss")
    {
        return false;
    }
    let mut it = args.iter();
    while let Some(arg) = it.next() {
        match arg.to_string_lossy().as_ref() {
            "--" | "resume" | "fork" => return true,
            "-V" | "--version" | "-h" | "--help" => return false,
            "-c" | "--config" | "-m" | "--model" | "-C" | "--cd" | "-s" | "--sandbox" | "-a"
            | "--ask-for-approval" | "-p" | "--profile" | "-i" | "--image" | "--enable"
            | "--disable" | "--add-dir" | "--local-provider" => {
                it.next();
            }
            s if s.starts_with('-') => {}
            "exec" | "e" | "review" | "login" | "logout" | "mcp" | "mcp-server" | "app-server"
            | "app" | "completion" | "update" | "doctor" | "sandbox" | "debug" | "apply" | "a"
            | "cloud" | "features" | "remote-control" | "help" => return false,
            _ => return true,
        }
    }
    true
}

async fn relay(listener: UnixListener) -> io::Result<()> {
    let (socket, _) = listener.accept().await?;
    let mut ws = accept_async(socket).await.map_err(io::Error::other)?;
    let mut server = Command::new(env::current_exe()?)
        .args(["--vg-terminal-server", "app-server"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        // EOF lets the bridge close its writers and release quota leases.
        .spawn()?;
    let mut input = server.stdin.take().unwrap();
    let mut output = BufReader::new(server.stdout.take().unwrap()).lines();
    loop {
        tokio::select! {
            frame = ws.next() => match frame.transpose().map_err(io::Error::other)? {
                Some(Message::Text(text)) => {
                    let msg: serde_json::Value = serde_json::from_str(&text)?;
                    input.write_all(serde_json::to_string(&msg)?.as_bytes()).await?;
                    input.write_all(b"\n").await?;
                },
                None | Some(Message::Close(_)) => break,
                Some(Message::Binary(_)) => return Err(io::Error::other("Unexpected binary RPC")),
                _ => {}
            },
            line = output.next_line() => match line? {
                Some(line) => ws.send(Message::Text(line.into())).await.map_err(io::Error::other)?,
                None => return Err(io::Error::other("Orca bridge stopped"))
            }
        }
    }
    drop(input);
    let _ = server.wait().await;
    Ok(())
}

#[tokio::main(flavor = "current_thread")]
pub async fn run(args: Vec<OsString>) -> io::Result<()> {
    let dir = tempfile::Builder::new()
        .prefix("vg-orca-")
        .permissions(std::fs::Permissions::from_mode(0o700))
        .tempdir_in("/tmp")?;
    let path = dir.path().join("rpc");
    let listener = UnixListener::bind(&path)?;
    let mut tui = Command::new("/usr/lib/chatgpt/resources/codex")
        .arg("--remote")
        .arg(format!("unix://{}", path.display()))
        .args(args)
        .env_remove("CODEX_CLI_PATH")
        .kill_on_drop(true)
        .spawn()?;
    let status = tokio::select! {
        result = relay(listener) => { result?; tui.wait().await? },
        status = tui.wait() => status?
    };
    drop(dir);
    std::process::exit(status.code().unwrap_or(1))
}

#[test]
fn tui_only() {
    for (line, want) in [
        ("", true),
        ("resume abc", true),
        ("-c x=y -- hello", true),
        ("exec test", false),
        ("app-server proxy", false),
        ("--remote unix://foo", false),
        ("resume --remote unix://foo", false),
        ("-- --remote", true),
        ("--version", false),
    ] {
        assert_eq!(
            interactive(
                &line
                    .split_whitespace()
                    .map(OsString::from)
                    .collect::<Vec<_>>()
            ),
            want
        );
    }
}
