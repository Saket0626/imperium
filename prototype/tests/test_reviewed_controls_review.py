"""Clearing the acknowledgement must disable Admit again."""
import json
import subprocess
import unittest
from pathlib import Path


_DRIVER = r"""
const fs = require("fs");
const vm = require("vm");

class El {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.id = "";
    this.type = "";
    this.name = "";
    this.checked = false;
    this.disabled = false;
    this.htmlFor = "";
    this.autocomplete = "";
    this.listeners = {};
    this._text = "";
    this._value = "";
  }
  set textContent(value) { this._text = String(value); this.children = []; }
  get textContent() {
    return this.children.length ? this.children.map((child) => child.textContent || "").join("") : this._text;
  }
  set value(value) { this._value = String(value); }
  get value() { return this._value; }
  setAttribute() {}
  append(...nodes) {
    for (const node of nodes) {
      if (node == null) continue;
      if (typeof node === "string") {
        const text = new El("#text");
        text._text = node;
        this.children.push(text);
      } else this.children.push(node);
    }
  }
  replaceChildren(...nodes) { this.children = []; if (nodes.length) this.append(...nodes); }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatchEvent(event) {
    event.target ||= this;
    for (const fn of this.listeners[event.type] || []) fn(event);
  }
  querySelectorAll(selector) {
    const found = [];
    const walk = (node) => {
      if (matches(node, selector)) found.push(node);
      for (const child of node.children) walk(child);
    };
    walk(this);
    return found;
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
}

function matches(node, selector) {
  if (selector === "button") return node.tag === "button";
  if (selector === 'input[type="checkbox"]:checked') return node.tag === "input" && node.type === "checkbox" && node.checked;
  if (selector.startsWith("#")) return node.id === selector.slice(1);
  return false;
}

function boot(script) {
  const root = new El("div");
  root.id = "reviewed-root";
  const document = {
    querySelector(selector) { return selector === "#reviewed-root" ? root : root.querySelector(selector); },
    createElement(tag) { return new El(tag); },
    createTextNode(text) { const node = new El("#text"); node._text = String(text); return node; },
  };
  const listeners = {};
  const calls = [];
  const window = {
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); },
    dispatchEvent(event) { for (const fn of listeners[event.type] || []) fn(event); },
    crypto: { randomUUID() { return "11111111-1111-4111-8111-111111111111"; } },
  };
  const context = {
    document, window, TextEncoder, JSON, Number, Date, Set, Object, Array, String, Math, Error,
    fetch() { calls.push("fetch"); return Promise.resolve({ json: async () => ({}) }); },
  };
  vm.createContext(context);
  vm.runInContext(script, context, { filename: "reviewed.js" });
  return { root, window, calls };
}

function acknowledge(root) {
  const ack = root.querySelector("#reviewed-ack");
  ack.checked = true;
  root.querySelector("#reviewed-form").dispatchEvent({ type: "change", preventDefault() {} });
}

const script = fs.readFileSync(process.argv[1], "utf8");
const cleared = boot(script);
acknowledge(cleared.root);
cleared.root.querySelector("#reviewed-clear").dispatchEvent({ type: "click", preventDefault() {} });
cleared.root.querySelector("#reviewed-form").dispatchEvent({ type: "submit", preventDefault() {} });
const candidates = boot(script);
acknowledge(candidates.root);
candidates.window.dispatchEvent({
  type: "imperium-obligation-candidates",
  detail: { complete_source: "Source text.", candidates: [] },
});
Promise.resolve().then(() => {
  const state = (page) => ({
    disabled: page.root.querySelector("#reviewed-admit").disabled,
    acknowledged: page.root.querySelector("#reviewed-ack").checked,
  });
  process.stdout.write(JSON.stringify({
    clear: state(cleared),
    clearFetch: cleared.calls,
    candidates: state(candidates),
  }));
});
"""


class ReviewedControlsReviewTests(unittest.TestCase):
    def test_reset_disables_admit_again_after_acknowledgement_is_cleared(self):
        reviewed = Path(__file__).resolve().parents[1] / "ui" / "reviewed.js"
        completed = subprocess.run(
            ["node", "-e", _DRIVER, str(reviewed)],
            check=False, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertEqual(result["clearFetch"], [])
        self.assertFalse(result["clear"]["acknowledged"])
        self.assertFalse(result["candidates"]["acknowledged"])
        self.assertTrue(result["clear"]["disabled"])
        self.assertTrue(result["candidates"]["disabled"])


if __name__ == "__main__":
    unittest.main()
