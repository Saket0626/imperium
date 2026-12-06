#pragma once
#include "a1_imu.h"
#include "sample_profile.h"
#include <stddef.h>
static_assert(VANCE_DIGIT >= 1 && VANCE_DIGIT <= 5, "Select a thumb-through-little build.");
// Byte encoding is explicit and independent of compiler structure packing.
inline void putLE(uint8_t *p, uint32_t v, size_t count) {
  for (size_t i = 0; i < count; ++i) { p[i] = static_cast<uint8_t>(v); v >>= 8; }
}
inline void encodeSample(uint8_t (&out)[20], uint16_t seq, uint32_t ms, const RawMotion &m) {
  out[0] = Profile::motionVersion; out[1] = VANCE_DIGIT;
  putLE(out + 2, seq, 2);
  putLE(out + 4, ms, 4);
  for (unsigned i = 0; i < 3; ++i) {
    putLE(out + 8 + 2 * i, static_cast<uint16_t>(m.accel[i]), 2);
    putLE(out + 14 + 2 * i, static_cast<uint16_t>(m.gyro[i]), 2);
  }
}

