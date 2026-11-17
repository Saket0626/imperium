"""Blind-bundle integrity and honest grading, without human-rating fabrication."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from imperium.pilot import voice_evaluation as evaluation


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.run = self.directory / "run"
        self.cases = (evaluation.CASES[0], evaluation.CASES[-2])

    def synthesize(self, plan, output):
        # Synthetic test-only PCM. The real installed synthesizer is exercised
        # separately; these tests do not claim speech or listening evidence.
        for job in evaluation.load(plan)["jobs"]:
            samples = 400 if job["speed"] == 1 else 440
            evaluation.write_pcm(output / job["file"], b"\x01\0" * samples)

    def build(self, **kwargs):
        return evaluation.build(
            self.run,
            cases=self.cases,
            synthesize=self.synthesize,
            derive=lambda _: ({"extra_silence_ms": 0, "speed_factor": 0.9}, {}),
            **kwargs,
        )

    def ratings(self, *, listener="a" * 24, clips=None, name="ratings.json"):
        key = evaluation.verify(self.run)
        value = {
            "version": evaluation.VERSION,
            "bundle_id": key["bundle_id"],
            "listener_id": listener,
            "self_reported_listening": True,
            "ratings": [
                {
                    "clip_id": row["id"],
                    "playback_ended": True,
                    **{k: 3 for k in evaluation.SCORES},
                    "bad_adaptation": "unsure",
                    "work_supported": "uncertain",
                }
                for row in (clips or key["clips"])
            ],
        }
        path = self.directory / name
        path.write_text(evaluation.encode(value), encoding="utf-8")
        return path, value

    def test_same_voice_input_and_contract_and_operator_key_outside_listener_bundle(self):
        result = self.build()
        key = evaluation.verify(self.run)
        self.assertEqual(result["human_ratings"], 0)
        self.assertEqual((result["pairs"], result["clips"]), (2, 4))
        self.assertEqual([p.name for p in (self.run / "listener").iterdir()], ["index.html"])
        html = (self.run / "listener/index.html").read_text(encoding="utf-8")
        for marker in (
            "fixture-analysis",
            "analysis-off",
            "source_job",
            "speed_factor",
            "Microsoft David",
            "private-key",
            "contract_sha256",
        ):
            self.assertNotIn(marker, html)
        self.assertIn("data:audio/wav;base64,", html)
        self.assertNotIn("__SCRIPT__", html)
        self.assertEqual({r["assistant_voice"] for r in key["clips"]}, {"Microsoft David Desktop"})
        for pair in {r["pair"] for r in key["clips"]}:
            rows = [r for r in key["clips"] if r["pair"] == pair]
            self.assertEqual(len({r["input_sha256"] for r in rows}), 1)
            self.assertEqual(len({r["contract_sha256"] for r in rows}), 1)

    def test_schema_fixture_ratings_never_become_human_or_acceptance_proof(self):
        self.build()
        path, _ = self.ratings()
        result = evaluation.grade(self.run, [path], source="fixture")
        self.assertEqual(result["self_reported_human_ratings"], 0)
        self.assertEqual(result["automated_fixture_ratings"], 4)
        self.assertEqual(result["rated_pairs"], 2)
        self.assertIn("not established", result["acceptance"])
        self.assertTrue(all(r["mean"] == 0 for r in result["paired_differences"].values()))

    def test_human_source_stays_self_reported_with_unresolved_live_gates(self):
        self.build()
        path, _ = self.ratings()
        result = evaluation.grade(self.run, [path], source="human")
        self.assertEqual(result["self_reported_human_ratings"], 4)
        self.assertIn("self-reported", result["acceptance"])
        self.assertIn("live Hume comparison", result["coverage_pending"])

    def test_partial_complete_pairs_supported_without_counting_missing_pairs(self):
        self.build()
        key = evaluation.verify(self.run)
        pair = key["clips"][0]["pair"]
        path, _ = self.ratings(clips=[r for r in key["clips"] if r["pair"] == pair])
        self.assertEqual(evaluation.grade(self.run, [path], source="fixture")["rated_pairs"], 1)

    def test_duplicate_listener_or_replayed_export_rejected(self):
        self.build()
        first, _ = self.ratings()
        second, _ = self.ratings(name="copy.json")
        for paths in ([first, first], [first, second]):
            with (
                self.subTest(paths=paths),
                self.assertRaisesRegex(ValueError, "duplicate-evaluation-listener"),
            ):
                evaluation.grade(self.run, paths, source="fixture")

    def test_closed_rating_schema_bounds_identity_playback_and_pairing(self):
        self.build()
        path, original = self.ratings()
        mutations = [
            lambda r: r.update(bundle_id="f" * 24),
            lambda r: r.update(listener_id="../private"),
            lambda r: r.update(self_reported_listening=False),
            lambda r: r.update(notes="send email"),
            lambda r: r["ratings"][0].update(playback_ended=False),
            lambda r: r["ratings"][0].update(comfort=True),
            lambda r: r["ratings"][0].update(comfort=6),
            lambda r: r["ratings"][0].update(bad_adaptation="certainly"),
            lambda r: r["ratings"][0].update(clip_id="f" * 24),
            lambda r: r["ratings"].append(deepcopy(r["ratings"][0])),
            lambda r: r["ratings"].pop(),
        ]
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                value = deepcopy(original)
                mutate(value)
                path.write_text(evaluation.encode(value), encoding="utf-8")
                with self.assertRaises(ValueError):
                    evaluation.grade(self.run, [path], source="fixture")

    def test_changed_player_or_audio_blocks_grading(self):
        self.build()
        path, _ = self.ratings()
        player = self.run / "listener/index.html"
        original = player.read_bytes()
        player.write_bytes(original + b"changed")
        with self.assertRaisesRegex(ValueError, "player-changed"):
            evaluation.grade(self.run, [path], source="fixture")
        player.write_bytes(original)
        key = evaluation.verify(self.run)
        clip = self.run / "media" / (key["clips"][0]["id"] + ".wav")
        clip.write_bytes(clip.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "audio-changed"):
            evaluation.grade(self.run, [path], source="fixture")

    def test_pair_contract_or_voice_tampering_rejected(self):
        self.build()
        path, _ = self.ratings()
        key_path = self.run / "private-key.json"
        original = evaluation.load(key_path)
        for field in ("assistant_voice", "contract_sha256", "input_sha256"):
            value = deepcopy(original)
            value["clips"][0][field] = "changed"
            key_path.write_text(evaluation.encode(value), encoding="utf-8")
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, "pair-mismatch|segment-content"),
            ):
                evaluation.grade(self.run, [path], source="fixture")

    def test_output_never_overwrites_existing_run_or_grade_report(self):
        self.build()
        before = (self.run / "private-key.json").read_bytes()
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertEqual(before, (self.run / "private-key.json").read_bytes())
        path, _ = self.ratings()
        output = self.directory / "grade.json"
        output.write_text("keep")
        with self.assertRaises(FileExistsError):
            evaluation.main(
                [
                    "grade",
                    "--run",
                    str(self.run),
                    "--ratings",
                    str(path),
                    "--source",
                    "fixture",
                    "--output",
                    str(output),
                ]
            )
        self.assertEqual(output.read_text(), "keep")

    def test_renderer_failure_preserves_failed_journal_and_partial_artifacts(self):
        def broken(plan, output):
            (output / "partial.txt").write_text("fixture")
            raise RuntimeError("synthetic failure")

        with self.assertRaises(RuntimeError):
            evaluation.build(
                self.run,
                cases=self.cases,
                synthesize=broken,
                derive=lambda _: ({"extra_silence_ms": 0, "speed_factor": 1.0}, {}),
            )
        self.assertEqual(evaluation.load(self.run / "journal.json")["state"], "failed")
        self.assertTrue((self.run / "tts/partial.txt").exists())

    def test_json_duplicate_keys_nan_and_oversize_rejected(self):
        path = self.directory / "input.json"
        for text in ('{"key":1,"key":2}', '{"key":NaN}', '{"key":Infinity}'):
            path.write_text(text)
            with self.assertRaises(ValueError):
                evaluation.load(path)
        path.write_text("123456")
        with self.assertRaises(ValueError):
            evaluation.load(path, limit=5)

    def test_input_transform_deterministic_and_sample_aligned(self):
        pcm = b"\x10\x10\xff\x0f" * 200
        for effect in ("quiet", "noise"):
            first = evaluation.input_effect(pcm, effect, "case")
            self.assertEqual(len(first), len(pcm))
            self.assertEqual(first, evaluation.input_effect(pcm, effect, "case"))
            self.assertNotEqual(first, pcm)
        self.assertEqual(evaluation.input_effect(pcm, "none", "case"), pcm)

    def test_unescaped_markup_cannot_break_out_of_embedded_json(self):
        self.cases = (
            evaluation.case("escaped", "</script><script>bad()</script>", "Safe < words & names", None),
        )
        self.build()
        html = (self.run / "listener/index.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>bad()", html)
        self.assertIn("\\u003c/script\\u003e", html)
        evaluation.verify(self.run)

    def test_real_capture_derivation_opt_in_explicit_speed_and_silence(self):
        for index, expected in ((0, 0.9), (11, 1.0), (13, 1.0)):
            with self.subTest(index=index), patch("imperium.pilot.expression.HumeSocket.open") as network:
                value, _ = evaluation.delivery(evaluation.CASES[index])
                self.assertEqual(value["speed_factor"], expected)
                if index == 13:
                    self.assertEqual(value["extra_silence_ms"], 0)
                network.assert_not_called()

    def test_inverted_or_extreme_rendered_rate_is_rejected(self):
        def inverted(plan, output):
            for job in evaluation.load(plan)["jobs"]:
                evaluation.write_pcm(output / job["file"], b"\x01\0" * (100 if job["speed"] == 0.9 else 500))

        with self.assertRaisesRegex(ValueError, "rendered-rate-mismatch"):
            evaluation.build(
                self.run,
                cases=self.cases,
                synthesize=inverted,
                derive=lambda _: ({"extra_silence_ms": 0, "speed_factor": 0.9}, {}),
            )
        self.assertEqual(evaluation.load(self.run / "journal.json")["state"], "failed")

    def test_invalidated_run_cannot_be_graded(self):
        self.build()
        path, _ = self.ratings()
        journal = self.run / "journal.json"
        value = evaluation.load(journal)
        value["state"] = "invalid-acoustic-rate"
        journal.write_text(evaluation.encode(value))
        with self.assertRaisesRegex(ValueError, "run-not-complete"):
            evaluation.grade(self.run, [path], source="fixture")

    def test_fixture_text_cannot_be_reinterpreted_as_template_slots(self):
        text = "__SCRIPT__ __SCRIPT_HASH__ __DATA__"
        self.cases = (evaluation.case("literal", text, "Literal words", None),)
        self.build()
        html = (self.run / "listener/index.html").read_text(encoding="utf-8")
        encoded = html.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(encoded)["pairs"][0]["task"], text)

    def test_matching_metadata_cannot_hide_wrong_input_or_segment_boundaries(self):
        self.build()
        path, _ = self.ratings()
        key_path = self.run / "private-key.json"
        original = evaluation.load(key_path)
        for field, value in (("input_sha256", "f" * 64), ("input_samples", 1), ("authored_gap_ms", 0)):
            key = deepcopy(original)
            for row in key["clips"]:
                row[field] = value
            key_path.write_text(evaluation.encode(key), encoding="utf-8")
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "evaluation-segment"):
                evaluation.grade(self.run, [path], source="fixture")

    def test_malformed_rating_types_reject_without_partial_report(self):
        self.build()
        path, original = self.ratings()
        for value in ([], None, 1, "text"):
            path.write_text(evaluation.encode(value))
            with self.subTest(value=value), self.assertRaises(ValueError):
                evaluation.grade(self.run, [path], source="fixture")
        for section, field in ((None, "listener_id"), ("ratings", "clip_id"), ("ratings", "bad_adaptation")):
            value = deepcopy(original)
            (value if section is None else value["ratings"][0])[field] = []
            path.write_text(evaluation.encode(value))
            with self.subTest(field=field), self.assertRaises(ValueError):
                evaluation.grade(self.run, [path], source="fixture")

    def test_writer_and_reader_share_the_same_duration_limit(self):
        with self.assertRaisesRegex(ValueError, "audio-bounds"):
            evaluation.write_pcm(self.directory / "too-long.wav", bytes(16000 * 2 * 60 + 2))


if __name__ == "__main__":
    unittest.main()
