# Security and privacy

## Before connecting

- **Web** — Other local processes can access the port on `127.0.0.1`. The server does not authenticate operating system users. Never expose it through a tunnel, proxy, or port forwarding.
- **Web and Electron** — Check the project and `CODEX_HOME` before connecting. Read-only mode can still allow access to files outside the project. Review the profile’s extensions and MCP servers.
- **Native** — Use only accounts and SSH hosts you have permission to access. Review the [SSH setup](native/README.md#ssh-servers-on-linux) before syncing. Removing a profile from the dashboard leaves its local files and login intact.
- **External providers in Native** — Verify the domain before entering a key. Any provider enabled for the same folder and client may receive history, instructions, code, and tool results, including after an error or quota switch. Use services authorized to handle that data. Check pricing and retention policies. Keep the authenticated loopback adapter off the network. Protect the keyring, configuration files, and local histories.

Codex can access the network and consume quota. After an interruption, check which actions completed before repeating them. Orca may resume tasks automatically when quota becomes available.

Goal acceptance commands run locally with your user permissions. Review them before starting a goal. Keep secrets out of arguments, output, and reports shared with participants.

## Sensitive data

Protect your Codex directory and Native data in `$XDG_DATA_HOME/vibegateway-native` (default `~/.local/share/vibegateway-native`). Orca waiting records can contain part of the last response. Never publish profile directories, authentication files, login callback URLs, SSH keys, conversations, or raw logs.

## Reporting a problem

Use the repository’s private security reporting channel if available, or contact the maintainers privately. Include the edition, version, operating system, impact, and minimal reproduction steps using fictional data. If no private channel is listed, request a contact without disclosing vulnerability details publicly.
