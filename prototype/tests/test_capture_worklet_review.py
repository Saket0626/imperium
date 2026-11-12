"""Worklet bridge against the accepted PCM script. No microphone or network."""

from __future__ import annotations

from pathlib import Path
import json
import subprocess
import unittest


_DRIVER = r"""
const fs = require("fs");
const vm = require("vm");
const pcmPath = process.argv[1];
const workletPath = process.argv[2];
const workletSource = fs.readFileSync(workletPath, "utf8");
const context = {
  Float32Array, Int16Array, Uint8Array, DataView, Array, Object, Math, Number, Error, ArrayBuffer,
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(pcmPath, "utf8"), context, {filename: "pcm-capture.js"});
vm.runInContext(`
  let currentPort = null;
  globalThis.AudioWorkletProcessor = class AudioWorkletProcessor {
    constructor() { this.port = currentPort; }
  };
  globalThis.registerProcessor = (name, ctor) => {
    if (globalThis.registered) throw new Error("twice");
    globalThis.registered = {name, ctor};
  };
  globalThis.usePort = port => { currentPort = port; };
`, context);
const body = workletSource.replace('import "/pcm-capture.js";\n', "");
vm.runInContext(body, context, {filename: "capture-worklet.js"});

function describe(bytes) {
  const copy = new Uint8Array(bytes);
  const view = new DataView(copy.buffer);
  let nonzero = false;
  const last = Math.min(copy.length, 44 + 256);
  for (let index = 44; index < last; index += 1) {
    if (copy[index] !== 0) {
      nonzero = true;
      break;
    }
  }
  return {
    byteLength: copy.length,
    riff: String.fromCharCode(copy[0], copy[1], copy[2], copy[3]),
    wave: String.fromCharCode(copy[8], copy[9], copy[10], copy[11]),
    rate: view.getUint32(24, true),
    data: view.getUint32(40, true),
    exact: copy.length === 44 + view.getUint32(40, true),
    nonzero,
    head: copy[44],
  };
}

function port() {
  const posted = [];
  const sink = {
    posted,
    live: null,
    postMessage(data) {
      const record = {type: data.type, keys: Object.keys(data).sort()};
      if (data.bytes) {
        sink.live = new Uint8Array(data.bytes);
        Object.assign(record, describe(data.bytes));
        record.view = ArrayBuffer.isView(data.bytes);
      }
      posted.push(record);
    },
  };
  return sink;
}

function processor(rate, sink) {
  context.sampleRate = rate;
  context.usePort(sink);
  return new context.registered.ctor();
}

function quantum(value, width) {
  const channel = new Float32Array(width);
  channel.fill(value);
  return channel;
}

function outputs(width) {
  const channel = new Float32Array(width);
  channel.fill(1);
  return [[channel]];
}

function outputClean(rendered) {
  for (const bus of rendered) {
    for (const channel of bus) {
      for (let index = 0; index < channel.length; index += 1) {
        if (channel[index] !== 0) return false;
      }
    }
  }
  return true;
}

const out = {
  registered: context.registered.name,
  realm: vm.runInContext(`({
    hasSelf: typeof self !== "undefined",
    hasWindow: typeof window !== "undefined",
    hasDocument: typeof document !== "undefined",
  })`, context),
};

const sink = port();
const node = processor(48000, sink);
out.keys = Object.keys(node).sort();
const input = quantum(0.5, 128);
const rendered = outputs(128);
out.running = node.process([[input]], rendered);
out.zeroed = outputClean(rendered);
input.fill(0);
out.afterReuse = sink.posted.length;
node.port.onmessage({data: {type: "stop"}});
out.finalCount = sink.posted.length;
out.final = sink.posted[0];
const kept = sink.live ? sink.live[44] : null;
const later = outputs(128);
out.laterReturn = node.process([[quantum(0.5, 128)]], later);
out.laterZero = outputClean(later);
node.port.onmessage({data: {type: "stop"}});
node.port.onmessage({data: {type: "discard"}});
out.afterLater = sink.posted.length;
out.kept = sink.live && sink.live[44] === kept && sink.live.length === out.final.byteLength;

const emptySink = port();
const empty = processor(22050, emptySink);
const silent = outputs(128);
out.emptyRunning = empty.process([[new Float32Array(0)]], silent);
out.emptyZero = outputClean(silent);
empty.port.onmessage({data: {type: "stop"}});
out.emptyCount = emptySink.posted.length;
out.empty = emptySink.posted[0];
const ignored = outputs(32);
out.emptyLater = empty.process([[quantum(0.5, 32)]], ignored);
out.emptyLaterZero = outputClean(ignored);
empty.port.onmessage({data: {type: "discard"}});
out.emptyAfter = emptySink.posted.length;

const budgetSink = port();
const budget = processor(22050, budgetSink);
const block = quantum(0.25, 4096);
let steps = 0;
let stopped = false;
let budgetZero = true;
while (steps < 400) {
  steps += 1;
  const renderedBlock = outputs(4096);
  const keep = budget.process([[block]], renderedBlock);
  if (renderedBlock[0][0][0] !== 0 || renderedBlock[0][0][4095] !== 0) budgetZero = false;
  if (!keep) {
    stopped = true;
    break;
  }
}
const afterBudget = outputs(16);
out.budget = {
  stopped,
  steps,
  zero: budgetZero,
  count: budgetSink.posted.length,
  message: budgetSink.posted[0] || null,
  later: budget.process([[block]], afterBudget),
  laterZero: outputClean(afterBudget),
  after: budgetSink.posted.length,
};
process.stdout.write(JSON.stringify(out));
"""


