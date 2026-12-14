#include <StrideSeal.h>

// Local CPU test. Does not include USB, UART, sensor or scheduling delays.
strideseal::Encoder<6> tx;
strideseal::Decoder<6> rx;
uint8_t wire[tx.MaxWire];
uint16_t verified, errors;
int16_t values[6];

void checkSample(uint16_t seq, const int16_t *v, bool recovered) {
  if (recovered || seq != verified || memcmp(v, values, sizeof(values))) ++errors;
  ++verified;
}

void setup() {
  Serial.begin(115200);
}

void loop() {
  const uint16_t count = 1000;
  uint32_t bytes = 0;
  tx.reset();
  rx.reset();
  verified = errors = 0;
  const uint32_t start = micros();
  for (uint16_t t = 0; t < count; ++t) {
    for (int16_t j = 0; j < 6; ++j) values[j] = int16_t(t) * (j - 2);
    const uint8_t n = tx.encode(values, wire);
    bytes += n;
    for (uint8_t i = 0; i < n; ++i) rx.feed(wire[i], checkSample);
  }
  const uint32_t elapsed = micros() - start;
  Serial.print("CPU us/frame incl. synthetic sample, encode and decode = ");
  Serial.println(float(elapsed) / count, 2);
  Serial.print("Bytes/frame = "); Serial.println(float(bytes) / count, 3);
  Serial.print("Verified = "); Serial.println(verified);
  Serial.print("Errors = "); Serial.println(errors);
  delay(2000);
}
