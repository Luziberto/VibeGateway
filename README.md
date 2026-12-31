<p align="center">
  <img src="desktop/icon.png" width="80" alt="">
</p>

<h1 align="center">VibeGateway</h1>

<p align="center">
  Track Codex usage, find conversations, and choose which profiles handle each project.
</p>

<p align="center">
  <a href="https://github.com/Luziberto/VibeGateway/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Luziberto/VibeGateway/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/Luziberto/VibeGateway/releases"><img alt="GitHub releases" src="https://img.shields.io/github/v/release/Luziberto/VibeGateway?label=Latest"></a>
  <a href="native/README.md"><img alt="Native for Linux" src="https://img.shields.io/badge/Native-Linux-6941ed"></a>
  <a href="cli/README.md"><img alt="Interactive CLI" src="https://img.shields.io/badge/CLI-Interactive-087c91"></a>
  <a href="docs/web-desktop.md"><img alt="Web and Electron" src="https://img.shields.io/badge/UI-Web%20%2B%20Electron-16775c"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/License-MIT-48556a"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#editions">Editions</a> ·
  <a href="#orca-orchestration">Orca</a> ·
  <a href="#how-it-works">Architecture</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

![Web dashboard showing daily activity, Codex usage limits, and recent conversations](repo-assets/web.png)

*All screenshots use fictional accounts and sample conversations.*

## Quick start

### Web dashboard

Install Node.js 22.13 or later and npm. From the repository root, run

```sh
npm ci
npm run dev
```

Open [127.0.0.1:4173](http://127.0.0.1:4173). The dashboard starts disconnected. To use your account, install the Codex CLI and follow these steps.

1. Run `codex login status`. If you need to sign in, run `codex login`.
2. In the dashboard, select **Connection → Connect local Codex**.
3. Press **Ctrl+K** or **Cmd+K** to find a conversation in the current project.

Sending messages can consume quota. Press **Ctrl+C** in the terminal to stop the server.

### Linux terminal

Run `./cli/vibegateway-cli` with Python 3.11 or later and curses. Use the arrow keys and Enter to sign in, check remaining quota, select a profile, or monitor Orca agents. The [interactive CLI guide](cli/README.md) covers direct commands and JSON output.

## Editions

| What you want to do | Edition | Run from the repository root |
| --- | --- | --- |
| Manage accounts and monitor agents in a terminal | [Linux CLI 0.3.0](cli/README.md) | `./cli/vibegateway-cli` |
| Review usage and chat in a browser | [Web 0.1.0](docs/web-desktop.md#standalone-web-server) | `npm run dev` |
| Choose a project folder and track usage from the system tray | [Electron 0.1.0](docs/web-desktop.md#electron-desktop) | `npm run desktop` |
| Set profile priorities per project and connect Codex Desktop, SSH, and Orca | [Linux Native 0.48.2](native/README.md#getting-started) | `npm run native` |

Run `npm ci` before starting any graphical edition from source. Native also requires Rust 1.92 or later, Cargo, a C compiler, pkg-config, and the GTK 3 and WebKitGTK 4.1 development libraries. See the [build and packaging guide](native/README.md#development).

### Profiles and quotas on Linux

![Native dashboard showing profile priority and remaining five-hour and weekly quotas](repo-assets/accounts-dark.png)

Open **Accounts and quotas** to add an account or sync existing profiles. Select **Reorder profiles** to set the priority for a project. The **Client** label identifies the profile signed in to the Desktop window. The **Server** label identifies the profile handling a response. These can be different accounts.

- [Register isolated profiles](native/README.md#registering-isolated-profiles)
- [Set profile priority](native/README.md#profile-priority)
- [Create an Orca team with one prompt](native/README.md#teams-in-orca--044)
- [Configure SSH servers](native/README.md#ssh-servers-on-linux)

<details>
<summary>View active agents and integrations in Native</summary>

![Integrations showing two active agents, Codex Desktop, Orca, and AI provider settings](repo-assets/integrations.png)

</details>

## Orca orchestration

Open **Integrations → Orca IDE → Orchestration**, select a project folder, and preview how Orca will handle a request. You can keep the task in one chat, split it among agents, or run a continuing goal with tests and review.

For CLI 0.3.0, [install or update the Orca adapter](cli/README.md#orca) to the version bundled with Native 0.48.2. With `vibegateway-cli` on your PATH, run these commands in the project folder.

```sh
vibegateway-cli goals preview 'Implement the API, user interface, and tests'
vibegateway-cli goals dashboard
```

The preview uses the folder’s settings without starting agents. Before starting a goal, review the [acceptance command and execution limits](cli/README.md#goals-with-native-orca-bots). The command runs locally with your user permissions.

## How it works

The CLI uses Native’s profile library and calls Codex directly. The three graphical editions share a Vue dashboard and communicate with their local services as shown below.

```mermaid
flowchart LR
  Web[Browser] -->|Local HTTP| Node[Node.js service]
  Electron[Electron] -->|IPC| Node
  Native[Wry window] --> Rust[Rust service]
  Node -->|JSON-RPC over stdio| Codex[Codex App Server]
  Rust -->|JSON-RPC over stdio| Codex
```

Keep the web server bound to loopback. Other local processes can access its API. Native chats with [external providers](native/README.md#ai-providers--043) use a temporary authenticated loopback port. Enabled providers may receive conversation history, code, and tool results. Use trusted projects and review the [security guidance](SECURITY.md).

## Development

| Directory | Contents |
| --- | --- |
| [cli/](cli/) | Interactive terminal, JSON queries, and Orca adapter installation |
| [client/](client/) | Vue dashboard, components, and styles |
| [shared/](shared/) | TypeScript types, translations, and provider catalog |
| [server/](server/) | HTTP server, conversation service, and JSON-RPC client |
| [desktop/](desktop/) | Electron main process, IPC bridge, and icons |
| [native/](native/) | Linux service, Wry window, Bridge, and Orca adapter |
| [third_party/](third_party/freellmapi/README.md) | Source and license for the catalog adapted from FreeLLMAPI |
| [tests/](tests/) | Gateway, interface, and integration tests |

See the [contributing guide](CONTRIBUTING.md) for setup and testing instructions and the [changelog](CHANGELOG.md) for release notes by edition.

Released under the [MIT License](LICENSE).