def _load():
    root = Path(__file__).resolve().parents[1]
    worklet = root / "ui" / "capture-worklet.js"
    pcm = root / "ui" / "pcm-capture.js"
    result = subprocess.run(
        ["node", "-e", _DRIVER, str(pcm), str(worklet)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode:
        raise AssertionError(result.stderr or result.stdout)
    return worklet.read_text(), json.loads(result.stdout)


class CaptureWorkletReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, cls.report = _load()

    def test_bridge_posts_one_final_buffer(self):
        self.assertFalse(self.report["realm"]["hasSelf"])
        self.assertFalse(self.report["realm"]["hasWindow"])
        self.assertFalse(self.report["realm"]["hasDocument"])
        self.assertEqual(self.report["registered"], "imperium-capture")
        self.assertTrue(self.report["running"])
        self.assertTrue(self.report["zeroed"])
        self.assertEqual(self.report["afterReuse"], 0)
        self.assertEqual(self.report["finalCount"], 1)
        final = self.report["final"]
        self.assertEqual(final["type"], "wav")
        self.assertEqual(final["keys"], ["bytes", "type"])
        self.assertFalse(final["view"])
        self.assertEqual(final["riff"], "RIFF")
        self.assertEqual(final["wave"], "WAVE")
        self.assertEqual(final["rate"], 22050)
        self.assertTrue(final["exact"])
        self.assertGreater(final["data"], 0)
        self.assertTrue(final["nonzero"])
        self.assertFalse(self.report["laterReturn"])
        self.assertTrue(self.report["laterZero"])
        self.assertEqual(self.report["afterLater"], 1)
        self.assertTrue(self.report["kept"])

        self.assertTrue(self.report["emptyRunning"])
        self.assertTrue(self.report["emptyZero"])
        self.assertEqual(self.report["emptyCount"], 1)
        self.assertEqual(self.report["empty"], {"type": "error", "keys": ["type"]})
        self.assertFalse(self.report["emptyLater"])
        self.assertTrue(self.report["emptyLaterZero"])
        self.assertEqual(self.report["emptyAfter"], 1)

        budget = self.report["budget"]
        self.assertTrue(budget["stopped"])
        self.assertLess(budget["steps"], 400)
        self.assertTrue(budget["zero"])
        self.assertEqual(budget["count"], 1)
        self.assertEqual(budget["message"]["type"], "wav")
        self.assertEqual(budget["message"]["byteLength"], 44 + 1048554 * 2)
        self.assertEqual(budget["message"]["data"], 1048554 * 2)
        self.assertEqual(budget["message"]["rate"], 22050)
        self.assertTrue(budget["message"]["exact"])
        self.assertFalse(budget["later"])
        self.assertTrue(budget["laterZero"])
        self.assertEqual(budget["after"], 1)


if __name__ == "__main__":
    unittest.main()
