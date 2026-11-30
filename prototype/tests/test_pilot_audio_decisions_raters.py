"""Blinded local listener intake/summary contracts, not human rating evidence."""

import json
from copy import deepcopy
from dataclasses import replace
import unittest

from imperium.pilot import audio_decisions as d, audio_decisions_raters as r
from test_pilot_audio_decisions import response


def fixture_manifest():
    clips = tuple(d.FixtureClip("f" * 24, x * 24, x * 64, 8000, True) for x in "abcd")
    return r.BlindManifest(
        "f" * 24,
        (
            r.BlindPair("1" * 24, "Conversation 1", "Synthetic task", clips[:2]),
            r.BlindPair("2" * 24, "Conversation 2", "Synthetic task", clips[2:]),
        ),
    )


def export(manifest, *, mark="e", pairs=(0,)):
    rows = []
    for i in pairs:
        for j, clip in enumerate(manifest.pairs[i].clips):
            rows.append(
                {
                    "clip_id": clip.clip_id,
                    "clip_sha256": clip.clip_sha256,
                    "playback_completed": True,
                    "interruption": j,
                    "rush": j + 1,
                    "patience": 2,
                    "conversational_fit": 3,
                    "felt_listened_to": 2,
                    "comfort": 3,
                    "bad_adaptation": 0,
                    "work_supported": None,
                }
            )
    return {
        "version": r.VERSION,
        "bundle_id": manifest.bundle_id,
        "manifest_sha256": manifest.digest,
        "rubric_sha256": d.RUBRIC_SHA256,
        "rater_id": mark * 24,
        "consent": True,
        "self_reported_listening": True,
        "ratings": rows,
    }


def raw(value):
    return json.dumps(value).encode()


