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

const MULTIAGENT: &str = include_str!("../skills/multiagent/SKILL.md");

fn install_skill(home: &std::path::Path) -> Result<()> {
    let dir = home.join(".codex/skills/multiagent");
    let alias = home.join(".agents/skills/multiagent");
    let path = dir.join("SKILL.md");
    if alias.symlink_metadata().is_ok() {
        ensure!(alias.canonicalize()? == dir.canonicalize()?, "Já existe outra skill multiagent em ~/.agents/skills.");
    }
    if path.symlink_metadata().is_ok() {
        ensure!(fs::read_to_string(&path)? == MULTIAGENT, "Já existe uma skill multiagent diferente em ~/.codex/skills.");
    } else {
        fs::create_dir_all(&dir)?;
        let file = tempfile::NamedTempFile::new_in(&dir)?;
        fs::write(file.path(), MULTIAGENT)?;
        file.persist_noclobber(&path)?;
    }
    if alias.symlink_metadata().is_err() {
        fs::create_dir_all(alias.parent().unwrap())?;
        std::os::unix::fs::symlink(dir,alias)?;
    }
    Ok(())
}

#[test]
fn skill_install_is_idempotent_and_preserves_custom_files() -> Result<()> {
    let home = tempfile::tempdir()?;
    install_skill(home.path())?;
    install_skill(home.path())?;
    let path = home.path().join(".agents/skills/multiagent/SKILL.md");
    assert_eq!(fs::read_to_string(&path)?, MULTIAGENT);
    fs::write(&path, "custom")?;
    assert!(install_skill(home.path()).is_err());
    assert_eq!(fs::read_to_string(path)?, "custom");
    Ok(())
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
        install_skill(&PathBuf::from(env::var_os("HOME").context("HOME ausente")?))?;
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
    let publisher = fs::File::open(&path)?;
    fs2::FileExt::lock_exclusive(&publisher)?;
    assert_eq!(read_agents(tmp.path().to_path_buf())?,row);
    drop(publisher);
    // A concurrent fork can briefly retain the descriptor until exec.
    // Confirm the publisher lock is gone before testing the stale file.
    let probe = fs::File::open(path)?;
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(1);
    loop {
        match fs2::FileExt::try_lock_shared(&probe) {
            Ok(()) => break,
            Err(e) if e.kind() == std::io::ErrorKind::WouldBlock
                && std::time::Instant::now() < deadline =>
                std::thread::sleep(std::time::Duration::from_millis(5)),
            Err(e) => return Err(e.into()),
        }
    }
    drop(probe);
    assert_eq!(read_agents(tmp.path().to_path_buf())?,json!([]));
    Ok(())
}

pub fn team(data: &Value) -> Result<Value> {
    let dir = data_dir()?.join("orca");
    let path = dir.join("team.json");
    if data["save"] == true {
        let options = &data["options"];
        ensure!(options["maximum"].as_u64().is_some_and(|n| (2..=8).contains(&n))
            && ["automatic", "worktrees", "review"].iter().all(|k| options[*k].is_boolean()),
            "Configuração de equipe inválida.");
        fs::create_dir_all(&dir)?;
        let file = tempfile::NamedTempFile::new_in(&dir)?;
        serde_json::to_writer(file.as_file(), options)?;
        file.persist(&path)?;
    }
    if path.exists() {
        return Ok(serde_json::from_slice(&fs::read(path)?)?);
    }
    Ok(json!({"maximum":4,"automatic":false,"worktrees":true,"review":true}))
}

pub fn goals(data: &Value) -> Result<Value> {
    use std::io::Write;
    use std::process::{Command, Stdio};
    let root = std::path::Path::new(data["root"].as_str().context("Pasta ausente")?);
    ensure!(root.is_absolute() && root.is_dir(), "Escolha uma pasta de projeto existente.");
    let adapter = env::current_exe()?.with_file_name("vibegateway-orca");
    let mut child = Command::new(adapter)
        .args(["--vg-goals", "panel"])
        .current_dir(root)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()?;
    child.stdin.take().context("stdin")?.write_all(&serde_json::to_vec(data)?)?;
    let output = child.wait_with_output()?;
    ensure!(output.status.success(), "{}", String::from_utf8_lossy(&output.stderr).trim());
    Ok(serde_json::from_slice(&output.stdout)?)
}
