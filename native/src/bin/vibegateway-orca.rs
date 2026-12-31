// Dedicated Orca command. Never register a global codex shim or start Electron.
use std::{env, ffi::OsString, os::unix::process::CommandExt, process::Command};

const RECOVERY: &str = concat!(
    "__name__ = 'vg_watch'\n",
    include_str!("../library.py"), "\n",
    include_str!("../orca_recovery.py"), "\nwatch_queue()\n"
);

#[path = "../provider_embed.rs"]
mod provider_embed;
#[path = "../orca_terminal.rs"]
mod terminal;
const TRANSPORT: &str = concat!(
    "import sys\nexec(sys.argv.pop(1))\n",
    "__name__ = 'vg_orca'\n",
    include_str!("../library.py"), "\n",
    include_str!("../failover.py"), "\n",
    include_str!("../desktop.py"), "\n",
    include_str!("../orca_recovery.py"), "\nWATCH_BINARY = sys.argv.pop(1)\n",
    include_str!("../orca.py"), "\nexec(sys.argv.pop(1))\norca()\n"
);

fn structured(args: &[OsString]) -> bool {
    let Some(index) = args.iter().position(|arg| arg == "app-server") else {
        return false;
    };
    // A CLI prompt or option value named "app-server" is not a subcommand.
    let mut prefix = args[..index].iter();
    while let Some(arg) = prefix.next() {
        let word = arg.to_string_lossy();
        match word.as_ref() {
            "-c" | "--config" | "--enable" | "--disable" | "-m" | "--model" | "--local-provider" => {
                if prefix.next().is_none() {
                    return false;
                }
            }
            _ if word.starts_with('-') => {}
            _ => return false,
        }
    }
    let tail = &args[index + 1..];
    tail.is_empty() || tail == ["--listen", "stdio://"] || tail == ["--listen=stdio://"]
}

fn main() -> std::io::Result<()> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    if args.first().is_some_and(|s| s == "--vg-goals") {
        return Err(Command::new("/usr/bin/python3")
            .args(["-IB", "-c", concat!("import sys\nsys.argv.pop(0)\n", include_str!("../orca_plan.py"), "\n", include_str!("../orca_goals.py"))])
            .arg(env::current_exe()?).args(&args[1..]).exec());
    }
    if args == ["--vg-recover-terminals"] {
        return Err(Command::new("/usr/bin/python3").args(["-IB", "-c", concat!(
            "__name__ = 'vg_terminal_watch'\n", include_str!("../library.py"), "\n",
            include_str!("../orca_recovery.py"), "\n", include_str!("../orca_terminal_recovery.py"),
            "\nrecover_terminals(sys.argv[1])")]).arg(env::current_exe()?).exec());
    }
    if args == ["--vg-watch-quota"] {
        return Err(Command::new("/usr/bin/python3").args(["-IB", "-c", RECOVERY]).exec());
    }
    let terminal_server = args.first().is_some_and(|s| s=="--vg-terminal-server");
    let args = if terminal_server { args[1..].to_vec() } else { args };
    let mut cmd = if structured(&args) {
        let mut command = Command::new("/usr/bin/python3");
        command.args(["-IB", "-c", TRANSPORT, provider_embed::PROVIDERS]).arg(env::current_exe()?).arg(concat!(include_str!("../orca_plan.py"), "\n", include_str!("../orca_team.py"), "\n", include_str!("../orca_terminal_recovery.py")));
        command.env_remove("VIBEGATEWAY_ORCA_TERMINAL");
        if terminal_server { command.env("VIBEGATEWAY_ORCA_TERMINAL", "1"); }
        command
    } else if env::var_os("ORCA_TAB_ID").is_some() && std::io::IsTerminal::is_terminal(&std::io::stdin()) && terminal::interactive(&args) {
        return terminal::run(args);
    } else {
        Command::new("/usr/lib/chatgpt/resources/codex")
    };
    Err(cmd.args(args).env_remove("CODEX_CLI_PATH").exec())
}

#[test]
fn only_structured_stdio() {
    for (line, expected) in [
        ("-c features.plugins=false app-server", true),
        ("exec app-server", false),
        ("--model app-server", false),
        ("app-server --listen stdio://", true),
        ("app-server --listen=stdio://", true),
        ("app-server --listen ws://localhost:8888", false),
        ("app-server proxy", false),
        ("app-server generate-ts", false),
        ("--version", false),
    ] {
        assert_eq!(structured(&line.split_whitespace().map(OsString::from).collect::<Vec<_>>()), expected);
    }
}
