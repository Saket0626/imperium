"""Synthetic streaming PCM. No microphone, model, network, or install."""

from __future__ import annotations

from pathlib import Path
import base64
import json
import re
import struct
import subprocess
import sys
import unittest
import wave
import io

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.file_asr import ASRError, WAV_CAP, _wav


_DRIVER = r"""
const fs = require("fs");
const vm = require("vm");
const context = {
  Float32Array, Int16Array, Uint8Array, DataView, Array, Object, Math, Number, Error,
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), context, {filename: "pcm-capture.js"});
const realm = vm.runInContext(`({
  hasSelf: typeof self !== "undefined",
  hasWindow: typeof window !== "undefined",
  hasDocument: typeof document !== "undefined",
})`, context);
const api = context.ImperiumPCM;
const out = {
  frozen: Object.isFrozen(api),
  keys: Object.keys(api).sort(),
  maxFrames: api.MAX_FRAMES,
  rate: api.RATE,
  realm,
};

function fail(error) {
  return {ok: false, reason: String(error && (error.reason || error.message))};
}

function samples(values) {
  return [Float32Array.from(values)];
}

function split(values, width) {
  const capture = new api.Capture(values.rate);
  let returns = [];
  for (let index = 0; index < values.data.length; index += width) {
    returns.push(capture.append(samples(values.data.subarray(index, index + width))));
  }
  const wav = capture.finish();
  return {frames: capture.frames, full: capture.full, returns, bytes: Array.from(wav)};
}

function pack(rate, data) {
  return {rate, data};
}

function tone(rate, seconds) {
  const count = Math.floor(rate * seconds);
  const data = new Float32Array(count);
  for (let index = 0; index < count; index += 1) {
    data[index] = Math.sin(2 * Math.PI * 440 * index / rate);
  }
  return pack(rate, data);
}

function crossings(bytes) {
  const view = new DataView(new Uint8Array(bytes).buffer);
  const frames = (bytes.length - 44) / 2;
  let previous = view.getInt16(44, true);
  let rising = 0;
  for (let index = 1; index < frames; index += 1) {
    const sample = view.getInt16(44 + index * 2, true);
    if (previous <= 0 && sample > 0) rising += 1;
    previous = sample;
  }
  return {frames, rising};
}

try {
  const pattern = new Float32Array(5000);
  for (let index = 0; index < pattern.length; index += 1) pattern[index] = Math.sin(index * 0.017) * 0.5;
  out.invariant = {};
  for (const rate of [48000, 44100, 22050, 8000]) {
    const wide = split(pack(rate, pattern), 4096);
    const quantum = split(pack(rate, pattern), 128);
    const tiny = split(pack(rate, pattern), 1);
    const mid = split(pack(rate, pattern), 1000);
    const same = wide.bytes.join(",") === quantum.bytes.join(",")
      && wide.bytes.join(",") === tiny.bytes.join(",")
      && wide.bytes.join(",") === mid.bytes.join(",");
    out.invariant[rate] = {same, frames: wide.frames, bytes: wide.bytes.length};
  }

  const pair = new api.Capture(8000);
  pair.append(samples([0, 1]));
  const pairWav = pair.finish();
  const pairView = new DataView(pairWav.buffer, pairWav.byteOffset, pairWav.byteLength);
  const pairSamples = [];
  for (let index = 0; index < pair.frames; index += 1) pairSamples.push(pairView.getInt16(44 + index * 2, true));
  const pairSplit = new api.Capture(8000);
  pairSplit.append(samples([0]));
  pairSplit.append(samples([1]));
  const pairBefore = Array.from(pairWav);
  pair.discard();
  out.pair = {
    frames: pairSamples.length,
    samples: pairSamples,
    split: Array.from(pairSplit.finish()).join(",") === pairBefore.join(","),
    exact: pairWav.byteOffset === 0 && pairWav.byteLength === pairWav.buffer.byteLength
      && pairWav.byteLength === 44 + pairSamples.length * 2,
    survived: Array.from(pairWav).join(",") === pairBefore.join(","),
  };

  const even = new api.Capture(44100);
  even.append(samples([0.1, 0.2, 0.3, 0.4]));
  const evenWav = even.finish();
  const evenView = new DataView(evenWav.buffer, evenWav.byteOffset, evenWav.byteLength);
  out.even = [];
  for (let index = 0; index < even.frames; index += 1) out.even.push(evenView.getInt16(44 + index * 2, true));

  const round = new api.Capture(22050);
  round.append(samples([0.5, -0.5, 1, -1, 2, -2]));
  const roundWav = round.finish();
  const roundView = new DataView(roundWav.buffer, roundWav.byteOffset, roundWav.byteLength);
  out.round = [];
  for (let index = 0; index < round.frames; index += 1) out.round.push(roundView.getInt16(44 + index * 2, true));

  const mixed = new api.Capture(22050);
  mixed.append([Float32Array.from([1, -1]), Float32Array.from([-1, 1])]);
  const mixedWav = mixed.finish();
  const mixedView = new DataView(mixedWav.buffer, mixedWav.byteOffset, mixedWav.byteLength);
  out.mixed = [];
  for (let index = 0; index < mixed.frames; index += 1) out.mixed.push(mixedView.getInt16(44 + index * 2, true));

  const heard = tone(48000, 0.5);
  const heardParts = split(heard, 128);
  out.tone = crossings(heardParts.bytes);
  out.tone.frames = heardParts.frames;
  const lied = new Int16Array(heard.data.length);
  for (let index = 0; index < heard.data.length; index += 1) {
    const scaled = Math.max(-1, Math.min(1, heard.data[index])) * 32767;
    lied[index] = scaled >= 0 ? Math.floor(scaled + 0.5) : Math.ceil(scaled - 0.5);
  }
  const lie = new Uint8Array(44 + lied.length * 2);
  const lieView = new DataView(lie.buffer);
  lie.set(heardParts.bytes.slice(0, 44));
  lieView.setUint32(4, 36 + lied.length * 2, true);
  lieView.setUint32(40, lied.length * 2, true);
  for (let index = 0; index < lied.length; index += 1) lieView.setInt16(44 + index * 2, lied[index], true);
  out.lie = crossings(lie);
  out.lieWav = Buffer.from(lie).toString("base64");

  const kept = new Float32Array([0.25, -0.25, 0.5]);
  const stable = new api.Capture(22050);
  stable.append([kept]);
  kept[0] = 9;
  out.stable = Array.from(stable.finish());

  const filled = new api.Capture(22050);
  const block = new Float32Array(4096);
  let guard = 0;
  while (!filled.full && guard < 300) {
    filled.append([block]);
    guard += 1;
  }
  const extra = filled.append([Float32Array.from([0.5])]);
  const nanAfter = (() => {
    try {
      filled.append([Float32Array.from([NaN])]);
      return {ok: true};
    } catch (error) {
      return fail(error);
    }
  })();
  const fullWav = filled.finish();
  const again = filled.finish();
  out.full = {
    frames: filled.frames,
    full: filled.full,
    extra,
    nanAfter,
    bytes: fullWav.length,
    sameFinish: fullWav.length === again.length && fullWav.every((sample, index) => sample === again[index]),
    header: Array.from(fullWav.slice(0, 44)),
    wav: Buffer.from(fullWav).toString("base64"),
  };

  function attempt(name, fn) {
    try {
      fn();
      out[name] = {ok: true};
    } catch (error) {
      out[name] = fail(error);
    }
  }
  for (const rate of [7999, 192001, 22050.5, NaN, 8000.2]) attempt("rate" + rate, () => new api.Capture(rate));
  attempt("rateTrue", () => new api.Capture(true));
  attempt("rateText", () => new api.Capture("22050"));
  const live = new api.Capture(22050);
  const before = live.frames;
  attempt("nan", () => live.append([Float32Array.from([0.123456789, NaN])]));
  attempt("infinite", () => live.append([Float32Array.from([Infinity])]));
  out.nanKept = live.frames === before;
  attempt("float64", () => live.append([new Float64Array([0.1])]));
  class SubArray extends Array {}
  class SubFloat extends Float32Array {}
  attempt("subArray", () => live.append(new SubArray(Float32Array.from([0.1]))));
  attempt("subFloat", () => live.append([new SubFloat([0.1])]));
  attempt("nine", () => live.append(Array.from({length: 9}, () => Float32Array.from([0.1]))));
  attempt("emptyChannels", () => live.append([]));
  attempt("emptyFrame", () => live.append([new Float32Array(0)]));
  attempt("wideFrame", () => live.append([new Float32Array(4097)]));
  attempt("unequal", () => live.append([Float32Array.from([0.1, 0.2]), Float32Array.from([0.1])]));
  attempt("emptyFinish", () => new api.Capture(22050).finish());
  live.append(samples([0.2]));
  live.finish();
  attempt("appendFinished", () => live.append(samples([0.2])));
  const dropped = new api.Capture(22050);
  dropped.append(samples([0.2]));
  dropped.discard();
  attempt("appendDiscarded", () => dropped.append(samples([0.2])));
  attempt("finishDiscarded", () => dropped.discard());
  attempt("finishAfterDiscard", () => dropped.finish());
  out.discardedFrames = dropped.frames;
  process.stdout.write(JSON.stringify(out));
} catch (error) {
  process.stderr.write(String(error && error.stack));
  process.exitCode = 1;
}
"""


