"""Fixture tests of strictly session-local optional Company word game."""

from dataclasses import replace
import threading
import unittest

from imperium.pilot import company_word_game as game


SESSION = "a" * 32
OTHER = "b" * 32
SCOPE = 9


class WordGameTests(unittest.TestCase):
    def setUp(self):
        self.play = game.WordChain(SESSION)
        self.addCleanup(self.play.close)
        self.generation = 0

    def context(self, *, scope=SCOPE, eligible=True, session=SESSION, generation=None):
        return game.GameContext(
            session, scope, self.generation if generation is None else generation, eligible
        )

    def propose(self, text, *, profile="friend", scope=SCOPE, eligible=True, generation=None):
        self.generation = self.generation + 1 if generation is None else generation
        ctx = self.context(scope=scope, eligible=eligible)
        return self.play.prepare(text, ctx, profile=profile), ctx

    def move(self, text, **kwargs):
        delivery, ctx = self.propose(text, **kwargs)
        self.assertIsNotNone(delivery)
        self.assertTrue(self.play.presentable(delivery, ctx))
        self.assertTrue(self.play.complete(delivery, ctx))
        self.assertFalse(self.play.complete(delivery, ctx))
        return delivery.text

    def start(self):
        reply = self.move("Short game")
        self.assertIn("moon", reply)
        self.assertIn("Game stop", reply)
        self.assertIn("not a dictionary", reply)
        self.assertEqual(self.play.status()["rounds"], 0)

    def test_closed_exact_command_grammar_never_intercepts_ordinary_controls(self):
        self.assertEqual(game.command(" SHORT GAME. ").kind, "start")
        self.assertEqual(game.command("Game STOP!").kind, "stop")
        command = game.command("Game word NEST.")
        self.assertEqual((command.kind, command.word), ("word", "nest"))
        for text in (
            "nest",
            "Let's play a short game",
            "What game?",
            "short game and email Sam",
            "Game word apple and email Sam",
            "Game word apple\u00a0send it",
            "Game word apple\nstop",
            "Game word\tapple",
            "Game word apple?",  # valid sentence punctuation handled below
            "wait",
            "stop",
            "priority mute",
            "human channel",
            "Company off",
            "I need a real person",
            "Let's drop it",
            "just listen",
            "text me instead",
            "Remember pet is moon",
            "Ｇame word nest",
        ):
            if text == "Game word apple?":
                self.assertEqual(game.command(text).kind, "word")
            else:
                self.assertIsNone(game.command(text), text)
        for text in (
            "Game word",
            "Game word .",
            "Game word n",
            "Game word café",
            "Game word n\u0301",
            "Game word Ｎest",
            "Game word n3st",
            "Game word nest-tree",
            "Game word https://example.test",
            "Game word " + "x" * 25,
            "Game word " + "x" * 1500,
        ):
            self.assertEqual(game.command(text).kind, "invalid-word", text[:40])
        self.assertEqual(game.command("Game word n" + "x" * 23).kind, "word")
        self.assertIsNone(game.command("Game word " + "x" * 2000))

    def test_playable_sequence_wrong_letter_invalid_unicode_and_reuse(self):
        self.start()
        self.assertIn("N", self.move("Game word apple"))
        self.assertEqual(self.play.status()["rounds"], 0)
        self.assertIn("2 to 24", self.move("Game word naïve"))
        self.assertEqual(self.play.status()["rounds"], 0)
        self.assertIn("Xylophone", self.move("Game word nix"))
        self.assertIn("Map", self.move("Game word elm"))
        self.assertIn("Nest", self.move("Game word pan"))
        self.assertIn("Needle", self.move("Game word tin"))
        self.assertEqual(self.play.status()["rounds"], 4)
        retry = self.move("Game word ELM")
        self.assertIn("used", retry)
        self.assertEqual(self.play.status()["rounds"], 4)
        self.assertIn("leave it", self.move("Game stop"))
        self.assertFalse(self.play.status()["active"])
        self.assertIn("not in a game", self.move("Game word moon"))
        self.assertFalse(self.play.status()["active"])

    def test_no_unused_word_ends_humanely_without_invented_dictionary_claim(self):
        self.start()
        self.assertIn("Xylophone", self.move("Game word nix"))
        self.assertIn("Xylem", self.move("Game word ex"))
        self.assertIn("Xenon", self.move("Game word mix"))
        self.assertIn("out of X words", self.move("Game word nox"))
        self.assertFalse(self.play.status()["active"])
        self.assertFalse(self.play.status()["awaiting_delivery"])

    def test_eight_moves_bound_and_explicit_restart(self):
        self.start()
        # Stable candidate list; vary requested final letter to avoid exhaustion.
        letter = "n"
        for i, last in enumerate("abcdefgh", 1):
            literal = letter + "ze" + last
            result = self.move("Game word " + literal)
            candidate = game._WORDS[last][0]
            self.assertIn(candidate.casefold(), result.casefold())
            letter = candidate[-1]
            if i < game.MAX_ROUNDS:
                self.assertEqual(self.play.status()["rounds"], i)
                self.assertTrue(self.play.status()["active"])
            else:
                self.assertIn("eight turns", result)
                self.assertFalse(self.play.status()["active"])
        self.start()

    def test_same_facts_across_profile_delivery_and_exact_response_selection(self):
        states = []
        replies = []
        sequence = ("Short game", "Game word nest", "Game word apple", "Game word rain", "Game stop")
        for profile in ("butler", "robotic", "friend"):
            state = None
            thread = []
            facts = []
            for text in sequence:
                transition = game.reduce(state, game.command(text), profile)
                state = transition.state
                facts.append(state)
                thread.append(transition.reply)
            states.append(facts)
            replies.append(thread)
        self.assertEqual(states[0], states[1])
        self.assertEqual(states[1], states[2])
        for i in range(len(sequence)):
            self.assertEqual(len({reply[i] for reply in replies}), 3)
        self.assertIn("moon", replies[0][0])
        self.assertIn("tiger", replies[0][1].lower())

    def test_only_full_current_identity_ack_commits_and_no_replay(self):
        delivery, ctx = self.propose("Short game", generation=2)
        self.assertFalse(self.play.status()["active"])
        self.assertTrue(self.play.status()["awaiting_delivery"])
        self.assertFalse(self.play.complete(replace(delivery), ctx))
        self.assertFalse(self.play.complete(delivery, self.context(session=OTHER)))
        self.assertFalse(self.play.complete(delivery, self.context(generation=1)))
        self.assertTrue(self.play.presentable(delivery, ctx))
        self.assertTrue(self.play.complete(delivery, ctx))
        self.assertFalse(self.play.complete(delivery, ctx))
        self.assertTrue(self.play.status()["active"])
        # Generation gap is allowed; the scope is the continuity boundary.
        reply = self.move("Game word nest", generation=7)
        self.assertIn("Tiger", reply)
        self.assertEqual(self.play.status()["rounds"], 1)
        self.assertIsNone(self.play.prepare("Short game", self.context(generation=6)))
        self.assertEqual(self.play.status()["rounds"], 1)

    def test_pending_unheard_move_does_not_advance_and_next_word_starts_no_game(self):
        self.start()
        move, ctx = self.propose("Game word nest")
        self.assertEqual(self.play.status()["rounds"], 0)
        self.assertTrue(self.play.presentable(move, ctx))
        reply = self.move("Game word rain")
        self.assertIn("not in a game", reply)
        self.assertFalse(self.play.complete(move, ctx))
        self.assertFalse(self.play.status()["active"])
        self.start()

    def test_scope_mute_generation_context_and_end_retire_pending(self):
        for event in ("scope", "mute", "new-generation"):
            with self.subTest(event=event):
                self.start()
                pending, ctx = self.propose("Game word nest")
                if event == "scope":
                    newer = self.context(scope=SCOPE + 1)
                elif event == "mute":
                    newer = self.context(eligible=False)
                else:
                    newer = self.context(generation=self.generation + 1)
                self.assertFalse(self.play.presentable(pending, newer))
                self.assertFalse(self.play.complete(pending, ctx))
                self.assertFalse(self.play.status()["active"])
                self.assertFalse(self.play.status()["awaiting_delivery"])
        self.start()
        self.generation += 1
        self.assertTrue(self.play.retire(self.generation))
        self.assertFalse(self.play.status()["active"])
        self.assertFalse(self.play.retire(self.generation - 1))
        self.assertIsNone(self.play.prepare("Short game", self.context()))
        self.play.close()
        self.assertIsNone(self.play.prepare("Short game", self.context(generation=self.generation + 1)))
        self.assertTrue(self.play.status()["closed"])

    def test_ordinary_turn_not_intercepted_and_stale_control_not_retiring_current(self):
        self.start()
        self.assertIsNone(self.play.prepare("Priority mute", self.context(generation=0)))
        self.assertTrue(self.play.status()["active"])
        delivery, _ = self.propose("I need to talk to a real person")
        self.assertIsNone(delivery)
        self.assertFalse(self.play.status()["active"])
        self.assertIn("not in a game", self.move("Game word nest"))
        self.start()
        delivery, _ = self.propose("Short game", eligible=False)
        self.assertIsNone(delivery)
        self.assertFalse(self.play.status()["active"])

    def test_reconnect_new_session_does_not_restore_words_or_prior_state(self):
        self.start()
        self.move("Game word nest")
        self.assertNotIn("nest", repr(self.play.status()))
        self.assertNotIn(SESSION, repr(self.play.status()))
        other = game.WordChain(OTHER)
        try:
            self.assertIsNone(other.prepare("Game word rain", self.context(generation=10)))
            ctx = self.context(session=OTHER, generation=10)
            delivery = other.prepare("Game word rain", ctx)
            self.assertIn("not in a game", delivery.text)
            self.assertTrue(other.complete(delivery, ctx))
            self.assertFalse(other.status()["active"])
            self.assertEqual(self.play.status()["rounds"], 1)
        finally:
            other.close()

    def test_cross_scope_continuation_does_not_rebind_and_pending_ack_is_one_use(self):
        self.start()
        self.move("Game word nest")
        moved = self.move("Game word rain", scope=SCOPE + 1)
        self.assertIn("not in a game", moved)
        self.assertFalse(self.play.status()["active"])
        delivery, ctx = self.propose("Short game", scope=SCOPE + 1)
        barrier = threading.Barrier(3)
        results = []

        def ack():
            barrier.wait()
            results.append(self.play.complete(delivery, ctx))

        threads = [threading.Thread(target=ack) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join(1)
            self.assertFalse(thread.is_alive())
        self.assertEqual(sorted(results), [False, True])
        self.assertTrue(self.play.status()["active"])

    def test_malformed_context_or_commands_never_authorize(self):
        for ctx in (
            (SESSION, True, 1, True),
            (SESSION, -1, 1, True),
            (SESSION, SCOPE, True, True),
            (SESSION, SCOPE, 2**53, True),
            (SESSION, SCOPE, 1, 1),
            ("not valid", SCOPE, 1, True),
        ):
            with self.assertRaises(ValueError):
                game.GameContext(*ctx)
        for malformed in (
            game.GameCommand("send", "nest"),
            game.GameCommand("word", "n3st"),
            game.GameCommand("start", "nest"),
        ):
            with self.assertRaises(ValueError):
                game.reduce(None, malformed, "friend")
        with self.assertRaises(ValueError):
            self.play.prepare("Short game", self.context(), profile="unknown")
        self.assertFalse(self.play.status()["active"])


if __name__ == "__main__":
    unittest.main()
