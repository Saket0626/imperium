// MV3 service-worker adapter for the navigation-only controller. Uninstalled.
// Connects ONLY on an action click; a second click disconnects. No automatic
// connect, retry or reconnect. One bounded poll timer while the controller is
// ready. Opens only the fixed URL the accepted controller validates, and never
// reads pages or logs payloads.
import { createController, URL } from './controller.mjs';

export const HOST = 'com.imperium.companion';
export const POLL_MS = 1000;
const BADGES = { off: '', connecting: '…', ready: 'ON', setup: 'SET', error: 'ERR' };

export function createWorker({ chrome, schedule, cancel }) {
  if (!chrome || typeof schedule !== 'function' || typeof cancel !== 'function') {
    throw new TypeError('worker-dependencies');
  }
  let installed = false;
  let link = null;          // { port, timer, everReady } for the current connection only
  let badge = 'off';

  const setBadge = (name) => {
    badge = name;
    try {
      Promise.resolve(chrome.action.setBadgeText({ text: BADGES[name] })).catch(() => {});
    } catch { /* badge is cosmetic */ }
  };

  const controller = createController({
    send(message) {
      if (link === null) throw new Error('no-connection');
      link.port.postMessage(message);
    },
    createTab(args) {
      // The controller already validated the host command; repeat the fixed shape.
      if (link === null || args.url !== URL || args.active !== true) throw new Error('refused');
      return chrome.tabs.create({ url: URL, active: true });
    },
    report() {
      // A controller halt (bad tab report, failed send) ends this connection.
      if (link !== null && controller.status().state === 'stopped') queueTeardown();
    },
  });

  let teardownQueued = false;
  function queueTeardown() {
    // Defer out of the controller callback; never re-enter it from report().
    if (teardownQueued) return;
    teardownQueued = true;
    const current = link;
    Promise.resolve().then(() => { teardownQueued = false; if (link === current) teardown('error'); });
  }

  function teardown(reason) {
    if (link === null) return;
    const current = link;
    link = null;
    if (current.timer !== null) { cancel(current.timer); current.timer = null; }
    controller.stop();
    try { current.port.disconnect(); } catch { /* already gone */ }
    setBadge(reason === 'stopped' ? 'off' : (reason === 'disconnected' && !current.everReady) ? 'setup' : 'error');
  }

  function schedulePoll(current) {
    if (link !== current || current.timer !== null || controller.status().state !== 'ready') return;
    current.timer = schedule(() => {
      current.timer = null;
      if (link !== current || controller.status().state !== 'ready') return;
      if (!controller.poll().ok && link === current) teardown('error');
    }, POLL_MS);
  }

  function connect() {
    let port;
    try {
      port = chrome.runtime.connectNative(HOST);
    } catch {
      setBadge('error');
      return;
    }
    const current = { port, timer: null, everReady: false };
    link = current;
    port.onMessage.addListener((message) => {
      if (link !== current) return;                       // late message from an old port
      if (!controller.receive(message).ok) { if (link === current) teardown('error'); return; }
      if (link !== current) return;
      if (controller.status().state === 'ready') {
        if (!current.everReady) { current.everReady = true; setBadge('ready'); }
        schedulePoll(current);
      }
    });
    port.onDisconnect.addListener(() => {
      void chrome.runtime.lastError;                      // read to clear; never logged
      if (link === current) teardown('disconnected');
    });
    setBadge('connecting');
    if (!controller.start().ok && link === current) teardown('error');
  }

  return {
    install() {
      if (installed) throw new Error('worker-installed');
      installed = true;
      chrome.action.onClicked.addListener(() => {
        if (link !== null) teardown('stopped');
        else connect();
      });
    },
    status() {
      return { connected: link !== null, timer: link !== null && link.timer !== null,
               badge, controller: controller.status() };
    },
  };
}

// Real MV3 entry: listeners must be registered synchronously at top level.
// Under Node tests there is no `chrome` global, so nothing is installed.
const ambient = typeof chrome === 'undefined' ? undefined : chrome;
if (ambient && ambient.action && ambient.runtime && typeof ambient.runtime.connectNative === 'function') {
  createWorker({ chrome: ambient, schedule: (fn, ms) => setTimeout(fn, ms), cancel: (handle) => clearTimeout(handle) }).install();
}
