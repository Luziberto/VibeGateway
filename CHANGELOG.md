# Changelog by edition

Each edition has its own version number. The Native 0.43.0 through 0.46.0 notes describe milestones included in the 0.47.0 source snapshot. Build artifacts in `release/` stay out of Git.

## Native 0.48.4

- When a destination has incompatible conversation history, the Bridge leaves both copies intact and tries the next eligible profile. This also applies to transfers between separate SSH profile histories.
- If no profile matches, the Bridge attempts to reopen the original conversation. An unconfirmed resume stops the transfer to avoid duplicate submissions.

## Native 0.48.3

- Mix ordered preferred accounts with automatic routing. Automatic accounts with the most weekly quota remaining go first. Ties favor the least recently used account in the running Bridge.
- Existing orders stay preferred. To start balancing, choose **Accounts and quotas → Reorder profiles → Set all to automatic**, save, then mark any preferred accounts. See [profile priority](native/README.md#profile-priority).
- Desktop and managed SSH can resume quota-interrupted turns from saved history. Managed SSH verifies the resolved tunnel destination.
- Optional quota warm-up now covers the five-hour and weekly windows. Orca workers use each account’s model and effort settings.

## Native 0.48.2

- Resume local Orca terminal tasks after all profiles run out of quota, even if the terminal exits. On Linux with systemd, pending tasks can resume in the background at the next user login.
- The recovery service checks the original thread and interrupted turn before continuing. It leaves newer conversations alone and does not grant interactive approvals.
- Update the Orca adapter under **Integrations**. The first quota wait enables the user service. See [recovery and cancellation](native/README.md#integrations-and-active-agents--040).

## Native 0.48.1

- Local Codex terminals launched through the Orca adapter now check Accounts and quotas on every submission. Project priorities take precedence over the global order.
- Resume existing CLI conversations from imported profiles with the same thread ID. The terminal connects to the adapter over a private Unix socket.
- Recognize depleted workspace owner credits during account switching. Update the installed Orca adapter to enable terminal support.

## Native 0.48.0

- Manage Debian SSH chats in the main Codex window. The separate SSH servers page has been removed. Saved links to it now open Integrations.
- SSH uses the same default and per-project profile priorities as Accounts and quotas. The Bridge preserves the original remote chat history and handles exhausted workspace credits.
- On a trusted, configured Debian connection, the Gateway installs or updates the official Codex CLI without sudo. It verifies package integrity and tests the App Server before switching versions. Authentication uses temporary tokens from local profiles.
- See [SSH setup and upgrade notes](native/README.md#ssh-servers-on-linux) for prerequisites and first-connection behavior.

## Native 0.47.1

- Fixed profile switching after Codex reverts a turn. The Gateway reconstructs the retained history and adds the replacement turns without restoring discarded messages.
- Returning to a profile now uses its existing conversation path. The Gateway verifies that the saved history matches the start of the incoming conversation before extending it. Missing, ambiguous, or conflicting history stops the transfer.
- Rebuild and restart the Bridge after active turns finish. Update the Orca integration to use the new adapter for new chats.

## Native 0.47.0

- The [per-folder orchestration panel](native/README.md#per-folder-orchestration--047) lets you configure a strategy, preview task assignments, and inspect team activity, memory, and history.
- A regular Orca message can start a continuing goal. The controller queues goals by project, limits cycles, and selects available accounts for each turn.
- To use the new commands, finish active turns, update the integration in the dashboard, and open new chats.

## Native 0.46.0

- Persistent goals combine Orca bots with a coding agent. The controller reserves accounts per turn, runs the acceptance command, and requests a review.
- Round, turn, and time limits restrict new submissions. Interrupted goals can be recovered.

## Native 0.45.2

- The adapter checks the Orca Run and task states before the final summary. The coordinator receives the results without the Run ID and verifies deliverables in the worktrees.

## Native 0.45.1

- The Quality lead can create and edit tests when the request assigns that work. Review-only requests still allow analysis only.

## Native 0.45.0

- Automatic squads use parent tasks, dependencies, and statuses in a native Orca Run. Specialists, leads, and the coordinator keep separate account reservations through the final summary.
- A numeric agent count still creates one team. Automatic selection respects the configured cap and the number of distinct accounts available.

## Native 0.44.2

- Installing or updating the Orca integration from Native also registers the `multiagent` skill.
- The adapter recognizes selection from the Skills menu in both manual and automatic modes.

## Native 0.44.1

- Provider buttons fit their labels. The form switches between one and two columns as space permits.

## Native 0.44.0

- Start a team of Codex chats in Orca manually, let the adapter choose team size, or opt into automatic detection of implementation requests.
- Each participant reserves a distinct identity through review and waits for that account’s quota to reset if needed.
- Configure agent limits, worktrees, and review under **Integrations → Orca IDE**.

## Native 0.43.0

- New local Orca and Codex Desktop chats can use optional AI providers. Native bundles a provider catalog and stores keys in Secret Service.
- Quota groups support reservations, local limits, and account switching before a response starts.
- External chats keep separate histories. The active agents panel shows the account and model.

## Native 0.42.0

[Rust manifest](native/Cargo.toml) · [Linux guide](native/README.md)

- Linux dashboard with a system tray service, a separate window, and quota monitoring.
- Profile registration, per-project priorities, and Codex Desktop integration through the Bridge.
- SSH servers, active agents, and recovery for Orca tasks waiting for quota.

## CLI 0.3.2

- The bundled Orca adapter skips profiles with incompatible history during account switching and preserves both copies. [Update the adapter](cli/README.md#orca) to enable the fix.

## CLI 0.3.1

- Update the bundled Orca adapter to honor preferred profiles and balance automatic profiles by weekly quota in local terminals.
- Orca workers use the model and effort configured for each account. Legacy project overrides are ignored. [Update the adapter](cli/README.md#orca) after installing the package.

## CLI 0.3.0

- `goals configure` saves the current folder’s strategy. `goals preview` shows whether a request will use an individual chat, parallel workers, squads, or bots.
- `goals dashboard` shows project activity. `goals offer` proposes a bot. `goals reset` removes the configuration and keeps the history.
- The new commands require the Native 0.47.0 adapter. Run `vibegateway-cli orca install` from the 0.3.0 package to update it.

## CLI 0.2.0

- Use [`goals`](cli/README.md#goals-with-native-orca-bots) to start, list, pause, guide, and resume goals. Run `goals status ID` to inspect results and history.
- Requires the Orca adapter from Native 0.46.0 or later.

## CLI 0.1.0

[Terminal guide](cli/README.md)

- Interactive menu with isolated profiles, browser or device-code sign-in, and remaining quota bars.
- Orca adapter installation, reservation tracking, and active agent monitoring.
- Direct commands and JSON output for queries.

## Web and Electron 0.1.0

[npm manifest](package.json) · [Web and Electron guide](docs/web-desktop.md)

- Vue dashboard with daily activity, usage by quota window, and conversation search.
- Node.js service with a local connection to Codex App Server.
- Browser access over loopback and an Electron app with IPC and system tray support.
