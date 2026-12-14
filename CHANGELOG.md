# Changelog

## 0.1.0 — Experimental preview

- Introduced wire format v1 for one to sixteen signed 16-bit channels.
- Added independent C++11 and Python implementations with a four-sample reference window, variable field widths, COBS framing and CRC-16.
- Added exact gap recovery when every intermediate reading matches the sender's check. Startup frames reset the reference.
- Included three Arduino sketches, a USB serial reader, a packet-loss demo and a reproducible benchmark for synthetic or CSV data.

See [verification status](docs/HARDWARE.md#verification) for board coverage.
