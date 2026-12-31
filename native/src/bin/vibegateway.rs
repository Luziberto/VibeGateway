#[path = "../orca.rs"]
mod orca;
#[path = "../codex.rs"]
mod codex;
#[path = "../desktop_profile.rs"]
mod desktop_profile;
#[path = "../library.rs"]
mod library;
#[path = "../quotas.rs"]
mod quotas;
#[path = "../ssh.rs"]
mod ssh;
fn open_desktop(home: Option<&Path>) -> Result<()> {
    let exe = env::current_exe()?.with_file_name("vibegateway-bridge");
    ensure!(
        Path::new("/usr/lib/chatgpt/ChatGPT").is_file()
            && Path::new("/usr/lib/chatgpt/resources/codex").is_file(),
        "Desktop oficial não encontrado em /usr/lib/chatgpt."
    );
    let mut command = Command::new(exe);
    codex::use_profile(&mut command, home);
    let mut child = command
        .arg("--desktop")
        .current_dir(env::var_os("HOME").context("HOME ausente")?)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()?;
    thread::spawn(move || {
        let _ = child.wait();
    });
    Ok(())
}
use anyhow::{bail, ensure, Context, Result};
use codex::Codex;
use ksni::{
    blocking::{Handle, TrayMethods},
    menu::StandardItem,
};
use serde_json::{json, Value as V};
use std::{
    env,
    fs::{self, OpenOptions},
    io::{BufRead, BufReader, Write},
    os::unix::{
        fs::{DirBuilderExt, OpenOptionsExt, PermissionsExt},
        net::UnixDatagram,
    },
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::mpsc::{self, Sender},
    thread,
    time::{Duration, Instant},
};

enum Event {
    Desktop,
    Show,
    Close,
    Quit,
    Online(bool),
    Request(V),
    ProviderReply(u32, V),
    WindowEnded,
}
fn localized(lang: &str, key: &str) -> String {
    static CATALOG: std::sync::OnceLock<V> = std::sync::OnceLock::new();
    let catalog = CATALOG.get_or_init(|| serde_json::from_str(include_str!("../../../shared/messages.json")).expect("language catalog"));
    if lang == "pt-BR" { return key.to_owned(); }
    let index = usize::from(lang == "es");
    catalog[key][index].as_str().unwrap_or(key).to_owned()
}

fn usage_label(lang: &str, label: &str) -> String {
    localized(lang, label).replace("Semana ·", &format!("{} ·", localized(lang,"Semana")))
}

