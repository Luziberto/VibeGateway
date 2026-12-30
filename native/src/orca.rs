// AppImage mounts disappear at exit. Install an independent executable at a stable path.
use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::{env, fs, os::unix::fs::PermissionsExt, path::PathBuf};

fn data_dir() -> Result<PathBuf> {
    let base = env::var_os("XDG_DATA_HOME")
        .map(PathBuf::from)
        .unwrap_or(PathBuf::from(env::var_os("HOME").context("HOME ausente")?).join(".local/share"));
    ensure!(base.is_absolute(), "XDG_DATA_HOME inválido");
    Ok(base.join("vibegateway-native"))
}

pub fn status(install: bool) -> Result<Value> {
    let dir = data_dir()?.join("orca");
    let path = dir.join("vibegateway-orca");
    if install {
        let source = env::current_exe()?.with_file_name("vibegateway-orca");
        fs::create_dir_all(&dir)?;
        let mut tmp = tempfile::NamedTempFile::new_in(&dir)?;
        std::io::copy(&mut fs::File::open(source)?, &mut tmp)?;
        tmp.as_file().set_permissions(fs::Permissions::from_mode(0o700))?;
        tmp.persist(&path)?;
    }
    let reserved = fs::read_dir(dir.join("leases")).into_iter().flatten().flatten()
        .filter_map(|entry| fs::File::open(entry.path()).ok())
        .filter(|file| fs2::FileExt::try_lock_shared(file).is_err_and(|e| e.kind()==std::io::ErrorKind::WouldBlock))
        .count();
    Ok(json!({"installed":path.is_file(), "command":path, "reserved":reserved}))
}

pub fn needs_monitor() -> bool {
    let Ok(dir) = data_dir() else { return false };
    let queue = dir.join("orca/waiting/local");
    if !fs::read_dir(&queue).into_iter().flatten().flatten()
        .any(|e| e.path().extension().is_some_and(|v| v == "json")) {
        return false;
    }
    match fs::File::open(queue.join("monitor.lock")) {
        Ok(file) => fs2::FileExt::try_lock_shared(&file).is_ok(),
        Err(_) => true,
    }
}

pub fn agents() -> Result<Value> {
    read_agents(data_dir()?.join("active"))
}

fn read_agents(dir: PathBuf) -> Result<Value> {
    let mut rows = vec![];
    if !dir.exists() { return Ok(json!([])); }
    for entry in fs::read_dir(dir)?.flatten() {
        let path = entry.path();
        if path.extension().and_then(|e| e.to_str()) != Some("json")
            || !entry.file_type().is_ok_and(|t| t.is_file()) { continue; }
        let Ok(mut file) = fs::File::open(path) else { continue };
        if !fs2::FileExt::try_lock_shared(&file).is_err_and(|e| e.kind()==std::io::ErrorKind::WouldBlock) {
            continue;
        }
        if let Ok(mut active) = serde_json::from_reader::<_,Vec<Value>>(&mut file) {
            rows.append(&mut active);
        }
    }
    rows.sort_by_key(|a| a["started"].as_u64());
    Ok(Value::Array(rows))
}

#[test]
fn active_turns_ignore_files_left_by_dead_clients() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let path = tmp.path().join("123.json");
    let row = json!([{"client":"Orca","session":"example","account":"a","started":1}]);
    fs::write(&path, row.to_string())?;
    let publisher = fs::File::open(path)?;
    fs2::FileExt::lock_exclusive(&publisher)?;
    assert_eq!(read_agents(tmp.path().to_path_buf())?,row);
    drop(publisher);
    assert_eq!(read_agents(tmp.path().to_path_buf())?,json!([]));
    Ok(())
}
