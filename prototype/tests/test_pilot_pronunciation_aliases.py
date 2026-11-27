"""Pure literal-name planning and receipt-coordinate rendering."""

from unittest import TestCase

from imperium.pilot.local_speech import MAX_TEXT
from imperium.pilot.pronunciation_aliases import (
    Alias,
    MAX_RANGE,
    PronunciationConflict,
    aliases_for,
    render_range,
    spoken_reference,
)


class PronunciationAliasTests(TestCase):
    def test_exact_multilingual_original_offsets_and_no_recursive_alias(self):
        text = "🚀 Zoë met JOSE\u0301 Luis and 李明. José met Zoë."
        saved = {
            "Zoë": "ZOH ee",
            "José": "ho ZAY",
            "José Luis": "ho ZAY loo EES",
            "李明": "Lee Ming",
            "Lee Ming": "wrong",
        }
        spans = aliases_for(text, saved)
        self.assertEqual(
            [text[a.start : a.end] for a in spans], ["Zoë", "JOSE\u0301 Luis", "李明", "José", "Zoë"]
        )
        self.assertEqual(spans[0], Alias(2, 5, "ZOH ee"))
        self.assertEqual(
            render_range(text, spans, 0, len(text)),
            "🚀 ZOH ee met ho ZAY loo EES and Lee Ming. ho ZAY met ZOH ee.",
        )
        self.assertEqual(spoken_reference(text, spans), render_range(text, spans, 0, len(text)))
        # A guide which coincides with another saved name must not recurse.
        self.assertEqual(render_range(text, spans, spans[2].start, spans[2].end), "Lee Ming")

    def test_canonical_casefold_expansions_are_complete_original_clusters(self):
        text = "Straße, STRASSE, И́ра and 가 / 가. İpek, Ipek."
        aliases = aliases_for(
            text,
            {
                "Straße": "shtrah seh",
                "И́ра": "EE rah",
                "가": "gah",
                "İpek": "ee peck",
                "Ipek": "eye peck",
                "s": "wrong",
            },
        )
        self.assertEqual(
            [text[a.start : a.end] for a in aliases], ["Straße", "STRASSE", "И́ра", "가", "가", "İpek", "Ipek"]
        )
        self.assertEqual(len({a.guide for a in aliases[-2:]}), 2)
        self.assertEqual(aliases_for("Jose\u0301 and S\u0301", {"Jose": "wrong", "S": "wrong"}), ())

    def test_original_decomposed_name_beyond_range_limit_is_not_substituted(self):
        text = "각" * 80
        self.assertGreater(len(text), MAX_TEXT)
        self.assertEqual(aliases_for(text, {"각" * 80: "gah"}), ())

    def test_identifier_email_url_and_compound_boundaries(self):
        text = "José. José! José-Luis, José's, José’s, José_2, Josél, user.José@example.test, José@example.test, https://José.test, a/José, a\\José, José.test."
        aliases = aliases_for(text, {"José": "ho ZAY"})
        self.assertEqual(len(aliases), 2)
        self.assertEqual([text[a.start : a.end] for a in aliases], ["José", "José"])
        self.assertIn("José@example.test", render_range(text, aliases, 0, len(text)))

    def test_conflicting_duplicates_and_crossing_names_fail_closed_only_when_matched(self):
        for aliases, text in (
            ({"José": "ho ZAY", "JOSE\u0301": "different"}, "José arrived."),
            ({"Straße": "one", "STRASSE": "two"}, "Straße arrived."),
            ({"Mary Jane": "one", "Jane Doe": "two"}, "Mary Jane Doe arrived."),
        ):
            with self.subTest(text=text):
                with self.assertRaises(PronunciationConflict):
                    aliases_for(text, aliases)
                self.assertEqual(aliases_for("No name here.", aliases), ())
        self.assertEqual(aliases_for("José!", {"José": "ho ZAY", "JOSÉ": "ho ZAY"}), (Alias(0, 4, "ho ZAY"),))

    def test_longest_contained_match_and_boundaries_do_not_depend_on_dict_order(self):
        rules = {"Ada": "AY duh", "Ada Lovelace": "AY duh luv lace", "Lovelace": "luv lace"}
        text = "Ada Lovelace met Ada."
        expected = (Alias(0, 12, "AY duh luv lace"), Alias(17, 20, "AY duh"))
        self.assertEqual(aliases_for(text, rules), expected)
        self.assertEqual(aliases_for(text, dict(reversed(list(rules.items())))), expected)

    def test_rendered_range_cannot_split_alias_or_exceed_media_bound(self):
        text = "x " * 70 + "José" + " arrives."
        spans = aliases_for(text, {"José": "a" * 70})
        alias = spans[0]
        self.assertEqual(MAX_RANGE, MAX_TEXT)
        for start, end in (
            (0, len(text)),
            (alias.start + 1, len(text)),
            (0, alias.end - 1),
            (True, 4),
            (-1, 3),
            (1, len(text) + 1),
        ):
            with self.subTest(start=start, end=end):
                with self.assertRaises(ValueError):
                    render_range(text, spans, start, end)
        self.assertEqual(render_range(text, spans, alias.start, alias.end), "a" * 70)
        self.assertEqual(render_range(text, spans, 0, alias.start), text[: alias.start])
        self.assertEqual(render_range(text, spans, alias.start, len(text)), "a" * 70 + " arrives.")
        self.assertEqual(render_range(text, (), 0, len(text)), text)

    def test_bounds_and_legacy_invalid_rules_do_not_change_unmatched_text(self):
        self.assertEqual(aliases_for("Zoë met Ava", {"Zoë": "<speak>", "Ava!": "AH vah"}), ())
        text = " ".join(["Ada"] * 30)
        self.assertEqual(len(aliases_for(text, {"Ada": "A"})), 24)
        spans = aliases_for(text, {"Ada": "A" * 160})
        self.assertEqual(len(spans), 5)
        self.assertEqual(sum(len(a.guide) - (a.end - a.start) for a in spans), 785)
        for a in spans:
            self.assertEqual(render_range(text, spans, a.start, a.end), a.guide)
        with self.assertRaises(ValueError):
            render_range("Ada", (Alias(0, 3, "<invalid>"),), 0, 3)
