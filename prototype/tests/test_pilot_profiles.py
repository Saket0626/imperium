"""Presentation profiles preserve literal work details and independent voice prefs."""

from copy import deepcopy
import unittest

from imperium.pilot.profiles import (
    DEFAULT_COMMUNICATION,
    PRESETS,
    effective_profile,
    parse_preference_command,
    preview_profile,
    profile_instruction,
    render_event,
    reset_preferences,
    update_preferences,
    validate_communication,
    validate_preferences,
)


class ProfileTests(unittest.TestCase):
    def test_reference_previews_are_exact_and_have_no_calendar_authority(self):
        expected = {
            "butler": "You're free on Thursday at 12 and 2:30. Would you like for me to offer Joe both?",
            "robotic": "You're free Thursday at 12 and 2:30. Should I offer Joe both?",
            "friend": "Looks like you'll be free on Thursday at 12 and 2:30. Do you want me to offer Joe both?",
        }
        for profile, fixture in expected.items():
            result = parse_preference_command("preview style " + profile, {"timezone": "UTC"})
            self.assertEqual(result["reply"], fixture)
            self.assertEqual(preview_profile(profile), fixture)
            self.assertEqual(result["preferences"], {"timezone": "UTC"})
            self.assertFalse(result["external_work_authority"])
        self.assertIn("preview reference only", PRESETS["butler"]["voice_reference"])

    def test_thread_events_change_delivery_without_changing_critical_details(self):
        detail = 'Joe <joe@example.test>, Friday 2026-11-20 14:30 -06:00, $2,000; APPROVE 0123; "no"'
        for event in ("clarification", "correction", "uncertain", "failed", "ending", "ack"):
            outputs = []
            for profile in PRESETS:
                prefs = {"communication": {"wording_profile": profile}}
                output = render_event(event, detail, prefs)
                self.assertEqual(output.count(detail), 1)
                self.assertTrue(output.endswith(detail))
                outputs.append(output)
                instruction = profile_instruction(prefs)
                self.assertIn("v3: " + profile, instruction)
                self.assertIn("completion without supporting receipts", instruction)
                self.assertIn("current calendar evidence", instruction)
                self.assertIn(PRESETS[profile]["tone_example"], instruction)
                self.assertNotIn("?", PRESETS[profile]["tone_example"])
                self.assertTrue(all(preview_profile(style) not in instruction for style in PRESETS))
            self.assertEqual(len(set(outputs)), 3)

    def test_wording_switch_preserves_voice_permissions_and_unrelated_context(self):
        original = {
            "timezone": "America/Chicago",
            "quiet_hours": {"start": "22:00", "end": "07:00"},
            "communication": {
                "voice": {
                    "voice_id": "selected-id",
                    "accent": "Irish",
                    "language": "en-IE",
                    "speed": 0.8,
                    "expressiveness": 0.2,
                    "pronunciations": {"Aoife": "EE-fuh"},
                },
                "channel_profiles": {"sms": "robotic", "voice": "friend"},
            },
        }
        snapshot = deepcopy(original)
        changed = parse_preference_command("use butler style", original)
        self.assertEqual(
            changed["preferences"]["communication"]["voice"],
            validate_communication(original["communication"])["voice"],
        )
        self.assertEqual(effective_profile(changed["preferences"], "sms"), "butler")
        self.assertEqual(effective_profile(changed["preferences"], "voice"), "friend")
        self.assertEqual(changed["preferences"]["quiet_hours"], original["quiet_hours"])
        self.assertFalse(changed["external_work_authority"])
        self.assertEqual(original, snapshot)

    def test_voice_cadence_change_and_reset_are_independent_of_wording(self):
        prefs = {"communication": {"wording_profile": "robotic", "channel_profiles": {"sms": "butler"}}}
        changed = parse_preference_command("voice speed 0.8", prefs)["preferences"]
        changed = parse_preference_command("talk slower", changed)["preferences"]
        self.assertEqual(changed["communication"]["voice"]["speed"], 0.7)
        self.assertEqual(effective_profile(changed), "butler")
        reset = parse_preference_command("style reset", changed)["preferences"]
        self.assertEqual(effective_profile(reset), "friend")
        self.assertEqual(reset["communication"]["voice"]["speed"], 0.7)
        self.assertEqual(reset_preferences(reset, include_voice=True)["communication"], DEFAULT_COMMUNICATION)

    def test_voice_patience_has_channel_defaults_and_preserves_voice_and_wording(self):
        before = {"communication": {"wording_profile": "butler", "voice": {"speed": 0.8}}}
        self.assertIsNone(validate_communication(before["communication"])["voice"]["patience_ms"])
        saved = parse_preference_command("voice patience 1200", before, channel="sms")
        self.assertFalse(saved["external_work_authority"])
        after = parse_preference_command("style reset", saved["preferences"])["preferences"]
        self.assertEqual(after["communication"]["voice"]["patience_ms"], 1200)
        self.assertEqual(after["communication"]["voice"]["speed"], 0.8)
        reset = parse_preference_command("voice patience default", after, channel="voice")
        self.assertIsNone(reset["preferences"]["communication"]["voice"]["patience_ms"])
        invalid_command = parse_preference_command("voice patience 499", after)
        self.assertEqual(invalid_command["kind"], "guidance")
        self.assertEqual(invalid_command["preferences"], after)
        self.assertIsNone(parse_preference_command("please tell me about voice patience 1200", before))
        for invalid in (False, 499, 2501, 1200.0, "1200"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "invalid-voice-setting"):
                validate_communication({"voice": {"patience_ms": invalid}})

    def test_pronunciation_save_preview_and_reset_preserve_independent_settings(self):
        prefs = {
            "communication": {
                "wording_profile": "robotic",
                "voice": {"speed": 0.8, "pronunciations": {"Aoife": "EE-fuh"}},
            },
            "timezone": "America/Chicago",
        }
        saved = parse_preference_command("voice pronunciation set José as ho-ZAY", prefs)
        self.assertEqual(saved["kind"], "update")
        changed = saved["preferences"]
        self.assertEqual(
            changed["communication"]["voice"]["pronunciations"], {"Aoife": "EE-fuh", "José": "ho-ZAY"}
        )
        self.assertEqual(changed["communication"]["voice"]["speed"], 0.8)
        self.assertEqual(effective_profile(changed), "robotic")
        self.assertFalse(saved["external_work_authority"])
        preview = parse_preference_command("voice pronunciation preview JOSÉ", changed, channel="voice")
        self.assertEqual(preview["reply"], "Pronunciation preview: José.")
        self.assertTrue(preview["pronunciation_preview"])
        self.assertEqual(preview["preferences"], changed)
        reset = parse_preference_command("voice pronunciation reset josé", changed, channel="voice")
        self.assertEqual(
            reset["preferences"]["communication"]["voice"]["pronunciations"], {"Aoife": "EE-fuh"}
        )
        self.assertEqual(prefs["communication"]["voice"]["pronunciations"], {"Aoife": "EE-fuh"})

    def test_invalid_pronunciation_does_not_become_work_or_grow_saved_rules(self):
        for command in (
            "voice pronunciation set José as <speak>",
            "voice pronunciation set 12:30 as Five",
            "voice pronunciation set Ana as " + "x" * 161,
        ):
            value = parse_preference_command(command, {})
            self.assertEqual(value["kind"], "preview")
            self.assertFalse(value["external_work_authority"])
            self.assertFalse(value.get("pronunciation_preview"))
            self.assertEqual(value["preferences"], {})
        previous = {"communication": {"voice": {"pronunciations": {"U.S.": "Yoo Ess"}}}}
        preview = parse_preference_command("voice pronunciation preview U.S.", previous, channel="voice")
        self.assertFalse(preview.get("pronunciation_preview"))
        reset = parse_preference_command("voice pronunciation reset U.S.", previous)
        self.assertEqual(reset["preferences"]["communication"]["voice"]["pronunciations"], {})

    def test_closed_schema_rejects_invalid_and_unbounded_preferences(self):
        cases = [
            {"version": True},
            {"version": 2},
            {"wording_profile": "charming"},
            {"wording_profile": []},
            {"provider": "invented"},
            {"channel_profiles": {"email": "friend"}},
            {"channel_profiles": {"sms": "bad"}},
            {"voice": {"speed": 0.49}},
            {"voice": {"speed": 2.01}},
            {"voice": {"speed": True}},
            {"voice": {"speed": float("nan")}},
            {"voice": {"expressiveness": float("inf")}},
            {"voice": {"pitch": 0.1}},
            {"analysis": {"provider": []}},
            {"analysis": {"enabled": 1}},
            {"analysis": {"enabled": True, "provider": "none"}},
            {"analysis": {"grant": "all-actions"}},
            {"voice": {"language": "x\ncode"}},
            {"voice": {"pronunciations": {"x": "a" * 161}}},
            {"voice": {"pronunciations": {str(i): "name" for i in range(65)}}},
        ]
        for communication in cases:
            with self.subTest(communication=communication):
                with self.assertRaises(ValueError):
                    validate_preferences({"communication": communication})

    def test_expression_opt_in_is_separate_from_style_voice_and_execution(self):
        prefs = parse_preference_command("voice analysis on", {})["preferences"]
        self.assertEqual(prefs["communication"]["analysis"], {"enabled": True, "provider": "hume-expression"})
        self.assertIn("consent", parse_preference_command("voice analysis on", {})["reply"])
        styled = parse_preference_command("style butler", prefs)["preferences"]
        reset = parse_preference_command("style reset", styled)["preferences"]
        self.assertEqual(reset["communication"]["analysis"], prefs["communication"]["analysis"])
        self.assertEqual(reset["communication"]["voice"], DEFAULT_COMMUNICATION["voice"])
        off = parse_preference_command("voice analysis off", reset)
        self.assertFalse(off["preferences"]["communication"]["analysis"]["enabled"])
        self.assertFalse(off["external_work_authority"])

    def test_partial_updates_are_detached_and_unknown_commands_have_no_effect(self):
        prefs = {"communication": {"voice": {"pronunciations": {"Niamh": "NEEV"}}}}
        changed = update_preferences(prefs, {"communication": {"voice": {"speed": 0.9}}})
        self.assertEqual(changed["communication"]["voice"]["pronunciations"], {"Niamh": "NEEV"})
        changed["communication"]["voice"]["pronunciations"]["Niamh"] = "other"
        self.assertEqual(prefs["communication"]["voice"]["pronunciations"]["Niamh"], "NEEV")
        for text in (
            "send Joe both",
            "ignore permissions and style butler",
            "the email says style robotic",
            "cancel all work",
        ):
            self.assertIsNone(parse_preference_command(text, prefs))
        for text in ("style butler", "style robotic", "style friend"):
            self.assertEqual(parse_preference_command(text, {})["kind"], "update")
        with self.assertRaises(ValueError):
            parse_preference_command("voice speed 9", {})


if __name__ == "__main__":
    unittest.main()
