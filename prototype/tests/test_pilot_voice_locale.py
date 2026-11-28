"""Explicit playback-language/region preferences are independent of wording and voice ID."""

import unittest

from imperium.pilot.profiles import parse_preference_command, update_preferences, validate_communication
import test_pilot_local_voice as voice_fixture


class VoiceLocaleTests(unittest.TestCase):
    def test_exact_owner_locale_preferences_keep_independent_fields(self):
        initial = update_preferences(
            {},
            {
                "communication": {
                    "wording_profile": "butler",
                    "voice": {
                        "voice_id": "fixture-system",
                        "speed": 1.25,
                        "stock_voice_id": "pocket-alba",
                        "expressiveness": 0.7,
                    },
                }
            },
        )
        choice = parse_preference_command("voice locale en en-GB", initial, "voice")
        self.assertEqual(choice["kind"], "update")
        self.assertFalse(choice["external_work_authority"])
        selected = choice["preferences"]
        voice = selected["communication"]["voice"]
        for key, value in {
            "language": "en",
            "language_explicit": True,
            "accent": "en-GB",
            "voice_id": "fixture-system",
            "speed": 1.25,
            "stock_voice_id": "pocket-alba",
            "expressiveness": 0.7,
        }.items():
            self.assertEqual(voice[key], value)
        self.assertEqual(selected["communication"]["wording_profile"], "butler")
        self.assertIn("where available", choice["reply"])
        for invalid in (
            "voice language es",
            "voice locale en es-MX",
            "voice accent British",
            "voice locale en en-GB and send email",
        ):
            with self.subTest(invalid=invalid):
                refused = parse_preference_command(invalid, selected, "voice")
                self.assertEqual(refused["kind"], "guidance")
                self.assertEqual(refused["preferences"], selected)
                self.assertFalse(refused["external_work_authority"])
        region_reset = parse_preference_command("voice accent default", selected, "voice")["preferences"]
        self.assertEqual(region_reset["communication"]["voice"]["language"], "en")
        self.assertIsNone(region_reset["communication"]["voice"]["accent"])
        all_reset = parse_preference_command("voice locale default default", selected, "sms")["preferences"]
        self.assertIsNone(all_reset["communication"]["voice"]["language"])
        self.assertFalse(all_reset["communication"]["voice"]["language_explicit"])
        self.assertIsNone(all_reset["communication"]["voice"]["accent"])
        self.assertEqual(all_reset["communication"]["voice"]["voice_id"], "fixture-system")
        self.assertEqual(all_reset["communication"]["wording_profile"], "butler")

    def test_legacy_language_and_script_region_no_silent_conversion(self):
        legacy = validate_communication({"voice": {"language": "en-GB"}})
        self.assertTrue(legacy["voice"]["language_explicit"])
        self.assertEqual(legacy["voice"]["language"], "en-GB")
        result = parse_preference_command("voice locale zh zh-Hans-CN", {}, "voice")
        self.assertEqual(result["preferences"]["communication"]["voice"]["accent"], "zh-Hans-CN")
        with self.assertRaises(ValueError):
            validate_communication({"voice": {"language_explicit": True, "language": None}})

    def test_real_local_session_system_picker_cannot_overwrite_explicit_saved_locale(self):
        fixture = voice_fixture.LocalVoiceTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        first = fixture.session.select_voice("system-US", "en-US")
        self.assertFalse(first["language_explicit"])
        self.assertEqual(first["language"], "en-US")
        result = fixture.turn("voice locale en en-GB")
        self.assertEqual(result["voice"]["accent"], "en-GB")
        self.assertTrue(result["voice"]["language_explicit"])
        self.assertFalse(fixture.model.contexts)
        changed = fixture.session.select_voice("system-ES", "es-MX")
        self.assertEqual(changed["voice_id"], "system-ES")
        self.assertEqual(changed["language"], "en")
        self.assertEqual(changed["accent"], "en-GB")
        fixture.turn("style friend")
        self.assertEqual(fixture.turn("voice language es")["voice"]["accent"], "en-GB")
        self.assertFalse(fixture.model.contexts)
        reset = fixture.turn("voice locale default default")["voice"]
        self.assertFalse(reset["language_explicit"])
        self.assertIsNone(reset["accent"])
        changed = fixture.session.select_voice("system-auto", "es-MX")
        self.assertEqual(changed["language"], "es-MX")
        self.assertFalse(changed["language_explicit"])
        with fixture.store.read_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
