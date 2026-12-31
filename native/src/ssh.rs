use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::{io::Write, process::{Command, Stdio}, thread::{self, JoinHandle}};

pub fn controller(op: &str) -> Command {
    // Keep the controller on the workstation. Only short-lived queries run on Debian.
    let helpers = concat!(include_str!("library.py"), "\n", include_str!("failover.py"), "\n", include_str!("quota_wait.py"),
                          "\n", include_str!("desktop.py"), "\n", include_str!("ssh_remote.py"));
    let local = include_str!("ssh_local.py").replace("# CENTRAL_DESKTOP",include_str!("ssh_central.py"));
    // Linux limits each argument to 128 KiB. Keep the remote helpers separate.
    let script = format!("import sys\n__name__='helpers'\nREMOTE=sys.argv.pop(1)\nexec(REMOTE)\n{}", local);
    let mut cmd = Command::new("/usr/bin/python3");
    cmd.args(["-I", "-B", "-c", &script, helpers, op]);
    cmd
}

#[derive(Default)]
pub struct Monitor {
    worker: Option<JoinHandle<Result<Value>>>,
}

impl Monitor {
    pub fn request(&mut self, data: &Value) -> Result<Value> {
        if self.worker.as_ref().is_some_and(|w| w.is_finished()) {
            let result = self.worker.take().unwrap().join()
                .map_err(|_| anyhow::anyhow!("Consulta SSH interrompida."))?;
            if data["op"] == "poll" { return result; }
        }
        if self.worker.is_some() {
            ensure!(data["op"] == "poll" || data["op"] == "status", "Aguarde a consulta SSH.");
            return Ok(json!({"busy":true}));
        }
        let op = match data["op"].as_str() {
            Some("integration") if data["central"] == true => "integration",
            Some("scan") => "scan",
            Some("check") => "check",
            Some("save") => "save",
            Some("status" | "poll") => "status",
            _ => anyhow::bail!("Ação SSH inválida."),
        };
        let central = data["central"] == true;
        let input = serde_json::to_vec(data)?;
        let task = move || -> Result<Value> {
            let mut child = controller(op).env("VG_PANEL_CHECK","1").env("VIBEGATEWAY_CENTRAL", if central { "1" } else { "0" }).stdin(Stdio::piped()).stdout(Stdio::piped())
                .stderr(Stdio::piped()).spawn().context("Python local indisponível.")?;
            child.stdin.take().unwrap().write_all(&input)?;
            let out = child.wait_with_output()?;
            ensure!(out.status.success(), "{}", String::from_utf8_lossy(&out.stderr).trim().chars().take(300).collect::<String>());
            Ok(serde_json::from_slice(&out.stdout)?)
        };
        if matches!(op,"scan" | "check") {
            self.worker = Some(thread::spawn(task));
            Ok(json!({"busy":true}))
        } else {
            task()
        }
    }
}
