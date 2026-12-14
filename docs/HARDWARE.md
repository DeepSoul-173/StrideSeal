# Send robot telemetry over USB serial

[Overview](../README.md) · [Wire format](../WIRE.md) · [Benchmarks](BENCHMARKS.md)

Begin with synthetic samples so you can validate the connection before adding a sensor. You need an Arduino-compatible board, a USB data cable, Arduino IDE and a computer with Python 3.9 or later.

## Send six channels

1. Download the repository ZIP using **Code → Download ZIP**. In Arduino IDE select **Sketch → Include Library → Add .ZIP Library**. You can also put a folder named `StrideSeal` containing `library.properties` and `src` in your sketchbook's `libraries` directory.
2. Choose **File → Examples → StrideSeal → Telemetry**. Select your board and USB port, then upload the sketch.
3. Close Serial Monitor before starting a second reader. The firmware sends binary samples at about 250 updates per second. Keep diagnostic text off this port.

## Receive on a computer

From a local copy of the project, install pyserial in a Python environment and identify the port.

```sh
python -m pip install pyserial
python -m serial.tools.list_ports
```

On Windows, replace `COM9` with the port shown for your board.

```powershell
python lab.py listen --port COM9
```

On a Raspberry Pi or Linux computer, use the device shown by the port listing.

```sh
python3 lab.py listen --port /dev/ttyACM0
```

The reader prints a one-second summary. The live rate counts current samples. The repaired count tracks recovered history. Invalid and missing-reference counters accumulate until restart. The examples use 115200 baud, 8 data bits, no parity and 1 stop bit.

## Connect your sensors

Replace `sample()` in [Telemetry](../examples/Telemetry/Telemetry.ino) with integer readings. Both sides must agree on order, scale, units and channel count. For instance, 1234 can represent 12.34 degrees. Each value must fit the signed 16-bit range.

For a different channel count, update the encoder template, source arrays, sampling loop, decoder template and Python `--channels` option. Reset the receiving codec on a disconnect or transmitter reboot. A receiver joining midstream may wait for a full frame.

For a second microcontroller use [Monitor](../examples/Monitor/Monitor.ino). Its callback distinguishes recovered history from current input. Copy any readings you need before returning from the callback.

## Verification

| Check | Result for 0.1.0 |
| --- | --- |
| Python and host C++ | All 13 tests passed, including 15,000 comparisons of encoded packets. |
| C++ timing loop | 250,000 updates decoded and compared on a desktop. |
| pyserial software loopback | 400 synthetic samples matched. |
| Arduino Uno R4 Minima | All three sketches compiled and linked in a manual build with Renesas core 1.5.1 and Arm GCC 14.2.1. The core required treating a TinyUSB return-type diagnostic as a warning. |
| ESP32 and classic Arduino Uno | Unverified. The Windows cross-compilers failed to start with a DLL relocation error. |
| Physical serial link | No hardware measurements yet. |

To measure CPU time on your own board, flash [Bench](../examples/Bench/Bench.ino) and open Serial Monitor at 115200. A successful run prints 1,000 verified readings and zero errors. The timing covers synthetic data generation and the codec, excluding sensor and serial delays. Please [share your configuration and results](../CONTRIBUTING.md).
