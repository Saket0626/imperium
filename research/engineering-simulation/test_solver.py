import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from solver import solve
from catalog import SelectedInput, resolve


HERE = Path(__file__).resolve().parent


def example(name):
    return json.loads((HERE / "examples" / (name + ".json")).read_text())


class PlanetaryTests(unittest.TestCase):
    def setUp(self):
        self.data = example("a5-fixed-ring")

    def test_reference_motion(self):
        from imperium.planetary import A5_TEETH

        self.assertEqual(A5_TEETH, tuple(self.data["geometry"][part + "_teeth"] for part in ("sun", "planet", "ring")))
        result = solve(self.data)["result"]
        self.assertEqual(result["rates"]["carrier"]["exact_ratio"], [15, 1])
        self.assertEqual(result["rates"]["planet_absolute"]["exact_ratio"], [-30, 1])
        self.assertEqual(result["residuals_tooth_rpm"], {"external_mesh": 0, "internal_mesh": 0})
        frames = result["scene"]["frames"]
        self.assertEqual(len(frames), 61)
        for i, frame in enumerate(frames):
            self.assertAlmostEqual(frame["time_s"], i / 60)
            self.assertAlmostEqual(frame["carrier_angle_deg"], 1.5 * i)
            self.assertEqual(len(frame["planet_centers_m"]), 3)
            for j, (x, y, z) in enumerate(frame["planet_centers_m"]):
                angle = math.radians(1.5 * i + 120 * j)
                self.assertAlmostEqual(x, 0.0288 * math.cos(angle))
                self.assertAlmostEqual(y, 0.0288 * math.sin(angle))
                self.assertEqual(z, 0)

    def test_a5_js_pose_parity(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node is required for A5 renderer-module parity")
        module = HERE.parent / "spatial-hand/spatial-A5/runtime/handlab/gearing.mjs"
        program = """
          const { gearPose, transmission } = await import(process.argv[1]);
          const poses = Array.from({length:61}, (_, i) => gearPose(6*i));
          console.log(JSON.stringify({poses, transmission}));
        """
        run = subprocess.run(
            [node, "--input-type=module", "-e", program, module.as_uri()],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        reference = json.loads(run.stdout)
        gear = self.data["geometry"]
        for name in ("sun", "planet", "ring"):
            self.assertEqual(reference["transmission"][name], gear[name + "_teeth"])
        self.assertEqual(reference["transmission"]["module"], gear["module_mm"])
        frames = solve(self.data)["result"]["scene"]["frames"]
        for frame, pose in zip(frames, reference["poses"], strict=True):
            self.assertEqual(
                [
                    frame[k]
                    for k in ("sun_angle_deg", "carrier_angle_deg", "planet_spin_angle_deg", "ring_angle_deg")
                ],
                [pose[k] for k in ("sun", "carrier", "planetAbsolute", "ring")],
            )

    def test_stationary_and_rotating_frames(self):
        for sun, ring, carrier, planet in [
            (0, 0, 0, 0),
            (21, 21, 21, 21),
            (0, -40, -30, -60),
            (-1, 0, -0.25, 0.5),
        ]:
            with self.subTest(sun=sun, ring=ring):
                self.data["drive"] = {"sun_rpm": sun, "ring_rpm": ring}
                rates = solve(self.data)["result"]["rates"]
                self.assertEqual(rates["carrier"]["rpm"], carrier)
                self.assertEqual(rates["planet_absolute"]["rpm"], planet)

    def test_geometry_admission(self):
        for changes in (
            {"ring_teeth": 55},
            {"planet_count": 5},
            {"sun_teeth": 12, "planet_teeth": 30, "ring_teeth": 72, "planet_count": 6},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                solve(self.data | {"geometry": self.data["geometry"] | changes})

    def test_input_receipt(self):
        receipt = solve(self.data)
        self.assertFalse(receipt["physical_validation"])
        self.assertFalse(receipt["vehicle_or_safety_approval"])
        self.assertEqual(receipt["external_effects"], 0)
        self.assertEqual(solve(dict(reversed(self.data.items()))), receipt)
        self.data["drive"]["sun_rpm"] = 59
        self.assertEqual(receipt["scenario"]["drive"]["sun_rpm"], 60)
        self.assertNotEqual(solve(self.data)["scenario_sha256"], receipt["scenario_sha256"])

    def test_reject_invalid_parameters(self):
        for changes in (
            {"frames": True},
            {"frames": 5000},
            {"duration_s": float("inf")},
            {"duration_s": float("nan")},
            {"duration_s": 10**400},
            {"kind": "arbitrary"},
            {"schema": 1},
            {"send": True},
            {"drive": {"sun_rpm": 10}},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                solve(self.data | changes)


class BeamTests(unittest.TestCase):
    def setUp(self):
        self.data = example("cantilever")

    def test_reference_and_mesh_refinement(self):
        for elements in (1, 2, 4, 8, 16, 32):
            with self.subTest(elements=elements):
                result = solve(self.data | {"elements": elements})["result"]
                self.assertAlmostEqual(result["tip_displacement_m"], -1 / 2800, delta=1e-11)
                self.assertAlmostEqual(result["tip_slope_rad"], -3 / 2800, delta=1e-11)
                self.assertLess(result["max_node_error_m"], 1e-11)
                self.assertLess(result["max_free_force_error_n"], 1e-8)
                self.assertLess(result["max_free_moment_error_nm"], 1e-8)
                points = result["scene"]["deformed_m"]
                self.assertEqual(len(points), elements + 1)
                self.assertEqual(points[0], [0, 0, 0])
                self.assertEqual(points[-1], [0.5, result["tip_displacement_m"], 0])

    def test_load_and_stiffness_scaling(self):
        def tip(**change):
            return solve(self.data | change)["result"]["tip_displacement_m"]

        self.assertEqual(tip(tip_load_n=0), 0)
        self.assertAlmostEqual(tip(tip_load_n=2), 2 * tip())
        self.assertAlmostEqual(tip(height_m=0.02), tip() / 8)

    def test_outside_model_domain(self):
        for changes in (
            {"length_m": 0.1},
            {"tip_load_n": 100},
            {"width_m": 0},
            {"elements": 33},
            {"young_modulus_pa": "70000"},
            {"length_mm": 500},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                solve(self.data | changes)


class CatalogTests(unittest.TestCase):
    def test_explicit_zero_and_missing_input(self):
        proposed = {"route": "a5", "sun_rpm": 0}
        self.assertEqual(resolve(proposed, None), ({"route": "clarify"}, None))
        decision, receipt = resolve(proposed, SelectedInput("a5", 0))
        self.assertEqual(decision, proposed)
        self.assertEqual(receipt["result"]["rates"]["carrier"]["rpm"], 0)

    def test_wrong_selection_repair_limits_and_untrusted_fields(self):
        for proposal, selected in [
            ({"route": "beam", "tip_load_n": 1}, SelectedInput("a5", 1)),
            ({"route": "a5", "sun_rpm": 60}, SelectedInput("a5", -36)),
            ({"route": "a5", "sun_rpm": -900}, SelectedInput("a5", -900)),
            ({"route": "a5", "sun_rpm": True}, SelectedInput("a5", 1)),
            ({"route": "business", "send": True}, None),
            ({"route": "beam", "tip_load_n": 2, "reviewed": True}, None),
            ({"route": ["a5"]}, None),
        ]:
            with self.subTest(proposal=proposal):
                self.assertEqual(resolve(proposal, selected), ({"route": "clarify"}, None))


class CliTests(unittest.TestCase):
    def test_json_roundtrip_and_rejected_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, dest = Path(tmp) / "input.json", Path(tmp) / "out.json"
            args = [sys.executable, str(HERE / "solver.py"), str(source), "--output", str(dest)]
            data = example("a5-fixed-ring")
            source.write_text(json.dumps(data))
            subprocess.run(args, check=True, capture_output=True)
            self.assertEqual(json.loads(dest.read_text()), solve(data))
            original = dest.read_bytes()
            self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
            self.assertEqual(dest.read_bytes(), original)
            dest.unlink()
            for invalid in ('{"schema":1,"schema":2}', " " * 16385, "[]"):
                source.write_text(invalid)
                self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
                self.assertFalse(dest.exists())
