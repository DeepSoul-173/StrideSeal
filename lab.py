"""StrideSeal demo, wire-size comparison and optional USB serial reader."""

import argparse
import csv
import random
import struct
import time
from statistics import mean

from strideseal import Encoder, Decoder, signed


def motion(i):
    phase = i % 2000
    x = min(phase, 2000 - phase)
    return (x, -x, 2*x, 1000-x, 500, 3*x)


def demo():
    for spike in (False, True):
        print("\n" + ("Unexpected spike" if spike else "Even motion"))
        tx, rx = Encoder(), Decoder()
        for i in range(10):
            values = motion(i)
            if spike and i == 6:
                values = (29000,) + values[1:]
            frame = tx.encode(values)
            lost = 5 <= i <= 7
            received = [] if lost else rx.feed(frame)
            detail = ", ".join(f"{s.seq} {'repaired' if s.recovered else 'live'}"
                               for s in received)
            print(f"  TX {i}   axis 1 = {values[0]:5}   {len(frame):2} B   "
                  + ("dropped" if lost else "RX " + detail))
        print("  Missing samples stay unknown. The spike cannot be inferred." if spike
              else "  The sender checked every missing value before allowing repair.")


def synthetic(name, count):
    rng = random.Random(917)
    for t in range(count):
        v = motion(t)
        if name == "stationary":
            yield motion(500)
        elif name == "motion":
            yield v
        elif name == "jitter":
            yield tuple(x + rng.randrange(-3, 4) for x in v)
        elif name == "one noisy":
            yield v[:5] + (rng.randrange(-32768, 32768),)
        elif name == "random":
            yield tuple(rng.randrange(-32768, 32768) for _ in v)


def load_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if row:
                yield tuple(int(x) for x in row)


def compare(name, rows, baud):
    if not rows or not 1 <= len(rows[0]) <= 16:
        raise ValueError("expected at least one row with 1 to 16 columns")
    n = len(rows[0])
    tx, rx = Encoder(n), Decoder(n)
    sizes, mav, delta8 = [], [], []
    lost = repaired = live = usable_delta = 0
    delta_ready = False
    for i, values in enumerate(rows):
        frame = tx.encode(values)
        sizes.append(len(frame))
        # Unsigned MAVLink 2, one custom message containing just int16_t[N].
        # Ten header bytes, trimmed payload (minimum 1), two checksum bytes.
        payload = struct.pack("<%dh" % n, *values)
        mav.append(12 + max(1, len(payload.rstrip(b"\0"))))
        # A simple baseline with the same keys, frame overhead and 8-bit
        # signed differences against the immediate predecessor.
        key = i < 4 or i % 32 == 0 or any(
            not -128 <= signed(x-y) < 128 for x, y in zip(values, rows[i-1]))
        delta8.append(7 + (2*n if key else n))
        # 1, 2 and 3 packet outages in each group of 100. Never drop row 0.
        if i % 100 in (10, 40, 41, 70, 71, 72):
            lost += 1
            delta_ready = False
            continue
        delta_ready = key or delta_ready
        usable_delta += int(delta_ready)
        readings = rx.feed(frame)
        if not readings or readings[-1].seq != (i & 65535) or readings[-1].recovered:
            raise RuntimeError(f"live sample missing at row {i}")
        for s in readings:
            index = i - ((i - s.seq) & 65535)
            if s.values != rows[index]:
                raise RuntimeError(f"mismatch at row {index}")
            if s.recovered:
                repaired += 1
            else:
                live += 1
    avg = mean(sizes)
    print(f"{name:<11} {avg:6.2f} {max(sizes):4} {7+2*n:5} {mean(delta8):6.2f} "
          f"{mean(mav):6.2f} {100*(1-avg/mean(mav)):6.1f}% {avg*1e7/baud:8.1f} "
          f"{live:6} {usable_delta:6} {repaired:5}/{lost:<5}")


def benchmark(args):
    print(f"Bytes/frame and ideal serial time at {args.baud} baud, 8N1, one frame/sample.")
    print("Data           SS  max fixed delta8  MAV2  vs MAV   SS us   live  dLive  repaired/lost")
    if args.csv:
        compare("recording", list(load_csv(args.csv)), args.baud)
    else:
        for name in ("stationary", "motion", "jitter", "one noisy", "random"):
            compare(name, list(synthetic(name, args.count)), args.baud)
    print("fixed = same framing, full words. delta8 = one-byte changes or a full key.")
    print("live and dLive count received current samples decoded by SS and delta8.")
    print("MAV2 and delta8 are size models. Loss is simulated after encoding.")


def listen(args):
    try:
        import serial
    except ImportError:
        raise SystemExit("Install pyserial for hardware use with python -m pip install pyserial")
    decoder = Decoder(args.channels)
    received = repaired = 0
    last = None
    begin = time.monotonic()
    with serial.Serial(args.port, args.baud, timeout=0.1) as link:
        print("Listening. Press Ctrl+C to stop.")
        while True:
            chunk = link.read(min(4096, link.in_waiting or 1))
            for sample in decoder.feed(chunk):
                if sample.recovered:
                    repaired += 1
                else:
                    received += 1
                    last = sample
            elapsed = time.monotonic() - begin
            if elapsed >= 1:
                print(f"live={received/elapsed:.1f}/s repaired={repaired} "
                      f"invalid_total={decoder.invalid} need_key_total={decoder.need_key} "
                      f"latest={last.values if last else 'no data'}", flush=True)
                received = repaired = 0
                last = None
                begin = time.monotonic()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", choices=["demo", "bench", "listen"], default="demo")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--count", type=int, default=10000)
    parser.add_argument("--csv", help="Rows of signed integers with no header, bench only")
    parser.add_argument("--channels", type=int, default=6)
    parser.add_argument("--port", help="USB serial port, e.g. COM9 or /dev/ttyACM0")
    args = parser.parse_args()
    if args.baud <= 0 or args.count <= 0 or not 1 <= args.channels <= 16:
        parser.error("use positive baud and count, and 1 to 16 channels")
    if args.action == "listen" and not args.port:
        parser.error("listen requires --port")
    if args.action == "demo":
        demo()
    elif args.action == "bench":
        benchmark(args)
    else:
        try:
            listen(args)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
