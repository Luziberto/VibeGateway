# VibeGateway CLI for Linux

From the repository root, run `./cli/vibegateway-cli` or `npm run cli`. From the extracted package, run `./vibegateway-cli`. Keep the entire directory together. To run the CLI from any project, create a symbolic link to the executable in a directory on your PATH.

The CLI uses Python 3.11 or later with curses and the official Codex executable. It prefers `/usr/lib/chatgpt/resources/codex` and falls back to `codex` on your PATH. The Orca adapter requires the official path and Python 3.14, as in Native. The packaged CLI includes the adapter and runs without Node.js, Rust, or the graphical dashboard.

## Navigation

Use **↑/↓** or **j/k** to select, **Enter** to open, **Esc** to go back, and **q** to quit. **PgUp/PgDn** scroll through details. Set `NO_COLOR=1` to disable colors. The terminal menus currently use Portuguese.

1. Select **Adicionar conta** (Add account) and give the profile a unique name. For browser sign-in, follow the Codex instructions. For device sign-in, open the page shown by the official client. Never share the code.
2. Under **Perfis e cotas** (Profiles and quotas), choose an account and launch Codex in the current directory. Your selection applies to that process. Exiting Codex returns you to the menu.
3. **Atualizar saldo ao vivo** (Refresh quotas) queries accounts without sending messages. Bars show remaining quota and reset times use local time. A missing reading does not mean zero quota.
4. **Sincronizar biblioteca** (Sync library) rebuilds the shared index of profiles, projects, and conversations. Use it after login changes to update saved readings. The menu keeps recent queries for the current session.

Without a registry, `chatgpt-default` points to `~/.codex`. New accounts use private directories under `$XDG_DATA_HOME/vibegateway-native/profiles` (default `~/.local/share/vibegateway-native/profiles`). Codex handles authentication. Native shares the registry. **Encerrar login** (Sign out) also affects other clients using that profile. Finish active tasks first. Use the same account when signing back in.

## Orca

1. From the repository, run `npm run build:orca` to compile the adapter with Cargo. The extracted package already includes it.
2. Open **Orca e agentes** (Orca and agents), choose **Instalar / atualizar adaptador** (Install or update adapter), and confirm. This replaces only the current user’s copy.
3. In Orca, save the previous value of **Settings → Agents → Codex → Command**. Paste the absolute path shown by the CLI. Select **Chat** or **Terminal**. For an existing local CLI session, exit the idle CLI and run the adapter with `resume <thread-id>` in the same Orca tab. Interactive terminals check project priority on each submission.
4. Return to the monitor to see reservations, models, short session IDs, and turn status. The display updates every 1.5 seconds. A reservation may be a quota check. The installed status confirms the file exists. Watch an active turn to verify Orca is using it.

The CLI leaves the global Codex command unchanged. To disconnect, finish active tasks and restore the previous Orca command. The terminal monitor shows local agents. Background recovery after an Orca restart may require the Native tray service.

## Direct commands

Run these examples from the repository root. Replace `ID` with the identifier returned by `profiles`.

```sh
./cli/vibegateway-cli login "Work" --device-auth
./cli/vibegateway-cli profiles --json
./cli/vibegateway-cli quotas --json
./cli/vibegateway-cli open ID
./cli/vibegateway-cli sync
./cli/vibegateway-cli orca status --json
./cli/vibegateway-cli orca install
./cli/vibegateway-cli logout ID --yes
```

Omit `--device-auth` to sign in through the browser. Without an interactive terminal, running the CLI with no arguments prints help. JSON output may contain profile names, session IDs, and local paths. Review it before sharing.

## Goals with native Orca bots

Install adapter 0.46.0 or later and open new Orca chats. Under **Bots → New bot**, create local Codex bots for the roles you need or reuse existing bots. Home chat history persists, so use dedicated bots for projects that need separate histories. Check names with `vibegateway-cli goals bots`. The coordinator and reviewer must be different bots. Other roles are optional.

Start in the root of a local project already open in Orca. Replace the example bot names with yours and choose a trusted acceptance command. Put `--check` last.

```bash
vibegateway-cli goals start 'Implement shipping costs and test edge cases' \
  --bot 'coord=VG Coordination' --bot 'research=VG Research' \
  --bot 'architecture=VG Architecture' --bot 'development=VG Development' \
  --bot 'qa=VG QA' --bot 'security=VG Security' --bot 'review=VG Review' \
  --parallel 2 --rounds 3 --turns 30 --minutes 60 \
  --check python3 -m unittest discover -v
```

