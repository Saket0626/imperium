"""Fixture-only structured Audio Decisions wire and comparison boundaries."""

import copy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from imperium.pilot import audio_decisions as decision


def clip(mark="a", *, digest=None, duration=8000, caller_first=True, bundle="b"):
    return decision.FixtureClip(bundle * 24, mark * 24, digest or mark * 64, duration, caller_first)


def score(dimension, values):
    return {
        "type": "score",
        "score": sum(i * p for i, p in enumerate(values)),
        "confidence": 0.6,
        "probabilities": {str(i): p for i, p in enumerate(values)},
        "legend": {
            str(i): label
            for i, label in enumerate(decision.question_request()["questions"][dimension]["criteria"])
        },
    }


def body(*, interruption=0.5, rush=(0, 0.5, 0.5, 0, 0)):
    return {
        "run_id": "019a1f3c-7d2e-7b41-9c58-2e6f4a1d8b03",
        "answers": {
            "interruption": {"type": "noul", "noul": interruption},
            "rush": score("rush", rush),
            "patience": score("patience", (0, 0, 0.5, 0.5, 0)),
            "conversational_fit": score("conversational_fit", (0, 0, 0, 0.5, 0.5)),
        },
        "received": {"input_tokens": 1234},
    }


def response(selected, value=None):
    raw = value if type(value) is bytes else json.dumps(value if value is not None else body()).encode()
    return decision.FixtureResponse(selected, decision.RUBRIC_SHA256, raw)


class AudioDecisionFixtureTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.0
        self.first = clip()
        self.second = clip("c")

    def permit(self, selected=None, *, enabled=True, expires=20):
        return decision.FixturePermit(selected or self.first, enabled=enabled, expires_at=expires)

    def adapter(self, *responses):
        transport = decision.FixtureTransport(tuple(responses))
        return decision.HumeDecisionFixtureAdapter(transport, clock=lambda: self.now), transport

    def test_fixed_order_rubric_copy_and_no_arm_role_or_user_context(self):
        request = decision.question_request()
        self.assertEqual(tuple(request["questions"]), decision.DIMENSIONS)
        self.assertEqual(
            [question["type"] for question in request["questions"].values()],
            ["noul", "score", "score", "score"],
        )
        self.assertEqual(sha256(decision.request_bytes()).hexdigest(), decision.RUBRIC_SHA256)
        request["questions"]["rush"]["criteria"][0] = "PRIVATE MUTATION"
        self.assertNotIn("PRIVATE", decision.request_bytes().decode())
        self.assertEqual(set(decision.question_request()), {"context", "questions"})
        self.assertNotIn('"condition":', decision.request_bytes().decode())
        self.assertNotIn("with Hume", decision.request_bytes().decode())
        self.assertNotIn("without Hume", decision.request_bytes().decode())
        for selected in (
            lambda: clip(duration=4999),
            lambda: clip(duration=120001),
            lambda: clip(caller_first=False),
            lambda: clip(digest="not-a-digest"),
            lambda: clip(mark="/"),
        ):
            with self.assertRaises(decision.DecisionUnavailable):
                selected()

    def test_default_off_and_wrong_expired_or_revoked_permit_never_consumes_fixture(self):
        adapter, transport = self.adapter(response(self.first))
        disabled = decision.FixturePermit(self.first, expires_at=20)
        revoked = self.permit()
        revoked.revoke()
        for permit in (
            disabled,
            self.permit(self.second),
            self.permit(expires=10),
            self.permit(expires=1000),
            revoked,
        ):
            with self.assertRaisesRegex(decision.DecisionUnavailable, "permit-unavailable"):
                adapter.evaluate(self.first, permit)
        self.assertEqual(transport.calls, 0)
        permit = self.permit()
        result = adapter.evaluate(self.first, permit)
        self.assertEqual(result.shares[0], (0.5, 0.5))
        self.assertEqual(transport.calls, 1)
        with self.assertRaisesRegex(decision.DecisionUnavailable, "permit-unavailable"):
            adapter.evaluate(self.first, permit)
        with self.assertRaisesRegex(decision.DecisionUnavailable, "fixture-unavailable"):
            adapter.evaluate(self.first, self.permit())
        self.assertEqual(transport.calls, 1)

    def test_revoked_expired_or_mismatched_delayed_response_is_dropped(self):
        for change in ("revoke", "expire", "rewind", "wrong-clip"):
            with self.subTest(change=change):
                self.now = 10
                adapter, transport = self.adapter(response(self.first))
                permit = self.permit()
                submit = transport.submit

                def delayed(*args):
                    result = submit(*args)
                    if change == "revoke":
                        permit.revoke()
                    elif change == "expire":
                        self.now = 20
                    elif change == "rewind":
                        self.now = 9
                    else:
                        result = response(self.second)
                    return result

                with patch.object(transport, "submit", side_effect=delayed):
                    with self.assertRaisesRegex(
                        decision.DecisionUnavailable, "permit-unavailable|binding-mismatch"
                    ):
                        adapter.evaluate(self.first, permit)
                self.assertEqual(transport.calls, 1)
                self.now = 10
                with self.assertRaises(decision.DecisionUnavailable):
                    adapter.evaluate(self.first, permit)

    def test_strict_provider_wire_validation_and_redacted_errors(self):
        values = []
        for edit in (
            lambda v: v["answers"].pop("patience"),
            lambda v: v["answers"].update(other={"type": "noul", "noul": 0.5}),
            lambda v: v["answers"]["interruption"].update(noul=True),
            lambda v: v["answers"]["rush"]["legend"].update({"2": "changed"}),
            lambda v: v["answers"]["rush"]["probabilities"].update({"0": 0.5}),
            lambda v: v["answers"]["rush"].update(score=4),
            lambda v: v["answers"]["rush"].update(confidence=float("nan")),
            lambda v: v.update(run_id="PRIVATE INVALID RUN"),
            lambda v: v["received"].update(input_tokens=True),
            lambda v: v.update(transcript="PRIVATE TRANSCRIPT"),
        ):
            value = copy.deepcopy(body())
            edit(value)
            values.append(value)
        values.extend((b'{"run_id":"a","run_id":"b"}', b"not json"))
        for value in values:
            adapter, transport = self.adapter(response(self.first, value))
            with self.assertRaisesRegex(decision.DecisionUnavailable, "^decision-fixture-response-invalid$"):
                adapter.evaluate(self.first, self.permit())
            self.assertEqual(transport.calls, 1)
        with self.assertRaisesRegex(decision.DecisionUnavailable, "response-invalid"):
            decision.FixtureResponse(self.first, decision.RUBRIC_SHA256, b"x" * 32769)
        with self.assertRaisesRegex(decision.DecisionUnavailable, "response-invalid"):
            decision.FixtureResponse(self.first, "wrong-rubric", b"{}")

    def test_fixture_transport_is_not_a_media_network_or_credential_interface(self):
        with self.assertRaisesRegex(decision.DecisionUnavailable, "transport-required"):
            decision.HumeDecisionFixtureAdapter(object())
        adapter, transport = self.adapter(response(self.first))
        for unsupported in (b"audio", "C:/private-audio.wav", {"clip": self.first}):
            with self.assertRaises(decision.DecisionUnavailable):
                adapter.evaluate(unsupported, self.permit())
        self.assertEqual(transport.calls, 0)
        with self.assertRaisesRegex(decision.DecisionUnavailable, "fixture-set-invalid"):
            decision.FixtureTransport((response(self.first), response(self.first)))

    def test_blinded_panel_aggregate_excludes_missing_votes_and_raw_scores(self):
        adapter, transport = self.adapter(
            response(self.first), response(self.second, body(interruption=0.75))
        )
        first = adapter.evaluate(self.first, self.permit())
        second = adapter.evaluate(self.second, self.permit(self.second))
        one = decision.FixtureRaterPanel(self.first, decision.RUBRIC_SHA256, ((0, 1, 2, 3), (1, 2, 3, 4)))
        two = decision.FixtureRaterPanel(
            self.second, decision.RUBRIC_SHA256, ((0, None, 2, 3), (1, None, 3, 4))
        )
        report = decision.compare_fixture_panels((first, second), (two, one))
        self.assertEqual(transport.calls, 2)
        self.assertEqual(report["evidence"], "synthetic-fixture-only")
        self.assertEqual(report["verified_human_ratings"], 0)
        self.assertEqual(report["live_provider_calls"], 0)
        self.assertEqual(report["paired_clips"], 2)
        interrupt = report["dimensions"]["interruption"]
        self.assertAlmostEqual(interrupt["mean_total_variation"], 0.125)
        self.assertAlmostEqual(interrupt["mean_absolute_level_error"], 0.125)
        self.assertEqual(interrupt["fixture_votes"], 4)
        rush = report["dimensions"]["rush"]
        self.assertEqual(rush["paired_clips"], 1)
        self.assertEqual(rush["unscorable_clips"], 1)
        self.assertIsNone(rush["mean_total_variation"])
        self.assertAlmostEqual(report["dimensions"]["patience"]["mean_total_variation"], 0)
        self.assertAlmostEqual(report["dimensions"]["conversational_fit"]["mean_absolute_level_error"], 0)
        rendered = json.dumps(report) + repr(first) + repr(one)
        for private in (
            self.first.clip_id,
            self.first.clip_sha256,
            self.first.bundle_id,
            body()["run_id"],
            "confidence",
            "probabilities",
            "shares",
            "votes=(",
        ):
            self.assertNotIn(private, rendered)

    def test_panel_binding_and_shape_cannot_substitute_another_clip_or_human_export(self):
        adapter, _ = self.adapter(response(self.first), response(self.second))
        first = adapter.evaluate(self.first, self.permit())
        second = adapter.evaluate(self.second, self.permit(self.second))
        one = decision.FixtureRaterPanel(self.first, decision.RUBRIC_SHA256, ((0, 1, 2, 3),))
        wrong = decision.FixtureRaterPanel(
            clip("c", digest="e" * 64), decision.RUBRIC_SHA256, ((0, 1, 2, 3),)
        )
        for evals, panels in (
            ((first, second), (one, wrong)),
            ((first, first), (one, one)),
            ((first,), (one, wrong)),
            ((first,), ({"human": True},)),
        ):
            with self.assertRaisesRegex(decision.DecisionUnavailable, "pair-mismatch"):
                decision.compare_fixture_panels(evals, panels)
        for votes in (((True, 1, 2, 3),), ((0, 5, 2, 3),), ((0, 1, 2),), (), [[0, 1, 2, 3]]):
            with self.assertRaisesRegex(decision.DecisionUnavailable, "panel-invalid"):
                decision.FixtureRaterPanel(self.first, decision.RUBRIC_SHA256, votes)
