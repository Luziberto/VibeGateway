# VibeGateway Native for Linux

Native runs a Rust service with a KSNI tray icon and a separate Wry window using GTK 3 and WebKitGTK 4.1. The window executable embeds the Vue dashboard. The resident service communicates with a dedicated Codex App Server over JSON-RPC through stdio. The dashboard needs no HTTP listener. Optional external providers use a temporary loopback adapter. Electron and the standalone web server are separate editions.

[← VibeGateway](../README.md) · [Getting started](#getting-started) · [Profiles](#registering-isolated-profiles) · [Priority](#profile-priority) · [SSH](#ssh-servers-on-linux) · [Development](#development) · [Orca](#integrations-and-active-agents--040)

## Dashboard language · 0.21

The dashboard opens in English by default. Under **Preferences → Language**, select English, Português (Brasil), or Español. The interface changes immediately. Save preferences in the selected language to keep it on restart.

## Automatic client selection on Linux · 0.20

The Gateway window selects the last profile with confirmed quota in the default order and keeps it while it can send. The server selects the first available profile in project order. Client selection applies to this window and leaves the global Codex login unchanged.

While idle, the Bridge checks the active account every minute. If all accounts are exhausted, it retries every 30 seconds or near the expected reset. Query time adds to these intervals. An inconclusive reading does not confirm a reset. The dashboard shows both local and SSH client status.

The Bridge waits for turns to finish before announcing a switch. Desktop may briefly show its home screen. The Bridge asks the same Linux window to resume the last persistent conversation through its conversation link.

For windows launched by Gateway 0.20, a local process uses Electron’s private channel to preserve text, file mentions, selection, cursor position, and attachment order. It keeps a copy in memory for up to two minutes without using the clipboard, opening a network port, or sending the draft over SSH. This depends on Codex Desktop interface markers that may change in later versions.

The process checks the active conversation before capture and restoration. It preserves existing text at the destination. If capture fails, the dashboard reports a deferred switch and the Bridge retries. Embedded PNG, JPEG, WebP, and GIF images share a 32 MiB limit after base64 encoding. Files and folders remain local references. Keep them accessible at their original paths without replacing them.

SSH windows also use the local editor. Restoring drafts does not transfer files to Debian. The Gateway delays switching when it cannot identify the content. Later file changes, navigating to another chat, or closing the window can prevent recovery. See `tests/draft.spec.ts` for checks against the wrong conversation and ambiguous editors.

For live tests, set `VG_TEST_SOURCE` and `VG_TEST_TARGET` to distinct profile IDs. Run `python3 -IB tests/client_live.py` without arguments for local profiles, with `--ssh` for Debian profiles, or with `--central` for central profiles over SSH. These optional tests use configured real profiles, a synthetic conversation, and a short message. The test makes the second profile available after the conversation starts without modifying quota figures.

## Getting started

Use Linux x86-64 with glibc 2.39 or later, GTK 3, and WebKitGTK 4.1. The tray requires StatusNotifierWatcher. Alerts use `notify-send`. AppImage uses the same system libraries and requires FUSE to mount. Without FUSE, extract the tar.gz and run `AppRun`. Keep all four executables together in `usr/bin`. The Debian package installs the `vibegateway-native` command.

1. In **Accounts and quotas**, select **Sync profiles** to import accounts and projects.
2. Drag cards in **Priority** view. For project-specific settings, open **Reorder profiles**, select the project under **Apply order to**, and click **Save order**.
3. Click **Open Codex Desktop** to work. Conversations and histories stay in Desktop. Native does not offer per-conversation rules.
4. Under **Integrations**, the optional local monitor checks Codex CLI account usage. Configure alerts, tray behavior, and automatic startup in **Preferences**.

## Overview and client account (0.12.0)

**Client** shows the connected Desktop login or the selected profile for the next launch. **Server** shows profiles currently processing responses. When idle, it shows the last submission separately. No server reading is available before the first submission. The private `routes.json` file contains profiles, accounts, quotas, projects, and timestamps. It excludes conversation IDs and message content.

Quota cards open **Accounts and quotas** with the corresponding filter. Each valid quota counts once per window in the average, even if several profiles share it. **Available** includes low balances. Status uses the smaller remaining balance across valid five-hour and weekly windows.

While Overview or Accounts is visible, periodic checks update imported profiles without reindexing projects. The dashboard also receives Bridge readings and checks again after resets. Select **Sync profiles** to update all profiles, including idle ones.

To use an imported profile as the client, close Desktop launched through the Bridge, disconnect the local monitor if active, and open **Integrations → Client account**. Select a profile, click **Switch client**, then **Open Codex Desktop**. The profile supplies `CODEX_HOME` and its local settings. The choice persists across launches without changing project rules. **Codex default** restores the original Gateway environment.

## Standalone server for Desktop (0.7.0)

VibeGateway supervises an official Codex App Server process. Desktop can close and reopen while the server keeps running. The local connection uses WebSocket over a private Unix socket without a TCP port. The dashboard’s local monitor keeps its own process.

Choose a signed-in VibeGateway profile. Use the same `CODEX_HOME` and `XDG_DATA_HOME` in both terminals. For an extracted tar.gz, substitute `./AppRun` for `vibegateway-native`. For AppImage, use the executable path.

In the first terminal, replace `ID` with the profile directory name and wait for `"ready":true`.

```bash
export CODEX_HOME="$HOME/.local/share/vibegateway-native/profiles/ID/codex-home"
vibegateway-native --server
```

In the second terminal, open Desktop.

```bash
export CODEX_HOME="$HOME/.local/share/vibegateway-native/profiles/ID/codex-home"
vibegateway-native --server-status
vibegateway-native --desktop-server
```

`--desktop-server` requires the standalone server. **Open Codex Desktop** and `--desktop` detect it at startup and use a dedicated process if it is absent. Desktop connected to the server uses a separate UI directory and reuses authentication from `CODEX_HOME`. After restarting the server, close and reopen the connected Desktop to switch to it.

Compare `codexPid` in `--server-status` and `--status` to verify the connection. After Desktop closes, only the former should remain ready. Finish all turns and press **Ctrl+C** in the first terminal to stop the server. This server does not start automatically.

## Codex Desktop through the Bridge

Under **Integrations**, click **Open Codex Desktop** and wait for **Bridge connected**. Use the official app to chat and choose the folder and permissions. The dashboard can stay disconnected.

Start VibeGateway with the `CODEX_HOME` containing the login sessions you want. Desktop shares that directory’s login and history and uses a separate UI profile. The expected Linux installation includes `/usr/lib/chatgpt/ChatGPT` and `/usr/lib/chatgpt/resources/codex`.

To launch directly from the repository root, run `native/target/release/vibegateway-bridge --desktop`. Check `--status` in the same environment. The Bridge forwards JSON-RPC between stdio and the official App Server using WebSocket over a private Unix socket. `bridge.json` contains process IDs, connection state, and event counters. Counters reset when the Bridge restarts. Codex manages history.

## Memory

| Setting | When the window closes |
| --- | --- |
| Keep running in the background | The window process exits. The service keeps Codex connected and refreshes usage about once a minute. |
| Save memory in the system tray | After tasks finish, the service stops its idle Codex process and suspends limit checks. On reopening, it verifies identity before resuming monitoring. |
| Usage notifications | The service keeps the connection for alerts. Notifications take priority over memory saving. |
| Background mode off or tray unavailable | The app waits for active tasks and exits. |

Memory saving defaults to off. Project and tray preferences live in `$XDG_CONFIG_HOME/vibegateway-native` or `~/.config/vibegateway-native`. The private instance socket accepts only show, close-window, and quit commands. Startup at login uses XDG Autostart without automatically prompting for sign-in.

The dashboard uses software compositing to reduce memory use on the test machine. Set `VIBE_USE_GPU=1` to compare with the local WebKit default. Service memory measurements exclude the model, Codex process, AppImage mount, and other clients.

## Development

Run `npm ci` from the repository root. Install Rust 1.92 or later with Cargo, pkg-config, a C compiler, and the GTK 3 and WebKitGTK 4.1 development libraries.

- `npm run native` builds Vue and the four release executables, then opens the dashboard.
- `npm run test:server` checks two consecutive clients, a shared chat ID, duplicate instance protection, and server shutdown with a simulated model.
- `npm run test:bridge` checks two turns and chat resumption using the Desktop CLI and a simulated local model without a real account.
- `npm run test:native` tests the adapter with a simulated CLI, then uses an instrumented build to check the dashboard, close it, measure PSS memory, and reopen Preferences with a temporary XDG profile. Requires an active Linux tray.
- `VIBE_CHECK_LOCAL=1 npm run test:native` adds real account queries without prompts. Add `VIBE_CHECK_SLEEP=1` to test suspension.
- `npm run package:native` rebuilds without instrumentation and writes packages to `release/`. It requires GNU tar, ar, and xz. AppImage also requires `mksquashfs` and an x86-64 AppImage runtime supplied through `APPIMAGE_RUNTIME` or the electron-builder cache listed in `package.sh`.
- `bash tests/native-package.sh` checks the window lifecycle using the extracted AppImage and temporary settings.

`--close` and `--quit` control only the same user’s Native instance. `--background` starts the service without a window when a tray is available. `VIBE_PROJECT` sets the initial directory for testing or local use.

## Local accounts and isolated profiles

Under **Accounts and quotas**, **Codex accounts** queries real local App Server sessions even when the local monitor is disconnected. Every minute while the page is open, the service creates a temporary client with the same `CODEX_HOME` and checks sessions and active quota. Each new login uses a private folder where Codex stores authentication. The Gateway retains the base profile and does not copy conversations during sign-in.

- Choose an **Account name** when adding a profile. Use the pencil icon to rename it. The registry stores the name in `label` separately from the ID and email. Older profiles use the part before `@` with a number if needed. Hover over the question mark or focus it with Tab to see the email.
- Click **Add account**. **Official app** opens another ChatGPT window with separate Codex and Electron directories. Sign in there and allow the browser to open the app if prompted. The Gateway verifies identity through the official client before registering the profile. Close the extra window after confirmation. The original Desktop stays signed in.
- During Linux registration through the official app, the Gateway temporarily associates `codex://` with a user-level forwarder. It checks the process and Electron directory before forwarding callbacks such as `codex://auth/callback` to the new profile window. The official app validates the login. Other links go to the previous handler. Avoid simultaneous browser logins because this association is shared by the Linux user.
- On completion, cancellation, expiration, or window closure, the Gateway restores the previous association while respecting manual changes. The forwarder does not log URLs or codes. If the system blocks the association, **Device code** leaves the default app unchanged.
- For `codex login --device-auth`, select **Device code** before **Add account**. Copy the code, click **Open browser**, and enter it only at `https://auth.openai.com/codex/device`. The Gateway waits up to 30 seconds for a code and 15 minutes for authorization. Cancellation discards the temporary profile. Success resets the selector to **Official app**. Confirmed profiles live in `$XDG_DATA_HOME/vibegateway-native/profiles` (default `~/.local/share/vibegateway-native/profiles`).
- **Activate** asks Codex to select the matching session and workspace. Finish tasks, disconnect the local monitor, and close the Desktop started through the Bridge before switching. The Gateway cannot detect independent clients. Reopen Desktop to check the account and available chats.
- To unlink a profile, select the trash icon and confirm **Remove from Gateway**. If it is the base profile, choose another under **Integrations** first. Close the Bridge Desktop so its open session cannot continue routing to the removed profile. The Gateway removes the profile from the registry, priority order, and warm-up list. Its folder, chats, and login remain intact. Register the folder and sync profiles to link it again.
- **Hide local session** changes only the visibility of an unregistered local Codex session. Choose **Show hidden sessions** to undo it.

Totals estimate remaining quota fractions by plan and window. Only the active account provides a current reading. Other accounts retain their last timestamped reading during the visit. Totals exclude expired readings. Quota cannot transfer between accounts. Local session switching is manual. Resuming chats across identities depends on Codex permissions and has not been validated with two real accounts.

To check the local account without sending messages, run `cargo test --release --locked --manifest-path native/Cargo.toml --bin vibegateway read_local_accounts -- --ignored --nocapture` from the repository root.

## Registering isolated profiles

Without a registry, the dashboard uses `~/.codex`. For an existing account, choose a unique ID and the Codex folder where it is signed in. To create an isolated profile with the installed Linux edition, run

```bash
export CODEX_HOME="$HOME/.local/share/vibegateway-native/profiles/work/codex-home"
mkdir -p -m 700 "$CODEX_HOME"
codex login
vibegateway-native --register-profile work "$CODEX_HOME"
vibegateway-native --sync-profiles
```

For AppImage, replace `vibegateway-native` with the executable path. The private file `~/.config/vibegateway-native/profiles.json` accepts a `profiles` list with `id`, `home`, and optional `name` fields. Use distinct absolute paths. Optional `backupRoots` specifies additional recovery directories with the layout `chats-*/ID/sessions`.

## VibeGateway projects

Dashboard sync and `--sync-profiles` query accounts, projects, and folders without indexing conversations. The Bridge reads local records separately for Desktop continuity. Projects with matching names or shared folders are grouped together.

## Library in the official Desktop app (0.9.0)

For the first import, run `--sync-profiles`. Once imported, close the previous Gateway Desktop window and use **Open Codex Desktop**, `--desktop`, or `--desktop-server`. Without an index, the Bridge keeps the normal session. Launching the official app directly bypasses the Bridge.

The Bridge queries registered imported profiles and the active profile. It groups projects by name or folder, removes duplicate IDs, and separates archived chats. Search finds chats hidden by a collapsed sidebar. Listings read local SQLite metadata, refreshing after events and on the next initial query after 30 seconds. Explicit current-account queries stay on the primary server.

The source profile opens history. Project priority determines the profile for each submission. Auxiliary servers start on demand and stop with the Desktop connection. If another instance holds the chat, release it there and select **Retry**. Sign in again at the source if a profile has disconnected.

When only a JSONL backup remains, the first history read validates the ID and restores a copy to the original session folder without replacing existing files. The backup stays intact. The Bridge does not copy credentials. Test pagination, routing, and restoration offline with `/usr/bin/python3 -I -B tests/desktop_library.py` from the repository root.

## Profile priority

In **Priority** view, drag a card onto another or focus the account number and press the up or down arrow. On touchscreens, drag the handle beside the number. Press Esc to cancel. Moving a card adds that profile to the preferred list or reorders it among existing preferences. Other automatic profiles keep following weekly quota. Custom project orders remain in effect.

Under **Accounts and quotas → Reorder profiles**, configure the default order, submissions without a project, or a specific project. Sorting by name, balance, or reading time changes only the display. All profiles participate. Preferred profiles go first in the saved order. Existing saved orders remain preferred until you select **Set all to automatic** and save. Click **Auto** on a profile to prefer it, or **Preferred** to return it to automatic routing. The remaining profiles, including new imports, are ranked by their latest known percentage of weekly quota remaining. Ties favor the least recently used profile in this running Bridge. An empty project list enables automatic routing even when the default has preferences. Project orders use the merged name and live in `failover.json` beside `library.json`. Choose **Use default order** to remove an override. Plan and organization identify the account. Earlier workspace restrictions and allowlists no longer apply in this version.

Before each submission, the Bridge checks profiles in order and selects the first with confirmed quota. A replenished account becomes eligible on the next submission without interrupting the current response. The Bridge checks an exhausted quota shared by the same user in the same workspace only once. The client login may differ from the account processing the message.

**History can cross personal and business accounts.** The Bridge keeps the conversation ID and copies JSONL history, including tool results, to the destination profile. When switching back, the older copy must exactly match the beginning of the current history. If a destination has divergent history, the Bridge leaves both copies intact and tries the next eligible profile. If no profile is compatible, it attempts to reopen the original conversation without resending the message. An unconfirmed resume stops the transfer to avoid duplicate submissions.

Starting in 0.47.1, the Bridge follows the saved history boundaries after a turn is reverted. It transfers the retained turns and subsequent replacements without replaying discarded turns. When returning to an existing profile, it keeps that profile’s indexed file and extends it only after checking the visible history. Missing or conflicting segments stop the switch. Keep the original session files together. Run `npm run test:transfer` for an isolated round trip across three temporary profiles.

Desktop and managed SSH continue interrupted turns from saved history after a confirmed quota error. If all eligible accounts run out, the connected bridge checks again after 10, 20, 40 and then every 60 seconds, including the original account. Stop the turn to cancel. The bridge saves pending requests on the workstation in private files under `desktop/waiting` or the managed SSH target’s `waiting` directory. These may contain unsent input or a continuation with a partial response. Reopening Desktop automatically checks local waits. SSH waits resume when the managed connection returns. The bridge verifies the latest turn before restarting, skips changed histories and deletes the record after acceptance or explicit cancellation. Ephemeral threads stay in memory. The continuation asks the model to check state before repeating actions. External operations may still run twice. Network errors and transient limits do not trigger retries. Test local routing without real accounts using `/usr/bin/python3 -I -B tests/desktop_library.py`.

## SSH servers on Linux

Use the main Codex window launched by VibeGateway. Existing connections keep their settings and chat history. To enable the integration for a trusted OpenSSH alias `debian-local` on port 22, run the following command from the directory containing the installed Bridge.

```sh
printf '%s\n' '{"enabled":true}' | ./vibegateway-bridge --ssh-integration
```

Reconnect to Debian in Codex. Set `enabled` to `false` and reconnect to restore the original SSH proxy. The diagnostic files are under `~/.local/share/vibegateway-native/ssh/debian-local/central/managed/`.

Only the Gateway launcher adds a private SSH adapter to its search path. It recognizes the Desktop proxy command for the saved user and host, preserves the Desktop forwarding connection and routes WebSocket requests to official remote Codex processes. Other SSH commands use OpenSSH. A changed alias requires reactivation. An incompatible Desktop proxy command can bypass the adapter, so check the current process ID in `routes.json` after Desktop upgrades.

The main window reads the same **Accounts and quotas** rules as local chats before every submission. The Desktop remote project label maps to the local project name or alias. Explicit assignments take precedence, then the most specific remote folder. Remote-only projects also appear in the priority editor. Unassigned chats use the **No project** override. Missing overrides use the default order. Legacy SSH priority lists do not override these settings.

The managed Bridge starts a private App Server without a running daemon or a saved Debian login. On every managed connection it checks the CLI before the Desktop version probe and on direct proxy reconnects. Only the trusted, pinned target is eligible. Linux x86-64 and ARM64 hosts require Python 3.9+ and OpenSSH. The workstation needs curl, Python and access to the official npm registry. Neither npm nor sudo is required on Debian.

The workstation checks the stable `@openai/codex` version (cached for five minutes), downloads the corresponding Linux package and verifies its SHA-512 integrity against registry metadata. The remote installer verifies it again, stages it under `~/.local/share/vibegateway-native/codex-cli`, tests the version and an isolated App Server handshake, then atomically switches `~/.local/bin/codex`. An earlier unmanaged command at that location is preserved as `codex.before-vibegateway-*`. Newer versions are retained. Updates can finish in the background while a working CLI serves the current connection. Reconnect to pick up the new version. If the first download exceeds the Desktop timeout, wait for the completion notification and reconnect. The last attempt is recorded in `$XDG_CACHE_HOME/vibegateway-native/cli/<target-hash>/status.json` (default cache root `~/.cache`).

Run `python3 -IB tests/ssh_bootstrap.py` for offline package checks. The optional `python3 -IB tests/ssh_install_live.py` uses disposable homes on Debian for installation and upgrade tests. It requires an older installed CLI for the upgrade case.

The Debian host receives valid access tokens in memory and the workstation handles renewal. All selected accounts can process remote chat context. The remote servers share the existing Debian `~/.codex` history and project IDs. Handoffs unsubscribe and wait for the old writer before resuming the same thread. Do not edit the same chat simultaneously from another connection. Separate profile histories from the legacy SSH windows stay in their original directories.

To run the opt-in live test, set `VG_TEST_EMPTY` to an exhausted local profile, `VG_TEST_SOURCE` and `VG_TEST_TARGET` to distinct available profiles, and `VG_TEST_HISTORY` to an existing Debian thread ID. Run `node tests/ssh_managed_live.mjs` for a read check or add `--turns` for three short messages in a synthetic thread that is archived on success. The test uses a temporary configuration.

### Legacy SSH modes and tests

Test offline with `python3 -IB tests/ssh_controller.py`. After building the Bridge and refreshing quotas, the optional `python3 -IB tests/ssh_live.py` requires an exhausted account and available quota in `VG_TEST_TARGET`. It opens a test conversation on Debian without sending a message.

### Continuation in version 0.14

When Codex reports a usage limit mid-response, the Bridge attempts one continuation. It keeps the response and streaming text IDs stable for the client. The fallback server receives the history and, if available, the last 4,096 displayed characters as context. The model generates the continuation, so pauses, repetition, or changes in wording are possible. Internal turns may appear separately after history reloads. If switching fails, the client receives the terminal failure. Start the window with the updated Bridge to enable switching.

Both tests below consume quota and create synthetic Debian conversations. Test rules stay in a temporary local folder.

- `python3 -IBu tests/ssh_continuity.py` simulates a stale balance reading and expects a real rejection from `VG_TEST_SOURCE` followed by continuation on `VG_TEST_TARGET`.
- `python3 -IBu tests/ssh_continuity.py --stream` interrupts a real generation on `VG_TEST_SOURCE`, converts the interruption into a quota event in the test, and verifies the full sequence and context on `VG_TEST_TARGET`.

### Central accounts in version 0.15

The legacy separate window uses its own rules. Pass `VIBEGATEWAY_CENTRAL=1` to the Bridge CLI for workstation profiles.

Any connected profile from the selected source can provide access to `debian-local`. The controller starts local official Codex with the selected profile, retrieves authentication over private RPC, and sends the access token to the remote App Server over SSH with strict host key checking. The experimental `chatgptAuthTokens` feature uses `ephemeral` storage. The password and authentication file stay at the source. **Debian receives a valid access token. Use only a host you control.** Renewal requires local Codex and a connected workstation. If the local login expires or identity changes, review authorization on the primary server.

Central history remains in `~/.local/share/vibegateway-codex/<profile>` on Debian. Local window data, metadata, and rules live in the connection’s `central` subfolder. This selection does not migrate histories from Debian accounts. Set `VIBEGATEWAY_CENTRAL=1` when invoking the Bridge from the CLI. The optional `python3 -IBu tests/ssh_central_live.py` uses three synthetic messages and temporary rules to check a round trip between `VG_TEST_SOURCE` and `VG_TEST_TARGET` with the same history. The client test’s `--central` option uses central profiles and sends a short message. These tests consume quota.

### Shared sidebar in local Desktop

When launching Desktop through the Gateway, the Bridge checks imported profiles and refreshes client sidebar shortcuts before Electron starts. Client preferences receive names, paths, order, and ID mappings. Projects and conversations stay in their source databases. Listing chats does not copy session files.

Existing folder shortcuts, custom ordering, and SSH links are preserved. Unassigned chats remain unassigned and archived chats stay archived. The next Gateway launch updates references to projects created or removed in other profiles. Launching the app directly does not start the shared Bridge.

### Automatic 5-hour and weekly warm-up

In **Preferences**, enable **Automatic 5-hour and weekly warm-up** and save. This is off by default. The local service checks imported accounts, including hidden profiles, when enabled and hourly while running. Enable background operation to continue checking with the window closed.

The Gateway compares readings eight seconds apart. If either window has zero usage and its predicted reset moves with query time, the Gateway sends a temporary Codex request. Both windows and all profiles sharing the quota use the same ping. This consumes tokens. Two more readings check each reset independently.

`warmup.json` beside `library.json` stores results by quota ID without conversation content. Weekly records retain their original keys. Five-hour keys start with `5h:`. The service reserves the attempt before sending. If it cannot confirm the reset, it waits the corresponding five hours or seven days to avoid repeated charges. Disable the option and save to prevent further requests. Run `python3 -IB tests/warmup.py` for offline checks.

The Gateway checks the local model catalog for each profile. It prefers GPT-5.6 Luna, then GPT-6 Luna, with low reasoning effort. It skips profiles without a listed compatible Luna model and never retries with a higher-tier model. The `model` field records the requested model.

### Model and performance per local profile (0.25.0)

Under **Accounts and quotas**, open **Model and performance** for an imported profile. Model, effort, and speed default to **Use client setting**. Save to apply changes on the next submission through Bridge 0.25.0 or later. Choose **Use client defaults** and **Save preferences** to clear overrides. Settings apply per VibeGateway profile and live in `model-preferences.json` beside `library.json`.

The model list comes from the profile’s local catalog. With an inherited model, incompatible options are ignored. If a fixed model rejects inherited effort, the Gateway uses the last supported effort level. Unsupported inherited speed falls back to Standard. Fast can increase usage. The dashboard displays the last accepted parameters per profile during the Bridge session. The server may adjust processing later.

At each switch, the Gateway applies destination preferences to the original client request. They do not affect automatic warm-up or remote SSH profiles.

## AI providers · 0.43

This experimental integration supports local Orca and Codex Desktop chats launched through Native adapters. It uses the official Codex App Server and system Python. The [local catalog](../shared/providers.json) includes 35 configurations adapted from [FreeLLMAPI](../third_party/freellmapi/README.md), plus local Ollama, OpenAI, Gemini, DeepSeek, and Anthropic. Entries specify API addresses. Availability, pricing, and tools depend on the model. The Gateway does not query the FreeLLMAPI catalog service.

1. Keep a local Codex profile registered for the client. In Orca, use **Integrations → Orca IDE → Update integration** and restart agents after active turns finish. For Desktop, reopen through the Gateway.
2. Under **Integrations → AI providers**, add an account for a client and the exact folder it sends in `thread/start`. Register worktrees separately. Verify the address before entering a key. Remote APIs require HTTPS, the Secret Service keyring, and `/usr/bin/secret-tool` (`libsecret-tools` on Debian). Local Ollama uses `http://127.0.0.1:11434/v1` without a key.
3. Enter the ID of an installed model or one available to the account. Choose **Chat Completions** for an OpenAI-compatible API or **Responses** for a server that accepts Codex events directly. Save and use **Fetch models** to query `GET /models` and adjust the selection. Some providers omit this endpoint. The query does not test inference.
4. Use the same group and limits for credentials sharing a quota, even across clients. Local counters include inference attempts. Zero disables the corresponding limit. The per-minute limit uses a rolling 60-second window. The daily limit resets at midnight UTC. These counters do not reflect official provider balances.
5. Enable only destinations authorized to receive the entire project context. Dashboard order sets priority. Open a new persistent chat in that folder. Check the account and model under **Active agents**. To restore default routing for new chats, disable every account for that folder and client.

### Execution and limits

Each external chat has a separate profile under `$XDG_DATA_HOME/vibegateway-native/providers/homes` and a temporary adapter on `127.0.0.1` with a random port and token authentication. The adapter reads the provider key from the keyring. The default data root is `~/.local/share`. Removing an account preserves history. Existing chats retain their origin. Adding or reactivating destinations for the same folder and client can share external history with them on the next turn.

Each turn reserves an exclusive group using an interprocess file lock. If every group is busy, retry later. On HTTP 429, 500, 502, 503, or 504 before a response starts, the adapter pauses the group and tries another enabled account. It never automatically replays a partial stream. ChatGPT accounts use separate reservations and recovery. Conversations do not transfer automatically between ChatGPT and external APIs.

Chat Completions translates text, input images, and function calls. Provider-specific tools, reasoning items, and external chat forks may behave differently. Prefer Responses when the model supports it natively. This integration excludes SSH, Web, and Electron.

After a release build, run `python3 -IB tests/providers.py` and `python3 -IB tests/provider_live.py` from the repository root. The latter uses official Codex, temporary profiles, and simulated loopback APIs. To test the dashboard, run `npm run build` followed by `npx playwright test tests/providers.spec.ts`.

## Multiagent skill in Orca · 0.44.2

Installing or updating the integration through Native registers the personal skill at `~/.codex/skills/multiagent/SKILL.md` and creates a link at `~/.agents/skills/multiagent` for isolated profiles. If customized content exists, installation warns you and preserves the file.

Open a new Codex chat through the adapter, type `/multiagent`, and select **$multiagent** under **Skills**. Then enter only the arguments, such as `2 Build the API || Test the API` or `auto Build search with filters and tests`. The Gateway recognizes menu selection, slash commands, and plain text without the slash. Automatic detection of ordinary messages is optional under **Integrations → Orca IDE → Agent teams**.

## Goals with native bots · 0.46

Use the [goals CLI](../cli/README.md#goals-with-native-orca-bots) in the project folder to combine persistent bots with a Codex worker. The adapter reserves an account at the start of each turn and releases it when the turn ends. The controller monitors tests, requests corrections, and keeps local memory across rounds.

## Automatic squads in Orca · 0.45

With automatic selection enabled, try “Create an API, interface, and tests to calculate the cart total.” The adapter detects three or more areas across backend, interface, tests, review, and documentation, or four parts separated by ` || `. You can also enter `multiagent auto Create squads to review the cart`. Numeric mode keeps a single team.

Orca creates a native Run with a task per squad and subtasks per participant. The Gateway queries `task-list --ready` before assigning each task. Each lead waits for their specialists and receives their reports and working paths. Leads work in parallel when dependencies allow. The original chat consolidates results. Specialist failure blocks dependent work. Agents use Gateway-managed Codex chats without `worker-start` terminals.

Four agents plus a coordinator require five accounts. The initial squads are Delivery and Quality. Integration joins at six agents and Reliability at eight. The configured maximum is a ceiling. Scope determines the actual count. With fewer than four agents available, automatic selection keeps a single team when possible. An explicit squad request requires at least four agents. If the CLI rejects orchestration, the Gateway stops. The Run retains titles, chat IDs, and states. An abrupt interruption may leave open tasks.

## Teams in Orca · 0.44

Under **Integrations → Orca IDE**, update the integration and open a new local Codex chat with the Gateway command. Use one account for the coordinator and two to eight distinct agent accounts. The initial cap is four agents. Duplicate accounts with the same user ID count once.

| Main chat message | Behavior |
| --- | --- |
| `/multiagent 2 Create the API and tests` | Requires two free worker accounts in addition to the main account. |
| `/multiagent auto Implement sign-in, UI, tests, and review` | Selects a size based on scope, cap, and free accounts. |
| `Implement a search filter with tests` | Uses rule-based assignment when automatic mode is on. |

Omit the leading slash if the client intercepts commands. To assign roles explicitly, enter `multiagent 2 Build the search API || Test the search API`. Put spaces around `||`. With separators, numeric mode requires one part per agent. Automatic mode distributes parts among available accounts. Without separators, local rules select predefined roles by keywords and request length. Automatic handling of ordinary messages defaults to off. Questions and messages that do not start with recognized verbs follow the normal flow.

Under **Agent teams**, configure the limit, worktree creation, and final review. By default, Orca creates `codex/vg-…` branches from HEAD without copying uncommitted changes. Worktrees and branches remain available for inspection. With worktrees disabled, everyone edits the same folder. Assign separate scopes to avoid conflicts. Agents receive the original text and their role without attachments or prior coordinator history. Describe the complete goal in one text message.

The local Orca CLI must be available at `linux-orca-cli-shim/orca`. Only persistent local Codex chats qualify. External API profiles, terminals, SSH, and internal subagents are excluded. Keep external routing disabled for the team folder. The Gateway requests independent chats, checks CLI responses, and waits until all identities are reserved before assigning work. If Orca opens a terminal or fails, unused tabs and worktrees may remain. The Gateway does not automatically retry opening them.

Reservations are exclusive among chats managed by the local adapter. Other programs can still consume the same accounts’ quota. An exhausted account waits for its own reset. The coordinator receives the last 6,000 characters of each report, status, folder, and session. With review enabled, it is instructed to integrate compatible changes and run tests without automatic push or merge. Otherwise, it only summarizes. Inspect partial changes if an agent fails.

The coordinator holds reservations through the final summary. Interrupt the main chat to cancel the group. If the coordinator crashes, participants detect the released lock and try to stop their turns. Restarting Orca does not automatically recreate a team. Private temporary files in `orca/teams` may contain prompts and results after a crash. **Active agents** distinguishes the coordinator from numbered agents.

Run `python3 -IB tests/orca_team.py` from the repository root. The isolated test simulates the CLI and model server using independent processes, real locks, and temporary Git worktrees.

## Integrations and active agents · 0.40

Under **Integrations**, connect Codex Desktop and configure Orca. Orca manages agents, worktrees, and code review. The Gateway selects accounts, applies model preferences, and handles quota switching. Worktrees and execution records from earlier versions remain on disk.

**Active agents** shows the client, account, reported model, and short session ID during a turn. Quota checks and idle chats do not count as active agents. Local processes publish metadata in private files with process locks. The dashboard ignores records left by terminated processes. These records exclude prompts, responses, and credentials.

For monitoring on older installations, update the Orca integration and open new chats. Launch Desktop through the updated Bridge next time.

### Installation

Under **Integrations → Orca IDE → Configure integration**, click **Install integration**. You can also use `vibegateway --install-orca` with the Native executable. The installed adapter remains available after closing the AppImage. Choose **Update integration** for an existing installation.

1. In Orca, open **Settings → Agents → Codex → Command**. Save the previous value and paste the absolute path shown by VibeGateway. The default location is `~/.local/share/vibegateway-native/orca/vibegateway-orca`.
2. Choose **Chat** or **Terminal** for local Codex agents. Interactive terminals launched through this command use a private Unix socket. The official CLI must support `--remote unix://PATH`. To reconnect a terminal started before installation, exit its idle CLI and run `~/.local/share/vibegateway-native/orca/vibegateway-orca resume <thread-id>` in the same tab. Leave active tasks running until they finish.
3. Track reservations under **Integrations → Orca IDE**. The count includes active quota checks and the brief first-turn reservation. To disconnect, finish tasks and restore the previous command in Orca.

The adapter uses official Codex at `/usr/lib/chatgpt/resources/codex`. Each profile process retains Orca’s startup arguments. Auxiliary CLI calls go to the official binary. The adapter uses registered local profiles without replacing the global executable, changing the Desktop account, or opening a network port for the standard Codex flow. Other clients still share the same accounts and quotas. Histories stay in the profiles used and may appear in the shared library. Native Orca chats resume only IDs registered by the adapter. Terminal sessions also support existing CLI history from imported profiles. A private map in `vibegateway-native/orca/threads` associates each conversation with its current profile.

New chats follow project priority, including Git worktrees linked to the main repository. An exclusive quota reservation prevents two adapter agents from selecting the same balance. Exhausted windows with future resets are skipped. Others require confirmed quota. A reservation ends when the turn completes, after 15 seconds waiting for the first submission, or when the process exits. If no quota is free, retry when one becomes available.

Terminal submissions recheck the project order under Accounts and quotas, falling back to global priority. Native chat submissions prefer the account holding the history. On exhaustion, the adapter tries a free account with quota and compatible history. If quota runs out mid-response and no account can take over, the dashboard shows a waiting state. The next check occurs after 15 seconds. The interval doubles up to two minutes. Any free account with confirmed quota can resume the task, including the original account.

VibeGateway saves local waiting records in private files under `vibegateway-native/orca/waiting` in the data directory. A record includes identifiers and continuation instructions that may contain the last 4,096 response characters. Confirmation of a new turn or cancellation removes it.

For local terminals on Linux with systemd, the installed adapter enables the user path unit `vibegateway-orca-recovery.path` on the first quota wait. If the terminal process exits, the service checks the saved thread and last turn before resuming in the background, including at the next user login. It does not reopen the window or approve interactive requests. Use the adapter's `resume <thread-id>` to view the result. A newer turn invalidates a pending continuation. To disable background recovery, run `systemctl --user disable --now vibegateway-orca-recovery.path` and stop `vibegateway-orca-recovery.service`. A new quota wait enables the watcher again.

For native chats, when Orca reopens, an agent still running in the background resumes account checks. If the process ended, the integration recognizes Orca’s resume request. Keep an updated VibeGateway running in the tray to recover chats that Orca marked interrupted without resuming. After 15 seconds, the monitor may request continuation in the same chat through the local Orca CLI. History may show an interruption notice and a new message.

Execution resumes only after quota and history compatibility are confirmed. Recovery depends on Orca restart events and interruption messages tested with version 1.4.327. It excludes removed, temporary, and manually interrupted chats. To cancel, interrupt the turn in Orca. A replenished account does not displace an agent already back at work. Check external tool effects after an interruption. Generic failures do not trigger retries. Temporary conversations without persistent history cannot transfer context.

Run `python3 -IB tests/orca.py` to verify the integration. The optional `VG_ORCA_LIVE=1 python3 -IB tests/orca_live.py` uses the release build and opens two temporary read-only conversations on real accounts without submitting turns.

## Per-folder orchestration · 0.47

Under **Integrations → Orca IDE → Orchestration**, select the project, save the strategy and acceptance command, and preview the request before submitting it in Orca. The panel shows teams, activity by abbreviated account, limits, and results for each stage. The CLI uses the same controller. See [configuration, examples, and limits](../cli/README.md#project-orchestration--native-047-and-cli-03).
