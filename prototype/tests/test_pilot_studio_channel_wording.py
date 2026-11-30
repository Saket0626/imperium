"""Exact local channel wording CAS through existing owner and profile fences."""

import unittest

from imperium.pilot import studio_channel_wording as wording, studio_state
from imperium.pilot.profiles import effective_profile, preview_profile, validate_communication
from test_pilot_studio_conversation_focus import StudioConversationFocusTests


class StudioChannelWordingTests(unittest.TestCase):
    def fixture(self, offline=False):
        self.case = StudioConversationFocusTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.base, self.session = self.case.fixture(offline=offline)
        self.store, self.owner = self.case.store, self.case.owner
        self.store.set_preferences(
            self.owner,
            {
                "communication": {
                    "wording_profile": "friend",
                    "channel_profiles": {},
                    "voice": {
                        "stock_voice_id": "pocket-alba",
                        "speed": 0.8,
                        "language": "en",
                        "accent": "en-GB",
                        "expressiveness": 0.4,
                    },
                    "analysis": {"enabled": False, "provider": "none"},
                },
            },
        )

    def binding(self):
        return self.session.context_generation(), self.session.generation

    def prefs(self):
        return self.store.account(self.owner)["preferences"]

    def expected(self):
        view = wording.projection(validate_communication(self.prefs()["communication"]), self.binding()[0])
        return {k: view[k] for k in ("default", "sms", "voice")}

    def change(self, channel, profile, expected=None, binding=None):
        scope, generation = binding if binding is not None else self.binding()
        return wording.change(
            self.session,
            scope,
            generation,
            channel,
            profile,
            self.expected() if expected is None else expected,
        )

    def effects(self):
        with self.store.read_db() as db:
            return {
                table: [tuple(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in ("messages", "tasks", "usage", "memories", "schedules")
            }

    def audit(self):
        with self.store.read_db() as db:
            return db.execute(
                "SELECT count(*) FROM activity WHERE account_id=? AND event='preferences-updated' AND json_extract(detail,'$.source')='studio-channel-wording'",
                (self.owner,),
            ).fetchone()[0]

    def test_normal_exact_preview_projection_independent_overrides_and_reset(self):
        self.fixture()
        before, effects, audit = self.prefs(), self.effects(), self.audit()
        view = studio_state.snapshot(self.session)["wording_channels"]
        self.assertEqual(view["samples"], {p: preview_profile(p) for p in ("butler", "robotic", "friend")})
        self.assertEqual(self.change("sms", "robotic")["status"], "saved")
        self.assertEqual(effective_profile(self.prefs(), "sms"), "robotic")
        self.assertEqual(effective_profile(self.prefs(), "voice"), "friend")
        self.assertEqual(self.change("voice", "butler")["status"], "saved")
        self.assertEqual(effective_profile(self.prefs(), "voice"), "butler")
        self.assertEqual(self.change("sms", None)["status"], "saved")
        self.assertEqual(effective_profile(self.prefs(), "sms"), "friend")
        self.assertEqual(effective_profile(self.prefs(), "voice"), "butler")
        after = self.prefs()["communication"]
        for key in ("wording_profile", "voice", "analysis"):
            self.assertEqual(after[key], before["communication"][key])
        self.assertEqual(self.effects(), effects)
        self.assertEqual(self.audit(), audit + 3)

    def test_expected_scope_generation_duplicates_and_malformed_never_write(self):
        self.fixture()
        expected, initial = self.expected(), self.audit()
        self.assertEqual(self.change("sms", "butler", expected)["status"], "saved")
        committed = self.prefs()
        self.assertEqual(self.change("sms", "butler", expected)["status"], "changed")
        self.assertEqual(self.change("sms", "butler")["status"], "unchanged")
        scope, generation = self.binding()
        for args in (
            ("mail", "friend", self.expected(), self.binding()),
            ("sms", "unknown", self.expected(), self.binding()),
            ("sms", True, self.expected(), self.binding()),
            ("voice", "friend", {"default": "friend"}, self.binding()),
            ("voice", "friend", self.expected(), (scope + 1, generation)),
            ("voice", "friend", self.expected(), (scope, generation + 1)),
        ):
            self.assertEqual(self.change(*args), {"status": "unavailable"})
        self.assertEqual(self.audit(), initial + 1)
        self.assertEqual(self.prefs(), committed)

    def test_offline_current_owner_only_and_revoke(self):
        self.fixture(offline=True)
        original = self.effects()
        result = self.change("voice", "robotic")
        self.assertEqual(result["view"]["voice"], "robotic")
        self.assertEqual(effective_profile(self.prefs(), "sms"), "friend")
        self.assertEqual(self.effects(), original)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id=?", (self.owner,))
        self.assertEqual(self.change("sms", "butler"), {"status": "unavailable"})
        self.assertIsNone(studio_state.snapshot(self.session))

    def test_concurrent_unrelated_voice_setting_is_preserved_but_changed_wording_requires_review(self):
        self.fixture()
        expected = self.expected()
        self.store.set_preferences(self.owner, {"communication": {"voice": {"speed": 1.2}}})
        self.assertEqual(self.change("sms", "robotic", expected)["status"], "saved")
        self.assertEqual(self.prefs()["communication"]["voice"]["speed"], 1.2)
        stale = self.expected()
        self.store.set_preferences(
            self.owner, {"communication": {"channel_profiles": {"sms": "robotic", "voice": "butler"}}}
        )
        result = self.change("sms", None, stale)
        self.assertEqual(result["status"], "changed")
        self.assertEqual(result["view"]["voice"], "butler")
        self.assertEqual(effective_profile(self.prefs(), "sms"), "robotic")

    def test_private_context_and_other_live_session_rejected(self):
        self.fixture()
        peer = self.case.session(self.base.pilot)
        before = self.prefs()
        self.assertEqual(self.change("voice", "butler"), {"status": "unavailable"})
        peer.close()
        self.assertEqual(self.change("voice", "butler")["status"], "saved")
        request = "f" * 24
        text = "Company on personal"
        generation, event, token = self.session.begin(text, browser_request=request)
        reply = self.session.generate(text, generation, event, token)
        self.assertTrue(self.session.acknowledge_displayed(generation, request, len(reply["text"])))
        self.assertNotIn("wording_channels", studio_state.snapshot(self.session))
        current = self.prefs()
        self.assertEqual(self.change("sms", "robotic"), {"status": "unavailable"})
        self.assertEqual(self.prefs(), current)
        self.assertEqual(
            current["communication"]["wording_profile"], before["communication"]["wording_profile"]
        )
