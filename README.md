<p align="center">
  <img src="docs/images/stride.gif" width="100%" alt="StrideSeal — robot telemetry over serial. A pulse travels along a cyan and violet waveform.">
</p>

<p align="center">
  <a href="WIRE.md"><img alt="Wire format v1" src="https://img.shields.io/badge/wire-v1-36d9ce?style=flat-square&labelColor=152132"></a>
  <a href="src/StrideSeal.h"><img alt="C++11" src="https://img.shields.io/badge/C%2B%2B-11-45b7ff?style=flat-square&labelColor=152132"></a>
  <a href="strideseal.py"><img alt="Python 3.9 or later" src="https://img.shields.io/badge/Python-3.9%2B-a294ff?style=flat-square&labelColor=152132"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-c7d4e2?style=flat-square&labelColor=152132"></a>
</p>

<p align="center">
  <a href="#try-it">Quick start</a> · <a href="docs/HARDWARE.md">Hardware guide</a> · <a href="docs/BENCHMARKS.md">Benchmarks</a> · <a href="WIRE.md">Wire format</a>
</p>

**StrideSeal** is an experimental serial protocol for robot sensors. It streams 1–16 signed 16-bit readings per update, with a fixed-memory C++ encoder and decoder for microcontrollers and a Python implementation for Raspberry Pi and desktop computers.

Suppose a robot sends joint positions every four milliseconds and three packets disappear. With a valid reference, StrideSeal can still decode the next update immediately. It restores the missing positions only when the sender has checked that every reconstructed value equals the original.

## Try it

With Python 3.9 or later, try the demo on your computer. It uses only the standard library.

```sh
git clone https://github.com/DeepSoul-173/StrideSeal.git
cd StrideSeal
python lab.py
```

The demo drops frames 5, 6 and 7 twice. During steady motion the receiver reconstructs all three. In the second run a spike occurs in frame 6. The receiver reports the gap and delivers frame 8.

![Frames 5 through 7 disappear in both runs. Smooth motion permits an exact repair. A spike leaves three missing samples.](docs/images/recovery.png)

<details>
<summary><strong>Reproduce the four-frame gap in Python</strong></summary>

```python
from strideseal import Encoder, Decoder

tx, rx = Encoder(1), Decoder(1)
for t in range(9):
    packet = tx.encode([t])
    if t in (5, 6, 7):
        continue
    for sample in rx.feed(packet):
        state = "recovered" if sample.recovered else "live"
        print(sample.seq, sample.values[0], state)
```

Change `[t]` to `[29000 if t == 6 else t]` to see the spike case. The receiver emits no placeholder values for missing history.

</details>

## Inside a packet

- **Four possible references.** For each channel the sender finds how many low bits the receiver needs to recover the current value from any of the last four readings.
- **Variable field widths.** A fast-changing channel can use all 16 bits while the others stay compact. If the encoding would expand the data, the sender transmits full readings.
- **Three repair flags.** The sender checks the intermediate samples for each gap length. The receiver can distinguish live measurements from recovered history.
- **Error detection.** A CRC-16 covers the reconstructed readings. COBS framing separates packets. Scheduled full frames let a receiver rejoin after a longer interruption.

See the [wire specification and test vectors](WIRE.md) for the byte layout, signed arithmetic and reset rules.

## How much bandwidth does it use?

In a simulated six-axis motion trace, StrideSeal averaged **11.25 bytes per update**. That is 40.8% below full readings with the same framing. For independent random data, both formats used 19 bytes.

| Six-channel input | Mean bytes per update | Current updates decoded | Lost readings recovered |
| --- | ---: | ---: | ---: |
| Stationary | 7.38 | 9,400 / 9,400 | 600 / 600 |
| Smooth motion | 11.25 | 9,400 / 9,400 | 600 / 600 |
| Motion with jitter | 11.32 | 9,400 / 9,400 | 0 / 600 |
| One noisy channel | 13.67 | 9,400 / 9,400 | 0 / 600 |
| Independent random values | 19.00 | 9,400 / 9,400 | 0 / 600 |

These are synthetic traces with 10,000 samples each. Run `python lab.py bench` to reproduce them. The [benchmark notes](docs/BENCHMARKS.md) cover timing estimates, the unsigned MAVLink 2 size model, and testing your own CSV.

## Use a board

| Goal | Start here |
| --- | --- |
| Send six simulated joint positions over USB serial | [Telemetry.ino](examples/Telemetry/Telemetry.ino) |
| Receive binary frames on another board | [Monitor.ino](examples/Monitor/Monitor.ino) |
| Time the encoder and decoder locally | [Bench.ino](examples/Bench/Bench.ino) |
| Read a USB serial port on a Pi or PC | [Setup and serial commands](docs/HARDWARE.md) |

The sketches compiled and linked for the Arduino Uno R4 Minima. Physical testing and builds for ESP32 and the classic Uno remain open. The [verification notes](docs/HARDWARE.md#verification) explain the scope of the checks.

> [!IMPORTANT]
> Use a dedicated, ordered byte stream. This prototype has no authentication or delivery guarantee. Keep recovered samples in logs and out of live control decisions. Avoid safety-critical applications.

## Development

Run `python verify.py` with a C++11-capable `g++` on your PATH. The suite includes corruption, resets, sequence wraparound and byte-for-byte comparisons between C++ and Python. Use `python verify.py --python-only` without a compiler.

[Contribution guide](CONTRIBUTING.md) · [Changes](CHANGELOG.md) · [MIT license](LICENSE)

Maintained by [DeepSoul-173](https://github.com/DeepSoul-173).
