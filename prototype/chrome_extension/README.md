# Imperium Companion — navigation-only Chrome extension (UNINSTALLED review package)

**Status:** reviewable source only. Nothing here has been loaded into Chrome, registered as a native host, paired or tested in a real browser. It does not read pages, take screenshots, access accounts or act on any site.

## What it does

- `manifest.json`: Manifest V3. It requests **only** `nativeMessaging`, has a toolbar action, and uses a module service worker (`worker.mjs`). It has no `tabs`, `scripting` or host permissions, no content scripts, no externally connectable pages and no web-accessible resources.
- `worker.mjs`: on a toolbar **click** it calls `chrome.runtime.connectNative("com.imperium.companion")`.
  - Clicking again disconnects.
  - There is no connect on install or startup, and no automatic retry or reconnect.
  - While connected and ready it polls the host about once per second (one timer at most).
- `controller.mjs` (accepted, unchanged) strictly validates every host message. Only a host `navigate` reply carrying the fixed URL `https://www.doordash.com/` calls `chrome.tabs.create({url, active: true})`. Basic tab creation does not need the `tabs` permission, per Chrome's Tabs documentation.
- The tab result sent back is the extension's own report. The host receipt is a claim. **Neither proves the page loaded.**
- Badges: blank = off, `…` = connecting, `ON` = connected, `SET` = disconnected before hello (typically no registered host), `ERR` = error. The worker logs/stores no payloads, URLs or diagnostics; the controller retains a bounded in-memory record of fixed public navigation operations.

## What is NOT implemented (required before any real use)

1. **A registered native host executable.** Primary now has an unregistered Python runner and ephemeral paired Unix-socket service accepted locally, but the new candidate native_setup generator stages fixed isolated launchers/config/startup for review; none is registered with Chrome. No registered host named `com.imperium.companion` exists. `tests/browser_bridge_wire_fixture.py` is a disposable test fixture that queues a navigation on every hello, and **must never be installed or registered as the host**.
2. **A native messaging host manifest.** It would need the exact extension id in `allowed_origins` (no wildcards). The candidate generator writes an uninstalled exact-origin manifest and a bundle-specific fresh public development key. This source manifest has no key; load only the reviewed generated bundle after approval.
3. **Pairing and an authenticated broker.** A private ephemeral Unix transport with an internal token is accepted locally. Optional create_server(native_service=...) now wires explicit chat prepare/launch/status/cancel to this bridge; authenticated loopback HTTP and simulated extension receipts are tested. The normal CLI still creates no NativeService, and explicit native_web startup/private rotating configuration now exists for review; actual installation and first-run consent remain pending. It is not containment against other code running as the same user. Only explicit host-side chat launch commits queue commands. Queued requests expire after five seconds, even if the UI disappears; dispatched outcomes can remain unknown.
4. **A real Chrome check.** That includes MV3 service-worker lifetime, `.mjs` module loading for the worker, the actual `chrome.tabs.create` result shape, badge rendering and onDisconnect timing.

## Tests (simulated only)

These need only the Node already installed on this machine; nothing is installed. From `prototype/`:

```bash
/opt/homebrew/bin/node --test chrome_extension/test_worker.mjs
```

The tests use fake `chrome` events, ports, tabs and timers. They cover:
- no connection without a click, and one listener;
- one bounded poll timer;
- no tab without a solicited host `navigate`;
- disconnect cancelling timers and ignoring late messages;
- a late tab completion after disconnect staying `outcome-unknown`;
- no retry after failure;
- manual reconnect still refusing a replayed id;
- the manifest permission set.

They are **not** evidence about Chrome.

## If a human later chooses to try it

This is not authorized by this task. It would take three human steps:
1. Review these files.
2. In Chrome, open `chrome://extensions`, enable Developer mode, and choose "Load unpacked" for this directory.
3. Separately review and register a real host manifest for the resulting extension id.

Until step 3 exists, clicking the action should only show `SET`.
