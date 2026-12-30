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

### Optional code navigation

With Graphify on PATH (tested with 0.9.130), run `npm run -s graph:watch` from the root for automatic indexing, or `npm run -s graph:update` for a single refresh. The watcher indexes on startup and after 3 seconds without edits. It reuses the local Git-ignored cache without an LLM. Restart it after changing `.graphifyignore`. If the Linux user service `graphify-vibegateway` is active, it already runs the watcher.

Agents follow the root `AGENTS.md` across roles and profiles. In a fresh writable checkout, the first structural lookup builds its own missing index under a lock (Linux `flock`). Concurrent agents share the result. For read-only checkouts without an index, use targeted source searches.

Try `npm run -s graph -- callers add_account`. For more context, `npm run -s graph -- query add_account` defaults to one hop and about 500 tokens. Increase `--depth` or `--budget` only when needed. Confirm results in source, especially for dynamic calls.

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

## GitHub Actions and releases

[CI](https://github.com/Luziberto/VibeGateway/actions/workflows/ci.yml) runs on pushes and pull requests to `main`. It builds the dashboard and Electron entry points, runs Chromium tests against a temporary local server, checks the terminal and history transfer logic, and runs the Rust tests on Ubuntu 24.04. Tests that require a signed-in account or an interactive desktop remain local.

For a packaging rehearsal, choose **Actions → CI → Run workflow**. Download each Linux x86-64 artifact from the run summary within seven days. This builds all editions without creating tags or publishing a release. Check the English notes and run `sha256sum -c SHA256SUMS` inside each extracted `assets` directory. After downloading an AppImage from a workflow artifact, restore its executable bit with `chmod +x`.

### Publish one edition

1. Update the version, corresponding lockfile where applicable, and one English section in [CHANGELOG.md](CHANGELOG.md). Use a heading such as `## Native 1.2.3`. Commit the changes and wait for CI to pass on `main`.
2. From the reviewed commit, run `python3 .github/scripts/release.py native` with Python 3.11 or later. Substitute the edition key from the table below. Confirm the printed tag is new.
3. Create the tag with `git tag TAG` and push only that tag with `git push origin refs/tags/TAG`, replacing `TAG` in both commands. This publishes a public release after all checks pass.

| Edition key | Version source | Tag format | Linux downloads |
| --- | --- | --- | --- |
| `native` | `native/Cargo.toml` | `native-vX.Y.Z` | AppImage, deb, tar.gz |
| `cli` | `cli/vibegateway-cli --version` | `cli-vX.Y.Z` | tar.gz with the Orca adapter |
| `web-desktop` | `package.json` | `web-desktop-vX.Y.Z` | Electron AppImage and deb, source archive for Web |

[Release](https://github.com/Luziberto/VibeGateway/actions/workflows/release.yml) rejects mismatched versions and missing or duplicate changelog sections. It repeats CI at the tag, packages only that edition, then verifies the checksums in a separate job. Only this last job has write permission. It uses the built-in GitHub token to create a new release. Native releases receive the **Latest** label. Existing releases and historical `native-binary-*` tags are left alone.
