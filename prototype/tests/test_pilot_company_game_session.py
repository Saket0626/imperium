"""Exact host-owned temporary Company word game protocol fixtures."""

from dataclasses import replace
import unittest
from unittest.mock import patch

from imperium.pilot import company_game_session as wire


SESSION = "a" * 32
PANEL = "b" * 24
OTHER = "c" * 24
REQUEST1 = "1" * 24
REQUEST2 = "2" * 24
REQUEST3 = "3" * 24


class GamePanelSessionTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.panel = wire.PanelSession(SESSION, clock=lambda: self.now)
        self.addCleanup(self.panel.close)
        self.current = wire.HostContext(7, 9, True)

    def turn(self, text, request=REQUEST1, *, panel=PANEL, profile="friend", **extra):
        value = {
            "type": wire.TURN,
            "scope": self.current.scope,
            "generation": self.current.generation,
            "panel": panel,
            "request": request,
            "command": text,
        } | extra
        return self.panel.handle(value, self.current, profile=profile)

    @staticmethod
    def ack(frame, **changes):
        return {
            "type": wire.DISPLAYED,
            "scope": frame["scope"],
            "generation": frame["generation"],
            "panel": frame["panel"],
            "request": frame["request"],
            "game_generation": frame["game_generation"],
            "characters": len(frame["text"]),
        } | changes

    def complete(self, frame, **changes):
        return self.panel.handle(self.ack(frame, **changes), self.current, profile="friend")

    def start(self, **kwargs):
        frames = self.turn("Short game", **kwargs)
        self.assertEqual(len(frames), 1)
        self.assertIn("moon", frames[0]["text"])
        result = self.complete(frames[0])
        self.assertEqual(len(result), 1)
        self.assertTrue(result[0]["accepted"])
        self.assertTrue(result[0]["active"])
        self.assertEqual(result[0]["rounds"], 0)
        return frames[0]

    def test_same_host_generation_sequential_exact_panel_steps(self):
        initial = self.start()
        self.assertEqual(initial["game_generation"], 1)
        self.assertEqual(initial["generation"], self.current.generation)
        self.assertEqual(
            set(initial), {"type", "scope", "generation", "panel", "request", "game_generation", "text"}
        )
        step = self.turn("Game word nest", REQUEST2, profile="butler")[0]
        self.assertIn("tiger", step["text"])
        self.assertNotIn("nest", step["text"])
        self.assertEqual(step["game_generation"], 2)
        self.assertEqual(step["generation"], initial["generation"])
        self.assertEqual(self.turn("Game word rain", REQUEST3), [])
        verified = self.complete(step)[0]
        self.assertEqual(
            verified,
            {
                "type": wire.RESULT,
                "scope": 7,
                "generation": 9,
                "panel": PANEL,
                "request": REQUEST2,
                "game_generation": 2,
                "accepted": True,
                "active": True,
                "rounds": 1,
            },
        )
        self.assertEqual(self.complete(step), [])
        end = self.turn("Game stop", REQUEST3)[0]
        self.assertFalse(self.complete(end)[0]["active"])

    def test_untrusted_input_scope_permission_and_exact_wire(self):
        self.assertEqual(self.turn("Short game and send Sam a note"), [])
        self.assertEqual(self.turn("Game word apple and send Sam a note"), [])
        self.assertEqual(self.turn("priority mute"), [])
        self.assertEqual(self.turn("Short game", scope=8), [])
        self.assertEqual(self.turn("Short game", generation=7), [])
        self.assertEqual(self.turn("Short game", generation=True), [])
        self.assertEqual(self.turn("Short game", unexpected="x"), [])
        self.assertEqual(self.turn("Short game", request="bad"), [])
        self.assertEqual(self.turn("Short game", panel="bad"), [])
        self.current = replace(self.current, eligible=False)
        self.assertEqual(self.turn("Short game"), [])
        self.current = replace(self.current, eligible=True)
        self.start()

    def test_pending_short_or_forged_display_ack_never_commits(self):
        frame = self.turn("Short game")[0]
        self.assertEqual(self.complete(frame, game_generation=0), [])
        self.assertEqual(self.complete(frame, request=REQUEST2), [])
        self.assertEqual(self.complete(frame, panel=OTHER), [])
        self.assertEqual(self.complete(frame, unexpected="x"), [])
        self.assertEqual(
            self.complete(frame, characters=len(frame["text"]) - 1),
            [{"type": wire.RETIRED, "scope": 7, "generation": 9, "panel": PANEL}],
        )
        self.assertEqual(self.complete(frame), [])
        self.assertEqual(self.turn("Short game", REQUEST2), [])  # old panel cannot reopen
        reply = self.turn("Game word nest", REQUEST2, panel=OTHER)[0]
        self.assertIn("not in a game", reply["text"])
        self.assertFalse(self.complete(reply)[0]["active"])

    def test_old_panel_retire_and_ack_cannot_erase_new_same_host_binding(self):
        first = self.start()
        retire = {"type": wire.RETIRE, "scope": 7, "generation": 9, "panel": PANEL}
        self.assertEqual(
            self.panel.handle(retire, self.current, profile="friend"),
            [{"type": wire.RETIRED, "scope": 7, "generation": 9, "panel": PANEL}],
        )
        second = self.start(request=REQUEST2, panel=OTHER)
        self.assertGreater(second["game_generation"], first["game_generation"])
        self.assertEqual(self.panel.handle(retire, self.current, profile="friend"), [])
        self.assertEqual(self.complete(first), [])
        third = self.turn("Game word nest", REQUEST3, panel=OTHER)[0]
        self.assertIn("Tiger", third["text"])
        self.assertTrue(self.complete(third)[0]["active"])

    def test_actual_host_change_pending_timeout_and_no_replay(self):
        pending = self.turn("Short game")[0]
        self.current = replace(self.current, generation=10)
        self.assertEqual(
            self.panel.sync(self.current),
            {"type": wire.RETIRED, "scope": 7, "generation": 9, "panel": PANEL},
        )
        self.assertEqual(self.complete(pending), [])
        self.assertEqual(self.turn("Short game", REQUEST2), [])
        fresh = self.turn("Short game", REQUEST2, panel=OTHER)[0]
        self.now += wire.DISPLAY_TTL
        self.assertEqual(
            self.complete(fresh),
            [{"type": wire.RETIRED, "scope": 7, "generation": 10, "panel": OTHER}],
        )
        self.assertEqual(self.complete(fresh), [])
        self.assertIsNone(self.panel.sync(self.current))

    def test_current_scope_mute_and_authoritative_retire(self):
        first = self.start()
        self.current = replace(self.current, eligible=False)
        self.assertEqual(
            self.panel.sync(self.current),
            {"type": wire.RETIRED, "scope": 7, "generation": 9, "panel": PANEL},
        )
        self.assertEqual(self.complete(first), [])
        self.current = replace(self.current, scope=8, eligible=True)
        step = self.turn("Game word nest", REQUEST2, panel=OTHER)[0]
        self.assertIn("not in a game", step["text"])
        self.assertFalse(self.complete(step)[0]["active"])
        self.assertEqual(
            self.panel.retire(), {"type": wire.RETIRED, "scope": 8, "generation": 9, "panel": OTHER}
        )

    def test_closed_session_request_and_panel_bounds(self):
        with patch.object(wire, "MAX_REQUESTS", 2):
            self.start()
            step = self.turn("Game word nest", REQUEST2)[0]
            self.assertTrue(self.complete(step)[0]["active"])
            self.assertEqual(self.turn("Game word rain", REQUEST3), [])
            self.assertEqual(self.turn("Short game", REQUEST1), [])
        self.panel.close()
        self.assertEqual(self.turn("Short game", REQUEST3, panel=OTHER), [])
        self.assertIsNone(self.panel.sync(self.current))

    def test_broken_clock_retires_without_expanding_lifetime(self):
        frame = self.turn("Short game")[0]
        self.now -= 1
        self.assertEqual(
            self.complete(frame),
            [{"type": wire.RETIRED, "scope": 7, "generation": 9, "panel": PANEL}],
        )
        self.assertEqual(self.turn("Short game", REQUEST2, panel=OTHER), [])


if __name__ == "__main__":
    unittest.main()
