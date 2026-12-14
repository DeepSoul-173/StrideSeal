# Contributing to StrideSeal

The most useful contributions right now are board measurements, reproducible traces and small test cases for decoder edge conditions.

## Run the checks

```sh
python verify.py
python lab.py bench
```

The first command requires Python 3.9 or later and a C++11-capable g++. For Python-only work, start with `python verify.py --python-only`. Only the USB reader requires pyserial.

## Report a board result

Include the board model, board core and compiler versions, clock speed, channel count and sketch. Copy the verified count, errors and microseconds per update from [Bench](examples/Bench/Bench.ino). If you measured a physical connection, include the baud rate, adapter and measurement method separately. Remove unrelated identifiers and private sensor recordings from logs.

## Propose a change

Keep the C++ and Python implementations compatible. Add a regression test for a bug or a wire vector for a format change. Document any change to the byte layout, reset behavior or recovery conditions in [WIRE.md](WIRE.md). An incompatible format should have its own version.

For a bug report, include the smallest failing packet trace in hexadecimal, the number of channels, which packets were dropped, the expected output and what the receiver emitted.
