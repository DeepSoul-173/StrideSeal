# Benchmarks

[Overview](../README.md) · [Hardware guide](HARDWARE.md) · [Wire format](../WIRE.md)

## Reproduce the comparison

```sh
python lab.py bench
python lab.py bench --csv readings.csv --baud 460800
```

Use the second command with your own integer data. The benchmark validates every emitted value against its source and reports separate counts for current and recovered samples.

## Measured frame sizes

Each run used 10,000 generated six-channel samples, including startup and periodic absolute frames. The sender encoded every sample. The simulator dropped bursts of one, two and three whole frames in each group of 100. The receiver decoded **all 9,400 arriving frames** in each run.

| Signal | StrideSeal B/update | Simple delta B/update | Unsigned MAVLink 2 B/update | StrideSeal wire time at 115200 | Dropped samples restored |
| --- | ---: | ---: | ---: | ---: | ---: |
| Stationary | 7.38 | 13.19 | 24.00 | 0.641 ms | 600 / 600 |
| Smooth triangular motion | 11.25 | 13.19 | 23.91 | 0.977 ms | 600 / 600 |
| Motion with ±3 counts of jitter | 11.32 | 13.19 | 23.91 | 0.983 ms | 0 / 600 |
| Five smooth channels, one random | 13.67 | 18.98 | 24.00 | 1.187 ms | 0 / 600 |
| Six independent random channels | 19.00 | 19.00 | 24.00 | 1.649 ms | 0 / 600 |

For the smooth signal, StrideSeal used 53.0% fewer bytes than the unsigned MAVLink 2 size model, 14.7% fewer than the simple delta model, and 40.8% fewer than full samples with identical framing. The modeled MAVLink 2 transmission time was 2.076 ms. Real latency depends on processing, buffering and the link.

- **MAVLink 2 model.** One unsigned custom packet per update with a single `int16_t[6]` payload, 10 header bytes and two checksum bytes. The model trims trailing zero bytes to a minimum of one payload byte, following the [MAVLink serialization guide](https://mavlink.io/en/guide/serialization.html). MAVLink also carries routing and message identifiers. These comparisons model bytes, without running a MAVLink stack.
- **Simple delta model.** Same seven framing bytes and absolute-frame schedule. Each channel uses an 8-bit signed difference from the immediately preceding sample. If any difference overflows, use the full vector. This scheme needs another absolute frame to recover from a missed reference.
- **Full frames.** Six raw words take 12 bytes before framing. Adding StrideSeal's seven bytes makes 19. Random data gets no compression benefit over this baseline. A bare stream of raw words can be smaller, particularly for noisy signals.
- **Capacity.** Serial transmission time in seconds is `10 × wire_bytes / baud` for 8N1. Budget for a 19-byte frame with six channels. At 115200 baud that is 1.649 ms, or about 606 full frames/s without margin. A hard 1 kHz target needs a faster link. The estimates cover UART serialization alone. USB buffering, CPU time and hardware latency are excluded.
- **Your data.** Run `python lab.py bench --csv readings.csv --baud 460800` with one row per sample, 1–16 integer columns, no header. The generated traces in [lab.py](../lab.py) are deterministic. The loss pattern is deliberately repeatable. Radio losses may behave differently.

## How to interpret the loss test

In each block of 100 samples, zero-based positions 10, 40–41 and 70–72 are dropped. A distance of four means three missing frames between valid endpoints. If a single channel fails the interpolation check, the whole vector stays missing. All five workloads still delivered each current sample that reached the decoder.

## Related work

Windowed low-bit coding is described in [RFC 3095 §4.5.2](https://www.rfc-editor.org/rfc/rfc3095.html#section-4.5.2). [Prior work on sensor recovery](https://pmc.ncbi.nlm.nih.gov/articles/PMC5470482/) explores linear interpolation. StrideSeal combines four possible references with three gap flags checked against the original samples at the sender. The comparison here evaluates this implementation on the published traces, without claiming universal performance or novelty.
