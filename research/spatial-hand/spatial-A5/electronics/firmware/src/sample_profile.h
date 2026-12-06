#pragma once
#include <stdint.h>
#ifndef VANCE_FAST_INDEX
#define VANCE_FAST_INDEX 0
#endif

namespace Profile {
constexpr bool fast = VANCE_FAST_INDEX != 0;
static_assert(!fast || VANCE_DIGIT == 2, "Fast link profile is a one-index bench experiment");
constexpr uint8_t motionVersion = fast ? 3 : 2;
constexpr uint8_t odrAndRange = fast ? 0x48 : 0x38;  // 104 / 52 Hz; range bits unchanged.
constexpr uint16_t pulseMultiplier = fast ? 2 : 1;
constexpr uint8_t connMin = fast ? 6 : 12; // Units of 1.25 ms; negotiated by the central.
constexpr uint8_t connMax = fast ? 12 : 24;
}

