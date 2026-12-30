[← VibeGateway](../README.md)

# Web and Electron

![Dashboard showing activity, usage, and sample conversations](../repo-assets/web.png)

## Electron desktop

On Linux x64, run the AppImage or install the Debian package. Select **Connection → Choose folder**, pick a trusted project, and click **Connect local Codex**. The app starts disconnected. Chat requires the Codex CLI on your PATH or in `~/.local/bin` and a ChatGPT login. The main process communicates with the renderer over IPC without starting an HTTP server. The renderer uses context isolation, sandboxing, and a restricted command bridge.

In **Preferences**, choose the theme, alert threshold, notifications, and what happens when you close the window. Packaged builds support optional startup at login. Keep the AppImage at a fixed path if you enable it. The tray menu shows usage and lets you reopen the window or quit. Linux uses `gdbus` and StatusNotifierWatcher to detect the tray. Without a compatible tray, closing the window quits the app.

To save memory, the app releases the window when closed and recreates it when reopened. The service keeps monitoring the connected account. If a draft, submission, or load is in progress, the app hides the window instead. To release all app memory, choose **Quit VibeGateway** in the tray or disable **Keep running in the background**. Allow active tasks to finish before exiting.

### Desktop development

Run `npm ci` from the repository root, then `npm run desktop`. Use `npm run package` to package for the current platform. On Linux, FPM’s Ruby runtime may require `libxcrypt-compat` to build Debian packages. The configured targets are AppImage and deb on Linux, NSIS on Windows, and DMG on macOS. Only the Linux x64 packages have been built locally.

After `npm run build:desktop`, run `npm run test:desktop` to check the window with a temporary profile. Adding `VIBE_CHECK_LOCAL=1` also queries the real account without sending messages. On Linux, `npm run test:memory` measures proportional set size (PSS) through `/proc`. It sums the disconnected app’s processes after three seconds in each state. Results depend on the environment.

## Standalone web server

Use Node.js 22.13 or later and npm. For real account data, install the official Codex CLI and sign in with ChatGPT. The tested CLI version was 0.174.0.

Run the following from the repository root.

```sh
npm ci
npm run build
npm start
```

Open the [local dashboard](http://127.0.0.1:4173). It stays empty until you select **Connection → Connect local Codex** to use the CLI login. Connecting queries account data. Sending messages can consume quota.

The server uses the current directory by default. Set an absolute project path before starting to select another folder.

```sh
VIBE_PROJECT=/path/to/project PORT=4173 npm start
```

The process inherits `CODEX_HOME` from the shell. Check the profile with `codex login status`. To switch profiles, finish active tasks, press **Ctrl+C**, and restart with the new environment. Disconnecting stops the local chat process.

## Conversations and usage

- **Overview** counts sessions by local creation date across the project’s 100 most recent sessions. Bars show usage. While visible, the dashboard refreshes the list every 30 seconds and caches limits for one minute.
- **Conversations** supports **Ctrl+K** or **Cmd+K** search, status filters, and opening chats. History shows text messages and notices in pages of 20 turns. It omits the full tool log.
- **New conversation** opens the composer when local Codex is connected. Codex stores the history and keeps the same ID when you resume. **Enter** sends and **Shift+Enter** adds a line break. The dashboard polls partial responses every second. The square button requests cancellation of a Gateway turn.
- **Preferences** stores list density and the usage alert in the browser. If you hit a limit, wait for the reset and check the previous result before continuing. Web and Electron do not automatically resend messages, even after a timeout.

## Web server security and scope

Use a trusted personal machine. The service listens only on `127.0.0.1` and checks the Host, origin, and browser headers. Other local processes can access the API because the service does not authenticate operating system users. Never expose the port through a proxy or tunnel.

The dashboard leaves `auth.json` and history storage to Codex App Server. The Gateway requests a read-only sandbox, no network for commands, and no interactive approvals. Files outside the project may still be readable. Review extensions, MCP servers, and profile permissions. Codex itself may use the network to query the account and model.

Project and account filters limit the list. Avoid controlling one conversation from several clients at once. The web server does not rotate accounts, move chats between identities, provide remote access, or replace the Desktop server.

## Verification

```sh
npm test
npm run test:cli
npx playwright install chromium
npm run test:ui
```

The CLI test uses a temporary directory and a local simulated response server. Start the dashboard on port 4173 before running the UI tests. Set `CHROMIUM=/path/to/chromium` to choose a browser. The failed-send test intercepts the API in the browser. These checks do not require sending messages from a real account.