class AudioDecisionRaterContractTests(unittest.TestCase):
    def setUp(self):
        self.m = fixture_manifest()
        self.doc = export(self.m)

    def panel(self, *docs):
        return r.import_ratings(self.m, tuple(raw(x) for x in docs), source="fixture")

    def test_blind_manifest_exact_ids_hashes_and_rubric_no_condition_or_audio(self):
        p = self.m.public()
        self.assertEqual(p["rubric"], d.question_request())
        self.assertEqual(p["rubric_sha256"], d.RUBRIC_SHA256)
        self.assertEqual([v["label"] for v in p["pairs"][0]["variants"]], ["A", "B"])
        self.assertNotIn("condition", p)
        self.assertNotIn("audio", p)
        self.assertEqual(self.m.digest, fixture_manifest().digest)
        changed = replace(self.m.pairs[0].clips[0], clip_sha256="9" * 64)
        new = replace(
            self.m,
            pairs=(replace(self.m.pairs[0], clips=(changed, self.m.pairs[0].clips[1])), self.m.pairs[1]),
        )
        self.assertNotEqual(self.m.digest, new.digest)
        with self.assertRaisesRegex(ValueError, "provenance-invalid"):
            r.import_ratings(new, (raw(self.doc),), source="fixture")

    def test_import_requires_opt_in_self_report_exact_paired_rows_and_no_duplicate_rater(self):
        edits = (
            lambda v: v.update(consent=False),
            lambda v: v.update(self_reported_listening=False),
            lambda v: v.update(manifest_sha256="0" * 64),
            lambda v: v.update(rubric_sha256="0" * 64),
            lambda v: v.update(bundle_id="0" * 24),
            lambda v: v.update(rater_id="owner-person"),
            lambda v: v["ratings"][0].update(clip_sha256="0" * 64),
            lambda v: v["ratings"][0].update(clip_id="0" * 24),
            lambda v: v["ratings"][0].update(playback_completed=False),
            lambda v: v["ratings"][0].update(comfort=True),
            lambda v: v["ratings"][0].update(rush=5),
            lambda v: v["ratings"][0].pop("interruption"),
            lambda v: v["ratings"][0].update(condition="PRIVATE"),
            lambda v: v["ratings"].pop(),
            lambda v: v["ratings"].append(v["ratings"][0]),
            lambda v: v.update(raw_audio="PRIVATE"),
        )
        for modify in edits:
            with self.subTest(edit=modify):
                v = deepcopy(self.doc)
                modify(v)
                with self.assertRaises(ValueError):
                    self.panel(v)
        with self.assertRaisesRegex(ValueError, "provenance-invalid"):
            self.panel(self.doc, self.doc)
        for data in (b'{"version":"x","version":"y"}', b"not json", b"x" * (r.LIMIT + 1)):
            with self.assertRaises(ValueError):
                r.import_ratings(self.m, (data,), source="fixture")

    def test_summary_preserves_missing_coverage_and_no_blind_ids_or_scores(self):
        a = deepcopy(self.doc)
        a["ratings"][0]["rush"] = None
        a["ratings"][1]["work_supported"] = None
        b = export(self.m, mark="8")
        b["ratings"][0]["rush"] = None
        panel = self.panel(a, b)
        summary = r.summarize(panel)
        self.assertEqual(summary["rated_pairs"], 2)
        self.assertEqual(summary["self_reported_human_clip_rows"], 0)
        self.assertEqual(summary["automated_fixture_clip_rows"], 4)
        self.assertFalse(summary["verified_human_hearing"])
        self.assertEqual(
            summary["dimensions"]["rush"],
            {
                "scorable_rows": 2,
                "unscorable_rows": 2,
                "scorable_clips": 1,
                "scale_max_index": 4,
                "mean_index": None,
            },
        )
        self.assertIsNone(summary["dimensions"]["work_supported"]["mean_index"])
        serialized = json.dumps(summary) + repr(panel)
        for forbidden in (
            "fixture-analysis",
            "analysis-off",
            self.m.bundle_id,
            self.m.pairs[0].pair_id,
            self.m.pairs[0].clips[0].clip_id,
            self.doc["rater_id"],
        ):
            self.assertNotIn(forbidden, serialized)

    def test_separate_exact_synthetic_distribution_comparison_no_arm_or_claim(self):
        panel = self.panel(self.doc, export(self.m, mark="8"))
        clips = self.m.pairs[0].clips
        transport = d.FixtureTransport(tuple(response(c) for c in clips))
        adapter = d.HumeDecisionFixtureAdapter(transport, clock=lambda: 10)
        evals = tuple(adapter.evaluate(c, d.FixturePermit(c, enabled=True, expires_at=20)) for c in clips)
        result = r.compare_to_synthetic(panel, evals)
        self.assertEqual(result["provider_evidence"], "synthetic-fixture-only")
        self.assertEqual(result["real_provider_calls"], 0)
        self.assertEqual(result["self_reported_human_clip_rows"], 0)
        self.assertEqual(result["dimensions"]["interruption"]["paired_clips"], 2)
        self.assertEqual(result["dimensions"]["interruption"]["mean_total_variation"], 0.5)
        self.assertFalse(result["arm_mapping_revealed"])
        self.assertNotIn("comfort", result["dimensions"])
        for other in (
            (evals[0],),
            (evals[0], evals[0]),
            (evals[0], replace(evals[1], clip=self.m.pairs[1].clips[0])),
            (replace(evals[0], provider="other"), evals[1]),
        ):
            with self.assertRaises(ValueError):
                r.compare_to_synthetic(panel, other)
        for forbidden in (clips[0].clip_sha256, clips[0].clip_id, "probabilities", "shares", "condition"):
            self.assertNotIn(forbidden, json.dumps(result))

    def test_invalid_direct_panel_cannot_bypass_exact_boundaries(self):
        panel = self.panel(self.doc)
        first = panel.submissions[0][0]
        for chosen in (
            (first,),
            (replace(first, values=(0,)),),
            (replace(first, clip=self.m.pairs[1].clips[0]), panel.submissions[0][1]),
        ):
            with self.assertRaisesRegex(ValueError, "panel-invalid"):
                r.RaterPanel(self.m, "fixture", (chosen,))
