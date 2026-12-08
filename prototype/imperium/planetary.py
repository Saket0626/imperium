"""Exact speed constraints shared by VANCE chat and the local gear workbench."""

from fractions import Fraction


# A5 reference assembly, ordered sun, planet, ring. The workbench's independent
# geometry fixture and its renderer are checked against this reference.
A5_TEETH = (18, 18, 54)


def planetary_rates(sun_teeth, planet_teeth, ring_teeth, sun_rpm, ring_rpm):
    sun, ring = Fraction(sun_rpm), Fraction(ring_rpm)
    carrier = (sun_teeth * sun + ring_teeth * ring) / (sun_teeth + ring_teeth)
    planet = carrier - Fraction(sun_teeth, planet_teeth) * (sun - carrier)
    external = sun_teeth * (sun - carrier) + planet_teeth * (planet - carrier)
    internal = ring_teeth * (ring - carrier) - planet_teeth * (planet - carrier)
    if external or internal:
        raise ArithmeticError("kinematic reference constraint failed")
    return carrier, planet, external, internal
