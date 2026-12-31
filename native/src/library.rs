use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::{env, fs, path::PathBuf};

pub fn load() -> Result<Value> {
    let base = env::var_os("XDG_DATA_HOME")
        .map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|h| PathBuf::from(h).join(".local/share")))
        .context("Pasta de dados ausente.")?;
    let path = base.join("vibegateway-native/library.json");
    if !path.exists() {
        return Ok(json!({"accounts":[],"projects":[],"chats":[]}));
    }
    let mut catalog: Value = serde_json::from_slice(&fs::read(path)?)?;
    // A display name must never replace the identity used to match sessions or quotas.
    let registry = env::var_os("XDG_CONFIG_HOME").filter(|v| !v.is_empty()).map(PathBuf::from)
        .or_else(||env::var_os("HOME").map(|h|PathBuf::from(h).join(".config")))
        .context("Pasta de configuração ausente.")?.join("vibegateway-native/profiles.json");
    if registry.exists() {
        let data: Value = serde_json::from_slice(&fs::read(registry)?)?;
        if let (Some(profiles), Some(rows)) = (data["profiles"].as_array(), catalog["accounts"].as_array_mut()) {
            for row in rows {
                if let Some(label) = profiles.iter().find(|p|p["id"]==row["id"]).and_then(|p|p["label"].as_str()) {
                    row["label"] = json!(label);
                }
            }
        }
    }
    // Older imports may include a chat index. Keep it out of the panel.
    catalog["chats"] = json!([]);
    Ok(catalog)
}

pub fn client_home(key: &str) -> Result<Option<PathBuf>> {
    if key.is_empty() {
        return Ok(None);
    }
    let out = std::process::Command::new("/usr/bin/python3")
        .args(["-I", "-B", "-c", include_str!("library.py"), "client", key])
        .output()?;
    ensure!(out.status.success(), "Perfil indisponível. Sincronize os perfis ou escolha outro cliente.");
    Ok(Some(serde_json::from_slice(&out.stdout)?))
}

pub fn failover(data: &Value) -> Result<Value> {
    let base = env::var_os("XDG_DATA_HOME")
        .map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|h| PathBuf::from(h).join(".local/share")))
        .context("Pasta de dados ausente.")?;
    let dir = base.join("vibegateway-native");
    let path = dir.join("failover.json");
    let Some(rules) = data.get("rules") else {
        return if path.exists() {
            Ok(serde_json::from_slice(&fs::read(path)?)?)
        } else {
            Ok(json!({}))
        };
    };
    let catalog = load()?;
    let known = catalog["accounts"].as_array().context("Perfis indisponíveis.")?;
    for (scope, ids) in rules.as_object().context("Ordem inválida.")? {
        ensure!(matches!(scope.as_str(), "*" | "unassigned") || scope.starts_with("project:"), "Projeto inválido.");
        let order = ids.as_array().context("Ordem inválida.")?;
        ensure!(order.iter().enumerate().all(|(i, id)| id.is_string() && !order[..i].contains(id) && known.iter().any(|a| a["id"] == *id)),
            "Perfil inválido ou repetido. Atualize o painel.");
    }
    fs::create_dir_all(&dir)?;
    let tmp = tempfile::NamedTempFile::new_in(dir)?;
    serde_json::to_writer(tmp.as_file(), rules)?;
    tmp.persist(path)?;
    Ok(rules.clone())
}

pub fn profile_action(action: &str, data: &Value) -> Result<Value> {
    use std::process::{Command, Stdio};
    let script = if action == "providers" {
        concat!(include_str!("providers.py"), "\nprovider_ui(", include_str!("../../shared/providers.json"), ")")
    } else {
        include_str!("library.py")
    };
    let mut child = Command::new("/usr/bin/python3")
        .args(["-I", "-B", "-c", script, action])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    serde_json::to_writer(child.stdin.take().context("stdin")?, data)?;
    let output = child.wait_with_output()?;
    ensure!(output.status.success(), "{}", if action == "remove-profile" { "Falha ao remover o perfil." } else { "Preferências inválidas." });
    Ok(serde_json::from_slice(&output.stdout)?)
}
