// UNO R3 / ATmega328P. Direct metal-to-metal thumb/index pad.
#include <Arduino.h>

const uint8_t contactPin = 2;
const unsigned long periodUs = 8000;
unsigned long dueUs;
unsigned long sequenceNumber = 0;
unsigned long previousDropped = 0;
unsigned long previousSkipped = 0;

void setup() {
  pinMode(contactPin, INPUT_PULLUP);
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, LOW);
  Serial.begin(115200);
  Serial.println(F("B,1,125"));
  dueUs = micros();
}

void loop() {
  const unsigned long nowUs = micros();
  if (static_cast<int32_t>(nowUs - dueUs) < 0) {
    return;
  }

  // Timestamp the real sample and skip expired slots; do not synthesize readings.
  const unsigned long missedSlots = (nowUs - dueUs) / periodUs;
  previousSkipped += missedSlots;
  dueUs += (missedSlots + 1) * periodUs;
  const bool pressed = digitalRead(contactPin) == LOW;
  digitalWrite(LED_BUILTIN, pressed ? HIGH : LOW);
  // UART buffer is 64 bytes on the UNO. Emit a whole row only if it fits.
  char row[60];
  const int length = snprintf(row, sizeof(row), "S,%lu,%lu,%d,%lu,%lu\n",
                              sequenceNumber++, nowUs, pressed ? 1 : 0,
                              previousSkipped, previousDropped);
  if (length > 0 && length < (int)sizeof(row) && Serial.availableForWrite() >= length) {
    Serial.write(reinterpret_cast<const uint8_t *>(row), length);
  } else {
    ++previousDropped;
  }
}