struct Tray {
    language: String,
    tx: Sender<Event>,
    label: String,
}
impl ksni::Tray for Tray {
    fn id(&self) -> String {
        "io.vibegateway.native".into()
    }
    fn title(&self) -> String {
        format!("VibeGateway · {}", usage_label(&self.language,&self.label))
    }
    fn icon_pixmap(&self) -> Vec<ksni::Icon> {
        vec![ksni::Icon {
            width: 32,
            height: 32,
            data: include_bytes!("../tray.argb").to_vec(),
        }]
    }
    fn watcher_online(&self) {
        let _ = self.tx.send(Event::Online(true));
    }
    fn watcher_offline(&self, _: ksni::OfflineReason) -> bool {
        let _ = self.tx.send(Event::Online(false));
        true
    }
    fn activate(&mut self, _: i32, _: i32) {
        let _ = self.tx.send(Event::Show);
    }
    fn menu(&self) -> Vec<ksni::MenuItem<Self>> {
        vec![
            StandardItem {
                label: localized(&self.language, "Abrir VibeGateway"),
                activate: Box::new(|t: &mut Self| {
                    let _ = t.tx.send(Event::Show);
                }),
                ..Default::default()
            }
            .into(),
            StandardItem {
                label: usage_label(&self.language,&self.label),
                enabled: false,
                ..Default::default()
            }
            .into(),
            StandardItem {
                label: localized(&self.language, "Abrir Codex Desktop"),
                activate: Box::new(|t: &mut Self| {
                    let _ = t.tx.send(Event::Desktop);
                }),
                ..Default::default()
            }
            .into(),
            ksni::MenuItem::Separator,
            StandardItem {
                label: localized(&self.language, "Sair do VibeGateway"),
                activate: Box::new(|t: &mut Self| {
                    let _ = t.tx.send(Event::Quit);
                }),
                ..Default::default()
            }
            .into(),
        ]
    }
}
fn notify(msg: &str) {
    let msg = msg.to_owned();
    thread::spawn(move || {
        let _ = Command::new("notify-send")
            .args(["-a", "VibeGateway", "VibeGateway", &msg])
            .status();
    });
}
fn config() -> Result<PathBuf> {
    Ok(env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .unwrap_or(PathBuf::from(env::var_os("HOME").context("HOME ausente")?).join(".config")))
}
fn auto_path() -> Result<PathBuf> {
    Ok(config()?.join("autostart/io.vibegateway.native.desktop"))
}
fn save(path: &Path, text: &str) -> Result<()> {
    fs::create_dir_all(path.parent().unwrap())?;
    let tmp = path.with_extension(format!("{}.tmp", std::process::id()));
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&tmp)?;
    file.write_all(text.as_bytes())?;
    fs::rename(tmp, path)?;
    Ok(())
}
fn autostart(on: bool) -> Result<()> {
    let file = auto_path()?;
    if on {
        let exe = env::var("VG_NATIVE_APPIMAGE")
            .unwrap_or(env::current_exe()?.to_string_lossy().to_string());
        ensure!(
            !exe.contains(['\n', '\r', '"', '`', '$', '\\']),
            "Caminho incompatível com início automático."
        );
        save(
            &file,
            &format!(
                "[Desktop Entry]\nType=Application\nName=VibeGateway\nExec=\"{}\" --background\n",
                exe.replace('%', "%%")
            ),
        )?;
    } else if file.exists() {
        fs::remove_file(file)?
    }
    Ok(())
}
struct App {
    quotas: quotas::Monitor,
    ssh: ssh::Monitor,
    central_ssh: ssh::Monitor,
    client_home: Option<PathBuf>,
    prefs: V,
    folder: PathBuf,
    tray: Option<Handle<Tray>>,
    online: bool,
    ui: Option<Child>,
    tx: Sender<Event>,
    codex: Option<Codex>,
    sleeping: Option<V>,
    last: Instant,
    alerted: bool,
    view: V,
    usage: String,
}
impl App {
    fn show(&mut self) -> Result<()> {
        if self.ui.is_some() {
            let _ = self.write(json!({"control":"show"}));
            return Ok(());
        }
        let exe = env::current_exe()?.with_file_name("vibegateway-ui");
        let mut ui = Command::new(exe)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .context("Não foi possível abrir o painel Wry")?;
        let stdout = ui.stdout.take().unwrap();
        let tx = self.tx.clone();
        thread::spawn(move || {
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                if let Ok(req) = serde_json::from_str(&line) {
                    if tx.send(Event::Request(req)).is_err() {
                        return;
                    }
                }
            }
            let _ = tx.send(Event::WindowEnded);
        });
        self.ui = Some(ui);
        Ok(())
    }
    fn write(&mut self, v: V) -> Result<()> {
        if let Some(ui) = self.ui.as_mut() {
            writeln!(ui.stdin.as_mut().unwrap(), "{v}")?
        }
        Ok(())
    }
    fn state(&self) -> V {
        let mut state = self.prefs.clone();
        state["tray"] = json!(self.online);
        state["connected"] = json!(self.codex.is_some() || self.sleeping.is_some());
        state["auto"] = json!(auto_path().is_ok_and(|p| p.exists()));
        state["notifications"] = json!(Path::new("/usr/bin/notify-send").exists());
        state["version"] = json!(env!("CARGO_PKG_VERSION"));
        state["packaged"] = json!(true);
        #[cfg(feature = "smoke")]
        {
            state["liveTest"] = json!(env::var("VIBE_CHECK_LOCAL").as_deref() == Ok("1"));
        }
        state["view"] = self.view.clone();
        state
    }
    fn update(&mut self, label: String) {
        if self.usage == label {
            return;
        }
        self.usage = label.clone();
        if let Some(t) = &self.tray {
            t.update(|t| t.label = label);
        }
    }
    fn track(&mut self, limits: &V) {
        self.last = Instant::now();
        let mut high = false;
        let mut parts = vec![];
        for l in limits.as_array().into_iter().flatten() {
            let used = l["usedPercent"].as_f64().unwrap_or_default();
            high |= used >= self.prefs["threshold"].as_f64().unwrap_or(80.);
            let minutes = l["windowDurationMins"].as_u64().unwrap_or_default();
            let period = if minutes == 10080 {
                "Semana".into()
            } else {
                format!("{}h", minutes / 60)
            };
            parts.push(format!("{period} · {used}%"));
        }
        if parts.is_empty() {
            self.update("Cotas indisponíveis".into());
            return;
        }
        self.update(parts.join("   "));
        if high && !self.alerted && self.prefs["alerts"] == true {
            notify(&usage_label(self.prefs["language"].as_str().unwrap_or("en"), &self.usage));
            self.alerted = true
        }
        if !high {
            self.alerted = false
        }
    }
    fn busy(&self) -> bool {
        self.codex.as_ref().is_some_and(Codex::busy)
    }
    fn request(&mut self, req: &V) -> Result<V> {
        let data = &req["data"];
        let action = req["action"].as_str().unwrap_or_default();
        match action {
            #[cfg(feature = "smoke")]
            "test" => {
                eprintln!("SMOKE {req}");
                Ok(V::Null)
            }
            "activeAgents" => orca::agents(),
            "state" => Ok(self.state()),
            "openDesktop" => {
                ensure!(!self.quotas.busy(), "Aguarde a operação de contas.");
                ensure!(self.prefs["clientUnavailable"] != true, "Escolha um perfil de cliente disponível.");
                let home = library::client_home(self.prefs["clientProfile"].as_str().unwrap_or_default())?;
                ensure!(home == self.client_home, "O perfil mudou. Selecione o cliente novamente.");
                open_desktop(home.as_deref())?;
                Ok(V::Null)
            }
            "selectClient" => {
                let key = data["profile"].as_str().context("Perfil inválido.")?;
                ensure!(!self.quotas.busy(), "Aguarde a atualização das contas.");
                ensure!(self.codex.is_none() && self.sleeping.is_none(), "Desconecte o monitor local antes de trocar.");
                let dir = desktop_profile::profile_for(self.client_home.as_deref())?;
                ensure!(desktop_profile::read_status(&dir)["ready"] != true, "Feche o Codex Desktop antes de trocar o cliente.");
                let home = library::client_home(key)?;
                let mut next = self.prefs.clone();
                next["clientProfile"] = json!(key);
                next["clientUnavailable"] = json!(false);
                save(&self.folder.join("preferences.json"), &next.to_string())?;
                self.client_home = home;
                self.prefs = next;
                Ok(self.state())
            }
            "ssh" if data["central"] == true => self.central_ssh.request(data),
            "ssh" => self.ssh.request(data),
            "sshDesktop" => {
                let central = data["central"] == true;
                let monitor = if central { &mut self.central_ssh } else { &mut self.ssh };
                let state = monitor.request(&json!({"op":"status","central":central}))?;
                ensure!(!central || state["rules"]["*"].as_array().is_some_and(|v| !v.is_empty()), "Atualize os perfis do VibeGateway.");
                ensure!(state["accounts"].as_array().is_some_and(|a| !a.is_empty()),
                        "Sincronize o Debian primeiro.");
                let mut child = Command::new(env::current_exe()?.with_file_name("vibegateway-bridge"))
                    .env("VIBEGATEWAY_CENTRAL", if central { "1" } else { "0" })
                    .arg("--desktop-ssh").current_dir(env::var_os("HOME").context("HOME ausente")?)
                    .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).spawn()?;
                thread::spawn(move || { let _ = child.wait(); });
                Ok(V::Null)
            }
            "renameProfile" => library::profile_action("rename-profile",data),
            "removeProfile" => {
                let key = data["id"].as_str().context("Perfil inválido.")?;
                ensure!(!orca::agents()?.as_array().unwrap().iter().any(|a| a["account"] == key),
                        "A conta está em uso por um agente.");
                ensure!(!self.quotas.busy(), "Aguarde a atualização das contas.");
                ensure!(self.prefs["clientProfile"] != key, "Troque o perfil base antes de removê-lo.");
                let dir = desktop_profile::profile_for(self.client_home.as_deref())?;
                ensure!(desktop_profile::read_status(&dir)["ready"] != true, "Feche o Desktop antes de remover a conta.");
                library::profile_action("remove-profile",data)
            }
            "modelPreferences" => library::profile_action("model-preferences",data),
            "failoverProjects" => {
                let mut cmd = ssh::controller("order-projects");
                codex::use_profile(&mut cmd,self.client_home.as_deref());
                let out = cmd.output()?;
                ensure!(out.status.success(), "Não foi possível consultar os projetos SSH.");
                Ok(serde_json::from_slice(&out.stdout)?)
            }
            "failover" => library::failover(data),
            "libraryAccounts" => Ok(library::load()?["accounts"].take()),
            "providerFolder" => Ok(data["project"].clone()),
            "orcaTeam" => orca::team(data),
            "orcaGoals" => orca::goals(data),
            "orcaStatus" => orca::status(false),
            "installOrca" => orca::status(true),
            "library" => library::load(),
            "profileQuotas" => {
                if matches!(data["op"].as_str(), Some("switch")) {
                    ensure!(
                        self.codex.is_none() && self.sleeping.is_none(),
                        "Desconecte o monitor local antes de mudar de conta."
                    );
                    let bridge = desktop_profile::read_status(&desktop_profile::profile_for(self.client_home.as_deref())?);
                    ensure!(
                        bridge["ready"] != true,
                        "Feche o Desktop do Bridge antes de mudar de conta."
                    );
                }
                self.quotas.poll(data, self.client_home.clone())
            }
            "bridgeStatus" => {
                let dir = match &self.client_home {
                    Some(home) => desktop_profile::profile_for(Some(home))?,
                    None => desktop_profile::profile()?,
                };
                Ok(desktop_profile::read_status(&dir))
            }
            "retain" => {
                self.view = data["view"].clone();
                Ok(V::Null)
            }
            "settings" => {
                ensure!(
                    [70, 80, 90, 95].contains(&data["threshold"].as_i64().unwrap_or(0))
                        && ["background", "auto", "alerts", "sleep"]
                            .iter()
                            .all(|k| data[*k].is_boolean()),
                    "Preferências inválidas."
                );
                let language = data["language"].as_str().unwrap_or("en");
                ensure!(matches!(language, "en" | "pt-BR" | "es"), "Preferências inválidas.");
                autostart(data["auto"] == true)?;
                let mut p = self.prefs.clone();
                p["language"] = json!(language);
                p["warmup"] = json!(data["warmup"] == true);
                for key in ["background", "alerts", "threshold", "sleep"] {
                    p[key] = data[key].clone()
                }
                save(&self.folder.join("preferences.json"), &p.to_string())?;
                self.prefs = p;
                if let Some(tray) = &self.tray { tray.update(|t| t.language = language.to_owned()); }
                Ok(self.state())
            }
            "choose" => {
                if let Some(dir) = data["project"].as_str() {
                    ensure!(
                        self.codex.is_none(),
                        "Desconecte o projeto antes de escolher outra pasta."
                    );
                    let path = Path::new(dir).canonicalize()?;
                    ensure!(path.is_dir(), "Selecione uma pasta.");
                    self.prefs["project"] = json!(path);
                    save(
                        &self.folder.join("preferences.json"),
                        &self.prefs.to_string(),
                    )?;
                }
                Ok(self.state())
            }
            "disconnect" => {
                ensure!(
                    !self.busy(),
                    "Aguarde o término da execução antes de desconectar."
                );
                self.codex = None;
                self.sleeping = None;
                self.alerted = false;
                self.view = V::Null;
                self.update("Desconectado".into());
                Ok(self.state())
            }
            "connect" if self.codex.is_none() => {
                ensure!(!self.quotas.busy(), "Aguarde a operação de contas.");
                let mut c = Codex::start(self.prefs["project"].as_str().unwrap_or_default(), self.client_home.as_deref())?;
                let snapshot = c.panel_snapshot()?;
                if let Some(old) = self.sleeping.take() {
                    if c.identity().as_ref() != Some(&old) {
                        self.view = V::Null;
                        bail!("A conta mudou durante a suspensão. Conecte novamente para iniciar sem o contexto anterior.");
                    }
                }
                self.track(&snapshot["limits"]);
                self.codex = Some(c);
                Ok(snapshot)
            }
            "connect" | "snapshot" => {
                let c = self.codex.as_mut().context("Conecte o Codex local.")?;
                let r = c.panel_snapshot()?;
                if r["limits"].is_array() {
                    self.track(&r["limits"])
                }
                Ok(r)
            }
            _ => bail!("Ação indisponível no painel."),
        }
    }
}
fn main() -> Result<()> {
    if env::args_os().nth(1).as_deref() == Some(std::ffi::OsStr::new("--install-orca")) {
        println!("{}", orca::status(true)?);
        return Ok(());
    }
    if let Some(op @ ("--sync-profiles" | "--register-profile")) = env::args().nth(1).as_deref() {
        let args: Vec<_> = env::args_os().skip(2).collect();
        let register = op == "--register-profile";
        ensure!(args.len() == if register { 2 } else { 0 },
            "Use --register-profile ID CODEX_HOME ou --sync-profiles");
        let result = Command::new("/usr/bin/python3")
            .args(["-I", "-B", "-c", include_str!("../library.py"), if register { "register" } else { "projects" }])
            .args(args)
            .status()?;
        ensure!(result.success(), "A importação não foi concluída.");
        return Ok(());
    }
    if let Some(
        arg @ ("--desktop" | "--server" | "--desktop-server" | "--server-status" | "--status"),
    ) = env::args_os().nth(1).as_deref().and_then(|s| s.to_str())
    {
        use std::os::unix::process::CommandExt;
        let bridge = env::current_exe()?.with_file_name("vibegateway-bridge");
        let mut command = Command::new(bridge);
        let file = config()?.join("vibegateway-native/preferences.json");
        if file.exists() {
            let prefs: V = serde_json::from_slice(&fs::read(file)?)?;
            ensure!(prefs["clientUnavailable"] != true, "Selecione o perfil do cliente no painel.");
            let home = library::client_home(prefs["clientProfile"].as_str().unwrap_or_default())?;
            codex::use_profile(&mut command, home.as_deref());
        }
        return Err(command.arg(arg).exec().into());
    }
    let home = PathBuf::from(env::var_os("HOME").context("HOME ausente")?);
    let mut paths = env::split_paths(&env::var_os("PATH").unwrap_or_default()).collect::<Vec<_>>();
    paths.push(home.join(".local/bin"));
    env::set_var("PATH", env::join_paths(paths)?);
    let folder = config()?.join("vibegateway-native");
    fs::DirBuilder::new()
        .recursive(true)
        .mode(0o700)
        .create(&folder)?;
    fs::set_permissions(&folder, fs::Permissions::from_mode(0o700))?;
    let lock = OpenOptions::new()
        .create(true)
        .truncate(false)
        .write(true)
        .open(folder.join("lock"))?;
    let socket = folder.join("control.sock");
    let arg = env::args().nth(1).unwrap_or_default();
    if fs2::FileExt::try_lock_exclusive(&lock).is_err() {
        let cmd = match arg.as_str() {
            "--quit" => "quit",
            "--close" => "close",
            "--background" => return Ok(()),
            _ => "show",
        };
        UnixDatagram::unbound()?.send_to(cmd.as_bytes(), socket)?;
        return Ok(());
    }
    if matches!(arg.as_str(), "--close" | "--quit") {
        return Ok(());
    }
    if socket.exists() {
        fs::remove_file(&socket)?
    }
    let listener = UnixDatagram::bind(&socket)?;
    let (tx, rx) = mpsc::channel();
    let actions = tx.clone();
    thread::spawn(move || {
        let mut buf = [0; 32];
        while let Ok(n) = listener.recv(&mut buf) {
            let ev = match &buf[..n] {
                b"show" => Event::Show,
                b"quit" => Event::Quit,
                b"close" => Event::Close,
                _ => continue,
            };
            if actions.send(ev).is_err() {
                break;
            }
        }
    });
    let mut prefs =
        json!({"background":true,"alerts":false,"threshold":80,"project":"","sleep":false});
    if let Some(p) = fs::read(folder.join("preferences.json"))
        .ok()
        .and_then(|b| serde_json::from_slice::<V>(&b).ok())
        .filter(V::is_object)
    {
        prefs = p;
    }
    let tray = Tray {
        tx: tx.clone(),
        language: prefs["language"].as_str().unwrap_or("en").into(),
        label: "Desconectado".into(),
    }
    .spawn()
    .ok();
    #[cfg(feature = "smoke")]
    if env::var("VIBE_CHECK_SLEEP").is_ok() {
        prefs["sleep"] = json!(true);
    }
    if let Ok(dir) = env::var("VIBE_PROJECT") {
        prefs["project"] = json!(Path::new(&dir).canonicalize()?)
    }
    let client_home = library::client_home(prefs["clientProfile"].as_str().unwrap_or_default())
        .unwrap_or_else(|_| {
            prefs["clientProfile"] = json!("");
            prefs["clientUnavailable"] = json!(true);
            None
        });
    let mut app = App {
        client_home,
        quotas: Default::default(),
        ssh: Default::default(),
        central_ssh: Default::default(),
        prefs,
        folder,
        online: tray.is_some(),
        tray,
        ui: None,
        tx,
        codex: None,
        sleeping: None,
        last: Instant::now(),
        alerted: false,
        view: V::Null,
        usage: "Desconectado".into(),
    };
    let mut recovery: Option<Child> = None;
    let mut next_recovery = Instant::now();
    let mut warm_worker: Option<std::process::Child> = None;
    let mut next_check = Instant::now();
    let mut exit_after_turn = false;
    let mut fallback = if app.online {
        None
    } else {
        Some(Instant::now() + Duration::from_secs(5))
    };
    if arg != "--background" || app.tray.is_none() {
        app.show()?;
    }
    loop {
        let wait = if app.busy() { 100 } else { 1000 };
        match rx.recv_timeout(Duration::from_millis(wait)) {
            Ok(Event::Desktop) => {
                if let Err(e) = app.request(&json!({"action":"openDesktop"})) {
                    notify(&localized(app.prefs["language"].as_str().unwrap_or("en"), &e.to_string()));
                }
            }
            Ok(Event::Show) => {
                exit_after_turn = false;
                app.show()?
            }
            Ok(Event::Close) => {
                let _ = app.write(json!({"control":"close"}));
            }
            Ok(Event::Online(b)) => {
                app.online = b;
                fallback = if b {
                    None
                } else {
                    Some(Instant::now() + Duration::from_secs(8))
                };
            }
            Ok(Event::Quit) => {
                if app.busy() {
                    notify(&localized(app.prefs["language"].as_str().unwrap_or("en"), "Interrompa ou conclua a execução antes de sair."));
                    app.show()?;
                } else {
                    break;
                }
            }
            Ok(Event::WindowEnded) => {
                if let Some(mut child) = app.ui.take() {
                    let status = child.wait()?;
                    if !status.success() {
                        eprintln!("Painel encerrado: {status}");
                    }
                }
                if !app.online || app.prefs["background"] != true {
                    if !app.busy() {
                        break;
                    }
                    exit_after_turn = true;
                    notify(&localized(app.prefs["language"].as_str().unwrap_or("en"), "A execução continua. Reabra o VibeGateway para acompanhar."));
                }
            }
            Ok(Event::ProviderReply(pid, result)) => {
                if app.ui.as_ref().is_some_and(|ui| ui.id() == pid) {
                    let _ = app.write(result);
                }
            }
            Ok(Event::Request(req)) if req["action"] == "providers" => {
                // Keyring prompts and network discovery must not block tray or quota events.
                if let Some(ui) = &app.ui {
                    let pid = ui.id();
                    let tx = app.tx.clone();
                    thread::spawn(move || {
                        let result = match library::profile_action("providers", &req["data"]) {
                            Ok(value) => json!({"id":req["id"],"value":value}),
                            Err(e) => json!({"id":req["id"],"error":e.to_string()}),
                        };
                        let _ = tx.send(Event::ProviderReply(pid, result));
                    });
                }
            }
            Ok(Event::Request(req)) => {
                let result = match app.request(&req) {
                    Ok(value) => json!({"id":req["id"],"value":value}),
                    Err(e) => json!({"id":req["id"],"error":e.to_string()}),
                };
                let _ = app.write(result);
            }
            Err(_) => {}
        }
        if fallback.is_some_and(|d| Instant::now() > d) {
            fallback = None;
            if app.ui.is_none() {
                app.show()?;
            }
        }
        if exit_after_turn && app.ui.is_none() && !app.busy() {
            break;
        }
        // A provider supervisor may reap the adapter's child on exit.
        // Restart the independent monitor only for a pending local queue.
        if Instant::now() >= next_recovery {
            next_recovery = Instant::now() + Duration::from_secs(15);
            if recovery.as_mut().is_some_and(|c| matches!(c.try_wait(), Ok(Some(_)))) {
                recovery = None;
            }
            if recovery.is_none() && orca::needs_monitor() {
                if let Ok(exe) = env::current_exe() {
                    recovery = Command::new(exe.with_file_name("vibegateway-orca"))
                        .arg("--vg-watch-quota").stdin(Stdio::null()).spawn().ok();
                }
            }
        }
        if let Some(child) = warm_worker.as_mut() {
            if child.try_wait()?.is_some() {
                warm_worker = None;
            }
        }
        if app.prefs["warmup"] != true {
            next_check = Instant::now();
        } else if !exit_after_turn && !app.quotas.busy() && warm_worker.is_none()
            && Instant::now() >= next_check
        {
            next_check = Instant::now() + Duration::from_secs(3600);
            let script = concat!(include_str!("../warmup.py"), "\n", include_str!("../library.py"));
            match Command::new("/usr/bin/python3")
                .args(["-I", "-B", "-c", script, "warmup"])
                .arg(std::process::id().to_string())
                .stdin(Stdio::null()).spawn()
            {
                Ok(child) => warm_worker = Some(child),
                Err(e) => eprintln!("warmup: {e}"),
            }
        }
        // Never suspend an active turn or a service monitoring quota alerts.
        if app.ui.is_none()
            && !exit_after_turn
            && app.online
            && app.prefs["sleep"] == true
            && app.prefs["alerts"] != true
            && !app.busy()
        {
            if let Some(key) = app.codex.as_ref().and_then(Codex::identity) {
                app.sleeping = Some(key);
                app.codex = None;
                app.update("Codex em repouso".into());
            }
        }
        if let Some(c) = app.codex.as_mut() {
            if c.pump().is_err() {
                app.update("Conexão interrompida".into());
            } else if app.last.elapsed().as_secs() >= 61 {
                match c.usage() {
                    Ok(l) => app.track(&l),
                    Err(_) => {
                        app.last = Instant::now();
                        app.update("Cotas indisponíveis".into());
                    }
                }
            }
        }
    }
    if let Some(mut child) = app.ui.take() {
        child.stdin.take();
        let _ = child.wait();
    }
    let _ = fs::remove_file(socket);
    Ok(())
}
