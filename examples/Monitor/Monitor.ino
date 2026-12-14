#include <StrideSeal.h>

// Receive binary data on Serial. Inspect current, samples and repaired
// with a debugger, or consume current in your own application.
strideseal::Decoder<6> rx;
volatile int16_t current[6];
volatile uint32_t samples = 0, repaired = 0, rejected = 0;

void gotSample(uint16_t sequence, const int16_t *v, bool recovered) {
  (void)sequence;
  if (recovered) {
    ++repaired;  // Historical samples belong in logs, never in a live control loop.
    return;
  }
  for (uint8_t i = 0; i < 6; ++i) current[i] = v[i];
  ++samples;
}

void setup() {
  Serial.begin(115200);
}

void loop() {
  while (Serial.available()) {
    const strideseal::Result result = rx.feed(uint8_t(Serial.read()), gotSample);
    if (result == strideseal::Invalid || result == strideseal::NeedKey) ++rejected;
  }
}
