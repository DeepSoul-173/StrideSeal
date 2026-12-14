#include <StrideSeal.h>

// 250 samples/s, six signed channels. One USB serial port, binary output.
// Replace sample() with six readings from your own sensors.
strideseal::Encoder<6> tx;
uint8_t wire[tx.MaxWire];
uint32_t nextSample;
uint16_t phase = 0;

void sample(int16_t (&v)[6]) {
  const int16_t x = phase < 1000 ? phase : 2000 - phase;
  v[0] = x;       v[1] = -x;
  v[2] = 2 * x;   v[3] = 1000 - x;
  v[4] = 500;     v[5] = 3 * x;
  phase = (phase + 1) % 2000;
}

void setup() {
  Serial.begin(115200);
  nextSample = micros();
}

void loop() {
  const uint32_t now = micros();
  if (int32_t(now - nextSample) < 0) return;
  nextSample = now + 4000;
  int16_t values[6];
  sample(values);
  const uint8_t bytes = tx.encode(values, wire);
  Serial.write(wire, bytes);
}