The command prints the goal ID and starts a background controller. Bots advise the worker. Research and Architecture can run together, as can QA and Security. Development prepares instructions for an independent Codex chat in the original workspace. That worker edits the current folder and receives corrections in subsequent rounds. Set the model and reasoning effort in **Model and performance** for each Gateway account. Chats, bots, workers and squads apply the selected account’s compatible preferences on every turn, including retries. Unset fields inherit the client settings. Older project overrides are ignored. The `goals configure` and `goals start` commands no longer accept `--model` or `--effort`.

The controller reserves accounts per turn. Concurrent participants use separate identities. When no account is free, it waits and retries until the deadline. Use `--parallel 1` to run sequentially. Bots have no permanent account assignment. Without the adapter, Orca receives only a temporary task identifier.

| Command | Effect |
| --- | --- |
| `vibegateway-cli goals list` | List local goals. |
| `vibegateway-cli goals status ID` | Inspect the current stage, memory, checks, and history. |
| `vibegateway-cli goals pause ID` | Stop new submissions after the current stage. Submitted turns may finish. |
| `vibegateway-cli goals note ID 'Preserve the public API'` | Replace guidance for upcoming turns. |
| `vibegateway-cli goals resume ID` | Resume a paused or blocked goal. The deadline includes pauses. |
| `vibegateway-cli goals recover` | Recover interrupted controllers. New adapter chat processes also trigger recovery. |

The controller does not automatically resend a turn whose outcome is unknown. Check the Orca session if a goal is blocked.

Approval requires a zero exit code and the exact word `APROVADO` (“approved”) on the reviewer’s first line. Otherwise, the controller starts another round with reports and recent results. Time, turn, and round limits restrict new submissions. They do not measure tokens or spending. The check times out after 120 seconds. A full approved round uses nine turns including the final summary.

**Security:** The acceptance command runs locally with your permissions, outside the agent sandbox. Use trusted projects and tests, preferably with criteria outside the editable directory. Keep secrets out of arguments and output. Participants share the goal, guidance, and excerpts from reports and tests. State and invitations under `$XDG_DATA_HOME/vibegateway-native/orca/goals` (default `~/.local/share/vibegateway-native/orca/goals`) may contain private data.

### Project orchestration · Native 0.47 and CLI 0.3

Open **Integrations → Orca IDE → Orchestration** and select a local folder. Enter tests as an argument list such as `["python3","-m","unittest","discover"]`. Settings live outside the repository and apply to the exact folder and local Orca profile. The CLI uses the current folder.

```bash
vibegateway-cli goals configure --strategy auto --turns 30 --minutes 60 --check python3 -m unittest discover
vibegateway-cli goals preview 'Implement the API, interface, and tests'
vibegateway-cli goals preview 'Objetivo contínuo: monitor test failures'
vibegateway-cli goals dashboard
```

Type a request in a local Orca Codex chat. Preview applies the same text rules before checking account availability. With `auto`, questions and small changes stay in one chat, independent tasks can use workers, and three or more areas can trigger squads. Automatic continuing-goal detection recognizes Portuguese phrases such as `Objetivo contínuo` (“continuing goal”). Use `goals start` to launch an English goal directly.

Choose `individual`, `workers`, `squads`, or `bots` to set the strategy for work requests. Use `/multiagent 2 task` for manual selection. Automatic teams may shrink or fall back to the current chat. An explicit count or squad request requires the requested minimum.

The default bot names are literal identifiers. They are `VG Coordenação`, `VG Revisão`, `VG Pesquisa`, `VG Arquitetura`, `VG Desenvolvimento`, `VG QA`, and `VG Segurança`. The first two are required. To use custom names, pass `--bot coord=Coordinator --bot review=Reviewer` before `--check`. To propose a missing bot, ask a local bot chat to run `vibegateway-cli goals offer research`, accept the card in Orca, and open Home.

`goals start` and the dashboard’s bot launch action start a goal directly. The next goal inherits the folder’s last approved summary. Goals in the same folder run in queue order. Use `--cycles 2 --interval 15` to repeat an approved delivery after 15 minutes. The default is one cycle. Each cycle has its own round limit. All cycles share the deadline and turn budget.

`goals reset` removes the saved strategy while preserving history and running goals. Track progress by goal ID. A registration receipt confirms only that the supervisor started.
