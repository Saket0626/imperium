"""Node DOM doubles for send startup, Clear, and Stop. No browser, model, or server."""
import json
from pathlib import Path
import subprocess
import unittest


_DRIVER = r"""
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync(process.argv[1], "utf8");
class El {
  constructor() {
    this.children = [];
    this.value = "";
    this.disabled = false;
    this._text = "";
    this.className = "";
  }
  set textContent(value) { this._text = String(value); this.children = []; }
  get textContent() { return this._text + this.children.map((item) => item.textContent || "").join(" "); }
  append(...items) { for (const item of items) { item.parent = this; this.children.push(item); } }
  replaceChildren(...items) { this.children = []; this._text = ""; this.append(...items); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter((item) => item !== this); }
  getAttribute() { return null; }
  setAttribute() {}
  removeAttribute() {}
  addEventListener() {}
}
const state = (name) => ({state: name, provider_key_required: false, model: "synthetic", destination: "loopback", authority: "text-only"});
const deferred = () => { let resolve; const promise = new Promise((done) => { resolve = done; }); return {promise, resolve}; };
const flush = () => new Promise((done) => setImmediate(done));
async function boot(prepare) {
  const elements = new Map();
  const calls = [];
  const handlers = {};
  const timers = [];
  const get = (id) => { if (!elements.has(id)) elements.set(id, new El()); return elements.get(id); };
  if (prepare) prepare({handlers, timers, get});
  const context = {
    document: {
      querySelector(selector) { return selector.startsWith("meta") ? {content: "fixture-token"} : get(selector.slice(1)); },
      querySelectorAll() { return []; },
      createElement() { return new El(); },
    },
    window: {addEventListener() {}, dispatchEvent() {}},
    CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init; } },
    fetch: async (url, options) => {
      const body = JSON.parse(options.body);
      calls.push(body);
      const result = handlers[body.cmd] ? await handlers[body.cmd](body) : (
        body.cmd === "model-status" ? state("stopped") :
        body.cmd === "chat-clear" ? {status: "cleared"} :
        body.cmd === "model-stop" ? state("stopped") : {}
      );
      return {json: async () => result};
    },
    setInterval() { return 1; },
    clearInterval() {},
    setTimeout(fn) { timers.push(fn); },
    TextEncoder, JSON, Date, Error, URL, Blob, Uint8Array, atob,
  };
  vm.createContext(context);
  vm.runInContext(code, context);
  await flush();
  return {calls, timers, get, run: (source) => vm.runInContext(source, context)};
}
(async () => {
  const status = deferred();
  let polls = 0;
  const loading = await boot(({handlers}) => {
    handlers["model-start"] = () => state("loading");
    handlers["model-status"] = () => { polls += 1; return polls === 1 ? state("stopped") : status.promise; };
  });
  loading.get("chat-text").value = "Pending load reply";
  const sent = loading.run("sendChat({preventDefault(){}})");
  await flush();
  loading.timers.shift()();
  await flush();
  await loading.run("clearChat()");
  status.resolve(state("ready"));
  await sent;

  const late = deferred();
  let latePolls = 0;
  const stopped = await boot(({handlers}) => {
    handlers["model-start"] = () => state("loading");
    handlers["model-status"] = () => { latePolls += 1; return latePolls === 1 ? state("stopped") : late.promise; };
  });
  stopped.get("chat-text").value = "Discard on Stop";
  const stoppingSend = stopped.run("sendChat({preventDefault(){}})");
  await flush();
  stopped.timers.shift()();
  await flush();
  await stopped.run("stopModel()");
  late.resolve(state("ready"));
  await stoppingSend;

  const stopHeld = deferred();
  const cleared = await boot(({handlers}) => { handlers["model-stop"] = () => stopHeld.promise; });
  const stopping = cleared.run("stopModel()");
  await flush();
  await cleared.run("clearChat()");
  stopHeld.resolve(state("stopped"));
  await stopping;

  const commands = (page) => page.calls.map((body) => body.cmd);
  process.stdout.write(JSON.stringify({
    loading: {commands: commands(loading), state: loading.run("modelState"), busy: loading.run("chatBusy"), text: loading.get("chat-transcript").textContent, badge: loading.get("model-badge").textContent},
    stopped: {commands: commands(stopped), state: stopped.run("modelState"), text: stopped.get("chat-transcript").textContent, badge: stopped.get("model-badge").textContent},
    cleared: {commands: commands(cleared), state: cleared.run("modelState"), text: cleared.get("chat-transcript").textContent, badge: cleared.get("model-badge").textContent},
  }));
})().catch((error) => { process.stderr.write(String(error.stack)); process.exitCode = 1; });
"""


class ChatStartReview(unittest.TestCase):
    def result(self):
        script = Path(__file__).resolve().parents[1] / "ui" / "app.js"
        completed = subprocess.run(["node", "-e", _DRIVER, str(script)], capture_output=True, text=True, timeout=10)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return json.loads(completed.stdout)

    def test_clear_during_loading_keeps_status_and_drops_the_reply(self):
        loading = self.result()["loading"]
        self.assertNotIn("agent-chat", loading["commands"])
        self.assertEqual(loading["state"], "ready")
        self.assertFalse(loading["busy"])
        self.assertNotIn("Pending load reply", loading["text"])
        self.assertEqual(loading["badge"], "Local AI ready.")

    def test_stop_rejects_a_later_ready_status(self):
        stopped = self.result()["stopped"]
        self.assertNotIn("agent-chat", stopped["commands"])
        self.assertEqual(stopped["state"], "stopped")
        self.assertNotIn("Discard on Stop", stopped["text"])
        self.assertEqual(stopped["badge"], "Local AI stopped.")

    def test_new_chat_during_stop_drops_the_stop_sentence(self):
        cleared = self.result()["cleared"]
        self.assertIn("model-stop", cleared["commands"])
        self.assertIn("chat-clear", cleared["commands"])
        self.assertEqual(cleared["badge"], "Local AI stopped.")
        self.assertNotIn("Stopped. Pending replies were discarded.", cleared["text"])
