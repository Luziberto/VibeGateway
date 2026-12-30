use super::Login;
use anyhow::{ensure, Context, Result};
use std::{
    io::{BufRead, BufReader},
    path::Path,
    process::{Child, Command, Stdio},
    sync::atomic::Ordering,
    thread,
    time::{Duration, Instant},
};

// Own only the new sign-in process. Never send a signal to the running Bridge.
pub(super) struct Window(Option<Child>);

struct ReturnGuard(Child);

impl ReturnGuard {
    fn install(root: &Path, pid: u32) -> Result<Self> {
        let helper = root.join("return.py");
        std::fs::write(&helper, include_str!("login_return.py"))?;
        let child = Command::new("/usr/bin/python3")
            .args(["-I", "-B"]).arg(helper).arg("guard").arg(pid.to_string())
            .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null())
            .spawn()?;
        let mut guard = Self(child);
        let mut reply = String::new();
        BufReader::new(guard.0.stdout.take().unwrap()).read_line(&mut reply)?;
        ensure!(reply.trim() == "ready", "Falha ao preparar o retorno do navegador. Use o código do dispositivo.");
        Ok(guard)
    }
}

impl Drop for ReturnGuard {
    fn drop(&mut self) {
        self.0.stdin.take();
        let _ = self.0.wait();
    }
}

impl Window {
    pub(super) fn open(root: &Path, state: &Login) -> Result<Self> {
        Self::launch(Command::new("/usr/lib/chatgpt/ChatGPT"), root, state, true)
    }

    fn launch(mut cmd: Command, root: &Path, state: &Login, route: bool) -> Result<Self> {
        let home = root.join("codex-home");
        let electron = root.join("electron");
        std::fs::create_dir(&electron)?;
        crate::codex::use_profile(&mut cmd, Some(&home));
        for key in [
            "ELECTRON_RUN_AS_NODE", "ELECTRON_NO_ATTACH_CONSOLE", "ELECTRON_ENABLE_LOGGING",
            "CODEX_THREAD_ID", "CODEX_SHELL", "VIBEGATEWAY_SERVER_PID", "VIBEGATEWAY_LIBRARY",
            "NODE_OPTIONS", "ELECTRON_OVERRIDE_DIST_PATH",
        ] {
            cmd.env_remove(key);
        }
        let child = cmd.current_dir(root)
            .env("CODEX_ELECTRON_USER_DATA_PATH", &electron)
            .arg(format!("--user-data-dir={}", electron.display()))
            .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null())
            .spawn().context("Não foi possível abrir o Desktop oficial.")?;
        let mut window = Self(Some(child));
        let mut handler = if route {
            Some(ReturnGuard::install(root, window.0.as_ref().unwrap().id())?)
        } else {
            None
        };
        let started = Instant::now();
        loop {
            if let Some(guard) = &mut handler {
                ensure!(guard.0.try_wait()?.is_none(), "Falha ao preparar o retorno do navegador. Use o código do dispositivo.");
            }
            ensure!(!state.cancelled.load(Ordering::Acquire), "Login cancelado.");
            // A fresh profile has no credentials. Only the official client writes them.
            // Registration separately verifies the account with account/read.
            if home.join("auth.json").metadata().is_ok_and(|m| m.is_file() && m.len() > 0) {
                return Ok(window);
            }
            ensure!(window.0.as_mut().unwrap().try_wait()?.is_none(),
                "A janela fechou antes de concluir o login.");
            ensure!(started.elapsed() < Duration::from_secs(900), "Login expirou.");
            thread::sleep(Duration::from_millis(300));
        }
    }

    pub(super) fn release(mut self) {
        if let Some(mut child) = self.0.take() {
            thread::spawn(move || { let _ = child.wait(); });
        }
    }
}

impl Drop for Window {
    fn drop(&mut self) {
        if let Some(mut child) = self.0.take() {
            if let Ok(None) = child.try_wait() {
                let _ = Command::new("/bin/kill").arg("-TERM").arg(child.id().to_string()).status();
                for _ in 0..30 {
                    if let Ok(Some(_)) = child.try_wait() { return; }
                    thread::sleep(Duration::from_millis(100));
                }
                let _ = child.kill();
            }
            let _ = child.wait();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn isolated_desktop_is_default() -> Result<()> {
        let dir = tempfile::tempdir()?;
        std::fs::create_dir(dir.path().join("codex-home"))?;
        let state = Login::default();
        assert!(!state.device);
        let mut cmd = Command::new("/bin/sh");
        cmd.env("CODEX_API_KEY","test").env("CODEX_CLI_PATH","bridge")
            .env("CODEX_ELECTRON_USER_DATA_PATH","existing").env("ELECTRON_RUN_AS_NODE","1")
            .args(["-c", r#"
                test "$0" = "--user-data-dir=$PWD/electron" &&
                test "$CODEX_ELECTRON_USER_DATA_PATH" = "$PWD/electron" &&
                test "$CODEX_HOME" = "$PWD/codex-home" &&
                test -z "$CODEX_API_KEY$CODEX_CLI_PATH$ELECTRON_RUN_AS_NODE" || exit 1
                echo '{}' > "$CODEX_HOME/auth.json"
            "#]);
        Window::launch(cmd, dir.path(), &state, false)?.release();
        Ok(())
    }

    #[test]
    fn closing_without_sign_in_is_not_success() -> Result<()> {
        let dir = tempfile::tempdir()?;
        assert!(Window::launch(Command::new("/bin/true"), dir.path(), &Login::default(), false).is_err());
        Ok(())
    }

    #[test]
    #[ignore = "Opens an isolated official desktop for six seconds"]
    fn official_window_can_be_cancelled() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let home = dir.path().join("codex-home");
        std::fs::create_dir(&home)?;
        std::fs::write(home.join("config.toml"), "cli_auth_credentials_store = \"file\"\n")?;
        let state = std::sync::Arc::new(Login::default());
        let cancel = state.clone();
        thread::spawn(move || {
            thread::sleep(Duration::from_secs(6));
            cancel.cancelled.store(true, Ordering::Release);
        });
        // Keep desktop associations out of the real user's configuration.
        let result = Window::launch(Command::new("/usr/lib/chatgpt/ChatGPT"), dir.path(), &state, false);
        assert_eq!(result.err().map(|e| e.to_string()).as_deref(), Some("Login cancelado."));
        assert!(dir.path().join("electron").read_dir()?.next().is_some());
        assert!(home.join("installation_id").exists());
        Ok(())
    }
}
