// Only a display code crosses the UI boundary. The CLI handles the exchange.
use super::Login;
use anyhow::{bail, ensure, Context, Result};
use std::{
    io::{BufRead, BufReader, Read},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{atomic::Ordering, Arc},
    thread,
    time::{Duration, Instant},
};

pub const PAGE: &str = "https://auth.openai.com/codex/device";

fn display_code(line: &str) -> Option<String> {
    let mut text = String::new();
    let mut chars = line.chars();
    while let Some(c) = chars.next() {
        if c != '\x1b' {
            text.push(c);
            continue;
        }
        if chars.next()? != '[' {
            return None;
        }
        loop {
            match chars.next()? {
                'm' => break,
                '0'..='9' | ';' | ':' => (),
                _ => return None,
            }
        }
    }
    let (first, last) = text.trim().split_once('-')?;
    if first.len() != 4 || !(4..=5).contains(&last.len())
        || !first.bytes().chain(last.bytes()).all(|b| b.is_ascii_uppercase() || b.is_ascii_digit())
    {
        return None;
    }
    Some(text.trim().to_owned())
}

fn capture(stream: impl Read + Send + 'static, state: Arc<Login>) {
    thread::spawn(move || {
        for line in BufReader::new(stream).lines().map_while(Result::ok) {
            if let Some(code) = display_code(&line) {
                state.code.lock().unwrap().get_or_insert(code);
            }
        }
    });
}

pub(super) fn start(home: &Path, state: &Arc<Login>) -> Result<()> {
    let local = std::env::var_os("HOME").map(PathBuf::from)
        .map(|dir| dir.join(".local/bin/codex")).filter(|p| p.is_file());
    let cli = local.unwrap_or_else(|| PathBuf::from("codex"));
    authorize(Command::new(cli), home, state)
}

fn authorize(mut command: Command, home: &Path, state: &Arc<Login>) -> Result<()> {
    crate::codex::use_profile(&mut command, Some(home));
    let mut child = command.args(["login", "--device-auth"])
        .stdout(Stdio::piped()).stderr(Stdio::piped())
        .current_dir(home)
        .env_remove("CODEX_THREAD_ID")
        .stdin(Stdio::null())
        .spawn().context("Não foi possível iniciar o Codex CLI.")?;
    if let Some(pipe) = child.stdout.take() { capture(pipe, state.clone()); }
    if let Some(pipe) = child.stderr.take() { capture(pipe, state.clone()); }
    let start = Instant::now();
    let outcome = loop {
        if state.cancelled.load(Ordering::Acquire) {
            break "Login cancelado.";
        }
        match child.try_wait() {
            Ok(Some(status)) if status.success() => {
                ensure!(home.join("auth.json").is_file(), "O Codex não salvou o login.");
                return Ok(());
            }
            Ok(Some(_)) | Err(_) => break "O Codex não concluiu o login por código.",
            Ok(None) => (),
        }
        if start.elapsed() >= Duration::from_secs(900) {
            break "Login expirou.";
        }
        if start.elapsed() >= Duration::from_secs(30) && state.code.lock().unwrap().is_none() {
            break "O Codex não enviou o código. Verifique a conexão e tente novamente.";
        }
        thread::sleep(Duration::from_millis(150));
    };
    let _ = child.kill();
    let _ = child.wait();
    bail!(outcome)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_only_device_codes() {
        assert_eq!(display_code("  \x1b[1;34mAB12-C34DE\x1b[0m ").as_deref(), Some("AB12-C34DE"));
        assert_eq!(display_code("AB12-4567").as_deref(), Some("AB12-4567"));
        for invalid in ["token=AB12-4567", "AB12-34567Z", "abc1-2345", "ABCD-12\x1b[3"] {
            assert!(display_code(invalid).is_none());
        }
    }

    #[test]
    fn login_in_private_directory() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let state = Arc::new(Login { device: true, ..Login::default() });
        let mut cmd = Command::new("/bin/sh");
        cmd.env("CODEX_ACCESS_TOKEN","dummy").env("CODEX_THREAD_ID","dummy")
            .args(["-c", r#"
                test "$0 $1" = "login --device-auth" && test "$PWD" = "$CODEX_HOME" &&
                test -z "$CODEX_THREAD_ID$CODEX_ACCESS_TOKEN" || exit 1
                echo 'ABCD-1234' >&2
                echo '{}' > auth.json
                sleep 0.2
            "#]);
        authorize(cmd, dir.path(), &state)?;
        assert_eq!(state.code.lock().unwrap().as_deref(), Some("ABCD-1234"));
        Ok(())
    }

    #[test]
    fn cancel_and_reject_missing_login() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let state = Arc::new(Login::default());
        assert!(authorize(Command::new("/bin/true"), dir.path(), &state).is_err());
        state.cancelled.store(true, Ordering::Release);
        assert_eq!(authorize(Command::new("/bin/true"), dir.path(), &state).unwrap_err().to_string(), "Login cancelado.");
        Ok(())
    }
}
