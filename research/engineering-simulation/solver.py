"""Bounded offline engineering sandbox: explicit assumptions and verified results.

Research demonstrator, not a general FEA package or physical-safety verdict.
No model execution, arbitrary code, provider requests, device control or CAD mutation.
"""

import argparse
from copy import deepcopy
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path


VERSION = "vance-engineering-sandbox-v1"


def _exact(value, keys):
    if type(value) is not dict or set(value) != set(keys):
        raise ValueError("incomplete or unknown scenario fields")


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("invalid integer parameter")
    return value


def _number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError("nonfinite or out-of-sandbox parameter")
    return Fraction(str(value))


def _digest(scenario):
    return hashlib.sha256(
        json.dumps(scenario, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _rate(value):
    return {"rpm": float(value), "exact_ratio": [value.numerator, value.denominator]}


def planetary(scenario):
    """Rigid coaxial ideal planetary kinematics, with explicit prescribed inputs."""
    _exact(scenario, ("schema", "kind", "geometry", "drive", "duration_s", "frames"))
    geometry, drive = scenario["geometry"], scenario["drive"]
    _exact(geometry, ("sun_teeth", "planet_teeth", "ring_teeth", "planet_count", "module_mm"))
    _exact(drive, ("sun_rpm", "ring_rpm"))
    ns = _integer(geometry["sun_teeth"], 12, 180)
    np_ = _integer(geometry["planet_teeth"], 12, 180)
    nr = _integer(geometry["ring_teeth"], 36, 540)
    count = _integer(geometry["planet_count"], 2, 6)
    module = _number(geometry["module_mm"], 0.1, 10)
    if nr != ns + 2 * np_ or (ns + nr) % count:
        raise ValueError("incompatible coaxial tooth counts or equally spaced planet phasing")
    # This pitch-circle clearance check is not a tooth/contact/collision solver.
    orbit = (ns + np_) * module / 2000
    radii = [teeth * module / 2000 for teeth in (ns, np_, nr)]
    if 2 * float(orbit) * math.sin(math.pi / count) <= 2 * float(radii[1]):
        raise ValueError("overlapping ideal planet pitch circles")
    sun = _number(drive["sun_rpm"], -600, 600)
    ring = _number(drive["ring_rpm"], -600, 600)
    duration = _number(scenario["duration_s"], 0.1, 15)
    frames = _integer(scenario["frames"], 2, 121)
    carrier = (ns * sun + nr * ring) / (ns + nr)
    planet = carrier - Fraction(ns, np_) * (sun - carrier)
    # Independent mesh constraints in the carrier-relative reference frame.
    external = ns * (sun - carrier) + np_ * (planet - carrier)
    internal = nr * (ring - carrier) - np_ * (planet - carrier)
    if external or internal:
        raise ArithmeticError("kinematic reference constraint failed")
    scene = []
    for i in range(frames):
        t = duration * Fraction(i, frames - 1)
        carrier_radians = math.radians(float(carrier * 6 * t))
        scene.append(
            {
                "time_s": float(t),
                "sun_angle_deg": float(sun * 6 * t),
                "ring_angle_deg": float(ring * 6 * t),
                "carrier_angle_deg": float(carrier * 6 * t),
                "planet_spin_angle_deg": float(planet * 6 * t),
                "planet_centers_m": [
                    [
                        float(orbit) * math.cos(carrier_radians + 2 * math.pi * j / count),
                        float(orbit) * math.sin(carrier_radians + 2 * math.pi * j / count),
                        0.0,
                    ]
                    for j in range(count)
                ],
            }
        )
    return {
        "model": "ideal rigid planetary speed constraints",
        "verification": "exact rational mesh-rate residuals",
        "rates": {
            "sun": _rate(sun),
            "ring": _rate(ring),
            "carrier": _rate(carrier),
            "planet_absolute": _rate(planet),
        },
        "residuals_tooth_rpm": {"external_mesh": float(external), "internal_mesh": float(internal)},
        "scene": {
            "frame": "local-right-handed-XY-Z-rotation",
            "pitch_radii_m": [float(r) for r in radii],
            "orbit_radius_m": float(orbit),
            "frames": scene,
        },
        "limitations": [
            "Pitch geometry and motion only; initial tooth contact phase not solved.",
            "No forces, torque, friction, backlash, collision, deformation, wear, manufacturing or physical validation.",
        ],
    }


def beam(scenario):
    """Small-displacement Euler-Bernoulli educational cantilever reference."""
    import numpy as np

    _exact(
        scenario,
        ("schema", "kind", "length_m", "width_m", "height_m", "young_modulus_pa", "tip_load_n", "elements"),
    )
    length = float(_number(scenario["length_m"], 0.05, 2.0))
    width = float(_number(scenario["width_m"], 0.002, 0.1))
    height = float(_number(scenario["height_m"], 0.002, 0.1))
    elastic = float(_number(scenario["young_modulus_pa"], 1e8, 3e11))
    load = float(_number(scenario["tip_load_n"], 0, 100))
    elements = _integer(scenario["elements"], 1, 32)
    if length / max(width, height) < 10:
        raise ValueError("outside slender-beam sandbox assumption")
    inertia = width * height**3 / 12
    ei = elastic * inertia
    exact_tip = -load * length**3 / (3 * ei)
    if abs(exact_tip) / length > 0.02:
        raise ValueError("outside small-displacement sandbox assumption")
    le = length / elements
    k = (
        ei
        / le**3
        * np.array(
            [
                [12, 6 * le, -12, 6 * le],
                [6 * le, 4 * le**2, -6 * le, 2 * le**2],
                [-12, -6 * le, 12, -6 * le],
                [6 * le, 2 * le**2, -6 * le, 4 * le**2],
            ]
        )
    )
    stiffness = np.zeros((2 * (elements + 1), 2 * (elements + 1)))
    for i in range(elements):
        stiffness[2 * i : 2 * i + 4, 2 * i : 2 * i + 4] += k
    force = np.zeros(stiffness.shape[0])
    force[-2] = -load
    displacement = np.zeros_like(force)
    displacement[2:] = np.linalg.solve(stiffness[2:, 2:], force[2:])
    tip = float(displacement[-2])
    slope = float(displacement[-1])
    exact_slope = -load * length**2 / (2 * ei)
    positions = np.linspace(0, length, elements + 1)
    reference = -load * positions**2 * (3 * length - positions) / (6 * ei)
    node_error = float(np.max(np.abs(displacement[::2] - reference)))
    imbalance = stiffness @ displacement - force
    force_error = float(np.max(np.abs(imbalance[2::2])))
    moment_error = float(np.max(np.abs(imbalance[3::2])))
    checks = (
        (node_error, max(1e-10, abs(exact_tip) * 1e-6)),
        (abs(slope - exact_slope), max(1e-10, abs(exact_slope) * 1e-6)),
        (force_error, max(1e-7, load * 1e-5)),
        (moment_error, max(1e-8, load * length * 1e-5)),
    )
    if not all(error <= tolerance for error, tolerance in checks):
        raise ArithmeticError("finite-element reference or equilibrium check failed")
    return {
        "model": "linear Euler-Bernoulli beam, fixed root, downward tip load",
        "verification": "independent closed-form displacement/slope and free-DOF equilibrium",
        "tip_displacement_m": tip,
        "analytic_tip_displacement_m": exact_tip,
        "tip_slope_rad": slope,
        "analytic_tip_slope_rad": exact_slope,
        "max_node_error_m": node_error,
        "max_free_force_error_n": force_error,
        "max_free_moment_error_nm": moment_error,
        "scene": {
            "frame": "local-right-handed-X-length-Y-displacement",
            "undeformed_m": [[float(x), 0.0, 0.0] for x in positions],
            "deformed_m": [
                [float(x), float(y), 0.0] for x, y in zip(positions, displacement[::2], strict=True)
            ],
        },
        "limitations": [
            "Ideal homogeneous linear material and fixed boundary; no real material identification or test.",
            "No yield/failure, shear deformation, fatigue, joints, thermal, impact or dynamic loads; not a real vehicle design approval.",
        ],
    }


def solve(scenario):
    if type(scenario) is not dict or scenario.get("schema") != VERSION:
        raise ValueError("invalid scenario schema")
    kind = scenario.get("kind")
    if kind == "planetary-kinematics":
        result = planetary(scenario)
    elif kind == "beam-linear-static":
        result = beam(scenario)
    else:
        raise ValueError("unsupported declared solver")
    return {
        "schema": VERSION,
        "scenario_sha256": _digest(scenario),
        "scenario": deepcopy(scenario),
        "kind": kind,
        "evidence_class": "reference-checked-local-sandbox",
        "physical_validation": False,
        "vehicle_or_safety_approval": False,
        "external_effects": 0,
        "result": result,
    }


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate scenario key")
        result[key] = value
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.scenario.stat().st_size > 16384:
        raise ValueError("scenario file exceeds bound")
    result = solve(json.loads(args.scenario.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique))
    with args.output.open("x", encoding="utf8") as out:
        json.dump(result, out, indent=2, allow_nan=False)
    print(f"Verified bounded local reference checks: {result['kind']}; no physical validation")


if __name__ == "__main__":
    main()