def _load():
    path = Path(__file__).resolve().parents[1] / "ui" / "pcm-capture.js"
    result = subprocess.run(
        ["node", "-e", _DRIVER, str(path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode:
        raise AssertionError(result.stderr)
    return path.read_text(), json.loads(result.stdout)


class PCMCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, cls.report = _load()

    def test_public_surface_and_chunk_invariance(self):
        code = re.sub(r"/\*.*?\*/", "", self.source, flags=re.S)
        self.assertNotRegex(code, r"\bself\b")
        self.assertFalse(self.report["realm"]["hasSelf"])
        self.assertFalse(self.report["realm"]["hasWindow"])
        self.assertFalse(self.report["realm"]["hasDocument"])
        self.assertNotIn("AudioContext", code)
        self.assertNotIn("MediaRecorder", code)
        self.assertNotIn("setTimeout", code)
        self.assertNotIn("setInterval", code)
        self.assertNotIn("fetch(", code)
        self.assertNotIn("require(", code)
        self.assertTrue(self.report["frozen"])
        self.assertEqual(self.report["keys"], ["Capture", "MAX_FRAMES", "RATE"])
        self.assertEqual(self.report["maxFrames"], 1048554)
        self.assertEqual(self.report["rate"], 22050)
        for rate in (48000, 44100, 22050, 8000):
            row = self.report["invariant"][str(rate)]
            self.assertTrue(row["same"], rate)
            self.assertGreater(row["frames"], 0)

    def test_known_frames_rounding_and_mix(self):
        self.assertEqual(self.report["pair"]["frames"], 6)
        self.assertEqual(self.report["pair"]["samples"], [0, 11888, 23777, 32767, 32767, 32767])
        self.assertTrue(self.report["pair"]["split"])
        self.assertTrue(self.report["pair"]["exact"])
        self.assertTrue(self.report["pair"]["survived"])
        self.assertEqual(self.report["even"], [3277, 9830])
        self.assertEqual(self.report["round"], [16384, -16384, 32767, -32767, 32767, -32767])
        self.assertEqual(self.report["mixed"], [0, 0])
        stable = bytes(self.report["stable"])
        with wave.open(io.BytesIO(stable), "rb") as reader:
            self.assertEqual(reader.getnchannels(), 1)
            self.assertEqual(reader.getsampwidth(), 2)
            self.assertEqual(reader.getframerate(), 22050)
            self.assertEqual(reader.getcomptype(), "NONE")
            self.assertEqual(reader.readframes(1), struct.pack("<h", 8192))

    def test_resampled_tone_stays_440_and_a_relabel_does_not(self):
        tone = self.report["tone"]
        heard = tone["rising"] / (tone["frames"] / 22050)
        lie = self.report["lie"]
        renamed = lie["rising"] / (lie["frames"] / 22050)
        self.assertGreater(heard, 430)
        self.assertLess(heard, 450)
        self.assertGreater(renamed, 190)
        self.assertLess(renamed, 215)
        lied = base64.b64decode(self.report["lieWav"])
        self.assertEqual(_wav(lied), lied)

    def test_full_budget_is_a_canonical_wav_and_does_not_grow(self):
        full = self.report["full"]
        self.assertEqual(full["frames"], 1048554)
        self.assertTrue(full["full"])
        self.assertTrue(full["extra"])
        self.assertEqual(full["nanAfter"]["reason"], "value")
        self.assertTrue(full["sameFinish"])
        self.assertEqual(full["bytes"], WAV_CAP)
        wav = base64.b64decode(full["wav"])
        self.assertEqual(len(wav), WAV_CAP)
        self.assertEqual(wav[:4], b"RIFF")
        self.assertEqual(wav[8:12], b"WAVE")
        self.assertEqual(struct.unpack_from("<I", wav, 24)[0], 22050)
        self.assertEqual(_wav(wav), wav)
        with self.assertRaises(ASRError):
            _wav(wav + b"\0\0")

    def test_bad_rate_chunks_and_discard_carry_no_sample(self):
        report = self.report
        for name in ("rate7999", "rate192001", "rate22050.5", "rateNaN", "rate8000.2",
                     "rateTrue", "rateText"):
            self.assertEqual(report[name]["reason"], "rate", name)
            self.assertNotIn("22050", report[name]["reason"])
        self.assertEqual(report["nan"]["reason"], "value")
        self.assertNotIn("0.123456789", report["nan"]["reason"])
        self.assertEqual(report["infinite"]["reason"], "value")
        self.assertTrue(report["nanKept"])
        for name in ("float64", "subArray", "subFloat"):
            self.assertEqual(report[name]["reason"], "type", name)
        for name in ("nine", "emptyChannels", "emptyFrame", "wideFrame", "unequal"):
            self.assertEqual(report[name]["reason"], "chunk", name)
        self.assertEqual(report["emptyFinish"]["reason"], "empty")
        self.assertEqual(report["appendFinished"]["reason"], "finished")
        self.assertEqual(report["appendDiscarded"]["reason"], "discarded")
        self.assertTrue(report["finishDiscarded"]["ok"])
        self.assertEqual(report["finishAfterDiscard"]["reason"], "discarded")
        self.assertEqual(report["discardedFrames"], 0)
