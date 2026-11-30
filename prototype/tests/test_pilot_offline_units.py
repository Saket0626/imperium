"""Bounded offline everyday conversions with independently pinned factors."""

from decimal import Context, Decimal, ROUND_DOWN, localcontext
from fractions import Fraction
import unittest

from imperium.pilot import offline_units as units


class OfflineUnitTests(unittest.TestCase):
    def result(self, text, profile="friend"):
        return units.answer(text, {"communication": {"wording_profile": profile}}, channel="voice")

    def assert_reply(self, text, expected, approximate=False):
        r = self.result(text)
        self.assertEqual(r.route, units.ROUTE, text)
        self.assertEqual(r.text, expected, text)
        self.assertEqual(r.sources[0]["version"], units.VERSION, text)
        self.assertEqual(r.sources[0]["approximate_display"], approximate, text)
        return r

    def test_known_reference_factors_and_natural_whole_utterances(self):
        for text, expected in (
            ("Convert 12 inches to cm.", "12 inches is 30.48 centimeters."),
            ("How many centimeters are in five inches?", "5 inches is 12.7 centimeters."),
            ("How many centimeters are there in an inch?", "1 inch is 2.54 centimeters."),
            ("how many feet is one yard?", "1 yard is 3 feet."),
            ("Convert 1 mile to meters", "1 mile is 1609.344 meters."),
            ("12in in cm", "12 inches is 30.48 centimeters."),
            ("Could you please convert 1 lb into kilograms?", "1 pound is 0.45359237 kilograms."),
            ("what's 1 avoirdupois ounce in grams?", "1 avoirdupois ounce is 28.349523125 grams."),
            ("Convert 1 metric tonne to kg", "1 metric tonne is 1000 kilograms."),
            ("1 U.S. short ton in kg", "1 U.S. short ton is 907.18474 kilograms."),
            ("1 imperial long ton in kilograms", "1 imperial long ton is 1016.0469088 kilograms."),
            ("convert 1 U.S. liquid gallon to L", "1 U.S. liquid gallon is 3.785411784 liters."),
            ("1 US liquid pint to mL", "1 U.S. liquid pint is 473.176473 milliliters."),
            ("1 US liquid quart in ml", "1 U.S. liquid quart is 946.352946 milliliters."),
            ("Convert 1 US fluid ounce to milliliters", "1 U.S. fluid ounce is 29.5735295625 milliliters."),
            ("1 U.S. customary cup in milliliters", "1 U.S. customary cup is 236.5882365 milliliters."),
            ("1 imperial gallon to liters", "1 imperial gallon is 4.54609 liters."),
            ("1 imperial fluid ounce to ml", "1 imperial fluid ounce is 28.4130625 milliliters."),
            ("1 imperial pint to ml", "1 imperial pint is 568.26125 milliliters."),
            ("1 imperial quart to ml", "1 imperial quart is 1136.5225 milliliters."),
            ("How many ml in one metric cup (250 mL)?", "1 250-milliliter measuring cup is 250 milliliters."),
            ("5 cm³ to millilitres", "5 cubic centimeters is 5 milliliters."),
            ("convert .25 m3 to liters", " .25 cubic meters is 250 liters.".strip()),
            ("convert twenty-three meters into cm", "23 meters is 2300 centimeters."),
            ("convert +0.100 kg to g", " +0.100 kilograms is 100 grams.".strip()),
        ):
            with self.subTest(text=text):
                self.assert_reply(text, expected)

    def test_affine_absolute_temperature_and_boundary(self):
        for text, expected in (
            ("32°F in Celsius", "For absolute temperature, 32 degrees Fahrenheit is 0 degrees Celsius."),
            ("-40 °C in °F", "For absolute temperature, -40 degrees Celsius is -40 degrees Fahrenheit."),
            (
                "convert negative forty degrees Fahrenheit to degrees Celsius",
                "For absolute temperature, -40 degrees Fahrenheit is -40 degrees Celsius.",
            ),
            (
                "convert -459.67 degrees Fahrenheit to K",
                "For absolute temperature, -459.67 degrees Fahrenheit is 0 kelvins.",
            ),
            ("0 kelvins in Celsius", "For absolute temperature, 0 kelvins is -273.15 degrees Celsius."),
            (
                "273.15 kelvins to Fahrenheit",
                "For absolute temperature, 273.15 kelvins is 32 degrees Fahrenheit.",
            ),
            (
                "convert 33.8 °F to °C",
                "For absolute temperature, 33.8 degrees Fahrenheit is 1 degree Celsius.",
            ),
        ):
            self.assert_reply(text, expected)
        self.assert_reply(
            "0 °F to °C",
            "For absolute temperature, 0 degrees Fahrenheit is about -17.7777777778 degrees Celsius.",
            True,
        )
        for text in ("-0.000001 K in °C", "-273.150000000001 °C in °F", "-459.670000000001 °F in K"):
            r = self.result(text)
            self.assertEqual(r.route, units.CLARIFY)
            self.assertIn("below absolute zero", r.text)

    def test_precision_rounding_nonzero_and_independent_decimal_context(self):
        for text, expected, approx in (
            ("1 cm to inches", "1 centimeter is about 0.393700787402 inches.", True),
            ("5 kg in lb", "5 kilograms is about 11.0231131092 pounds.", True),
            (
                "0.000000000001 mm in kilometers",
                "0.000000000001 millimeters is 0.000000000000000001 kilometers.",
                False,
            ),
            ("1.234567890125 m in m", "1.234567890125 meters is about 1.23456789012 meters.", True),
            ("1.234567890135 m in m", "1.234567890135 meters is about 1.23456789014 meters.", True),
            ("0 kg to grams", "0 kilograms is 0 grams.", False),
            ("1.0001 meters in meters", "1.0001 meters is 1.0001 meters.", False),
        ):
            with self.subTest(text=text), localcontext(Context(prec=2, rounding=ROUND_DOWN)):
                self.assert_reply(text, expected, approx)
        # Independent rational check for all linear pair directions; no float
        # math, including terminating vs recurring results and extreme scales.
        for source in units.UNITS:
            for target in units.UNITS:
                if source.factor is None or target.factor is None or source.dimension != target.dimension:
                    continue
                for value in (
                    Decimal("0"),
                    Decimal("1"),
                    Decimal("0.000000000001"),
                    Decimal("999999999999.999999999999"),
                ):
                    actual, approximate = units._convert(value, source, target)
                    exact = Fraction(value) * Fraction(source.factor) / Fraction(target.factor)
                    difference = abs(Fraction(actual) - exact)
                    self.assertEqual(approximate, difference != 0, (source.id, target.id, value))
                    if exact:
                        self.assertNotEqual(actual, 0)
                        self.assertLessEqual(difference / abs(exact), Fraction(5, 10**12))

    def test_ambiguity_and_unsupported_no_guessed_numbers(self):
        for text, reason in (
            ("Convert 1 gallon to liters", "U.S. liquid gallons or imperial gallons"),
            ("1 US gallon in liters", "U.S. liquid gallons or imperial gallons"),
            ("2 cups in ml", "U.S. customary cups"),
            ("convert 1 metric cup to mL", "250 mL"),
            ("1 ton in kg", "metric tonnes"),
            ("1 oz in grams", "avoirdupois ounces"),
            ("convert 1 fluid ounce to milliliters", "U.S. or imperial fluid ounces"),
            ("50 C to fahrenheit", "degrees Celsius"),
            ("2 teaspoons to ml", "measuring-spoon standard"),
            ("1 kg to liters", "different kinds"),
            ("-2 cm to inches", "nonnegative"),
        ):
            r = self.result(text)
            self.assertEqual(r.route, units.CLARIFY, text)
            self.assertIn(reason, r.text)
            self.assertEqual(r.sources, ())
        for text in (
            "convert 10 USD to EUR",
            "convert 1 ML to L",
            "convert 1 Mm to mm",
            "convert 1 liter to milligrams using density",
            "convert 2 g/s to kilograms/minute",
            "convert 5 mg to grams for my medication",
            "calculate a dose and convert 1 mg to g",
            "convert 10 liters to gallons for oxygen supply",
            "convert 4 °C difference to degrees Fahrenheit",
            "convert 1 gallon to liters and send it",
            "Convert 1.5 m to cm. Then email Joe",
            "convert 1 inch to centimeters\nthen start work",
            "convert 1e3 mm to m",
            "convert 01 kg to g",
            "convert 1234567890123 mm to cm",
            "convert 1,000 mm to cm",
            "convert 2.1234567890123 m to cm",
            "how many ml is half a cup",
            "how many cm is 1 1/2 inches",
            "convert 5 feet 4 inches to cm",
            "convert NaN kg to grams",
        ):
            r = self.result(text)
            self.assertEqual(r.route, units.UNSUPPORTED, text)
            self.assertEqual(r.sources, ())
        for text in (
            "What's the time?",
            "How many books are in the library?",
            "I feel lonely",
            "Convert this file into PDF",
            "",
        ):
            self.assertIsNone(self.result(text), text)

    def test_wording_and_provenance_no_literal_numbers_retained(self):
        text = "convert 7.125 inches to centimeters"
        results = [self.result(text, p) for p in ("friend", "butler", "robotic")]
        self.assertEqual(len({r.text for r in results}), 3)
        self.assertTrue(all("7.125 inches" in r.text and "18.0975 centimeters" in r.text for r in results))
        self.assertTrue(all(r.sources == results[0].sources for r in results))
        meta = results[0].sources[0]
        self.assertEqual(meta["source_factor"], "0.0254")
        self.assertEqual(meta["target_factor"], "0.01")
        self.assertEqual(meta["source_definition"], units.HB44)
        self.assertNotIn("7.125", repr(meta))
        timing = {}
        units.record_timing(timing, results[0])
        self.assertEqual(timing["reply_route"], units.VERSION + ":" + units.ROUTE)
        self.assertEqual(timing["fact_sources"], [meta])
        t = self.result("32 °F in °C").sources[0]
        self.assertEqual(t["equation"], "affine-temperature")
        self.assertEqual(t["source_definition"], units.TEMP)
        self.assertIsNone(t["source_factor"])


if __name__ == "__main__":
    unittest.main()
