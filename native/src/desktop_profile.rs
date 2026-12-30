use anyhow::{Context, Result};
use serde_json::{json, Value};
use std::{
    env,
    fs::{self, DirBuilder},
    hash::{DefaultHasher, Hash, Hasher},
    os::unix::fs::DirBuilderExt,
    path::{Path, PathBuf},
};
pub fn profile() -> Result<PathBuf> {
    profile_for(None)
}
pub fn profile_for(selected: Option<&Path>) -> Result<PathBuf> {
    let home = PathBuf::from(env::var_os("HOME").context("HOME ausente")?);
    let codex = selected.map(|p| p.as_os_str().to_owned()).or_else(|| env::var_os("CODEX_HOME"))
        .map(PathBuf::from)
        .unwrap_or_else(|| home.join(".codex"));
    let mut hash = DefaultHasher::new();
    codex.canonicalize().unwrap_or(codex).hash(&mut hash);
    let base = env::var_os("XDG_DATA_HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| home.join(".local/share"));
    let dir = base
        .join("vibegateway-native/desktop")
        .join(format!("{:016x}", hash.finish()));
    DirBuilder::new().mode(0o700).recursive(true).create(&dir)?;
    Ok(dir)
}
pub fn read_status(dir: &Path) -> Value {
    let Some(v) = fs::read(dir.join("bridge.json"))
        .ok()
        .and_then(|b| serde_json::from_slice::<Value>(&b).ok())
    else {
        return json!({"ready":false});
    };
    if let Some(pid) = v["pid"].as_u64() {
        if let Ok(path) = fs::read_link(format!("/proc/{pid}/exe")) {
            if path.file_name() == Some("vibegateway-bridge".as_ref()) {
                let mut result = v;
                if let Some(routes) = fs::read(dir.join("routes.json")).ok()
                    .and_then(|b| serde_json::from_slice::<Value>(&b).ok())
                    .filter(|r| r["pid"] == pid)
                {
                    result["routes"] = routes;
                }
                if let Some(alternate) = fs::read(dir.join("alternate.json"))
                    .ok()
                    .and_then(|data| serde_json::from_slice::<Value>(&data).ok())
                    .filter(|data| data["pid"] == pid)
                {
                    result["alternateChat"] = alternate["thread"].clone();
                }
                return result;
            }
        }
    }
    json!({"ready":false})
}
