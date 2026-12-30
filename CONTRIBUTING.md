# Contributing

Start with the [code map](README.md#development). Identify the affected edition and explain how to reproduce the issue. For visual changes, include screenshots with simulated data.

## Setup and checks

Use Node.js 22.13 or later and npm. Run these commands from the repository root. The Electron build also checks types and builds the dashboard in `dist/`.

```sh
npm ci
npm run build:desktop
npm test
```

Run `npm run test:cli` to test the installed Codex CLI against a simulated model on loopback using a temporary directory. Run `npm run test:terminal` for the VibeGateway terminal interface.

Run `npm run test:transfer` with a Codex CLI that supports `thread/revert` to check history across three temporary profiles. The test uses a simulated model and verifies turn IDs, prompts, and replies after switching and reverting. Run `python3 -IB tests/desktop_library.py` for quota routing and conflicting history checks.

### User interface

After building, install Chromium for Playwright and start the server. Draft tests also require Python 3.

```sh
npx playwright install chromium
npm start
```

Run `npm run test:ui` in another terminal. To use a different port, start with `PORT=4174 npm start` and run `VG_TEST_URL=http://127.0.0.1:4174 npm run test:ui`.

Use the fixtures in `tests/ui.spec.ts` as the basis for README screenshots. Set the interface and sample text to English and check for private data before updating `repo-assets/`.

### Desktop and Native

| Command | What it checks |
| --- | --- |
| `npm run test:desktop` | Electron window with a temporary profile after the desktop build |
| `cargo test --release --locked --manifest-path native/Cargo.toml` | Rust tests after `npm run build` generates `dist/` |
| `npm run test:native` | Window and tray behavior in a compatible Linux desktop session |
| `npm run test:bridge` | Conversation resumption through the Bridge with a simulated model |

See the [Native guide](native/README.md#development) for dependencies and packaging. Some `*_live.py` tests access real profiles and consume quota. Read each test’s requirements before running it.

## Organizing changes

- Keep functional changes, refactoring, and documentation in independently reviewable commits.
- When changing shared translations, check the dashboard and tray in English, Portuguese, and Spanish.
- For a release, update the relevant edition’s manifest, lockfile, and [changelog](CHANGELOG.md). Keep generated packages in `release/` out of Git.
- Describe the checks you ran and follow the [security guidance](SECURITY.md).
