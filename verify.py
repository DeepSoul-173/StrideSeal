"""Run from this directory with python verify.py [--python-only]."""

import itertools
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from strideseal import Decoder, Encoder, Sample, _stuff, _unstuff, interpolate, signed

HERE = Path(__file__).resolve().parent
NATIVE = "--python-only" not in sys.argv


def ramp(t):
    return (t, -t, 2*t, -2*t, 700, 3*t)


def workloads(n, count, seed=812):
    rng = random.Random(seed)
    v = [0] * n
    for t in range(count):
        section = (t // 41) % 6
        for j in range(n):
            if section == 1:
                v[j] = signed(v[j] + j - 2)
            elif section == 2:
                v[j] = signed(v[j] + rng.randrange(-4, 5))
            elif section == 3:
                v[j] = signed(rng.getrandbits(16))
            elif section == 4:
                if j == n-1:
                    v[j] = signed(rng.getrandbits(16))
            elif section == 5:
                v[j] = signed(v[j] + rng.randrange(-2**(j % 15), 2**(j % 15)))
        yield tuple(v)


class Semantics(unittest.TestCase):
    def test_known_wire_and_chunks(self):
        tx, rx = Encoder(), Decoder()
        packets = [tx.encode([i] + [0]*5) for i in range(9)]
        self.assertEqual(packets[0].hex(), "02110101010101010101010101010103c69100")
        self.assertEqual(packets[4].hex(), "03e404020401037cf900")
        self.assertEqual(packets[8].hex(), "03e40802080103cef900")
        data = b"".join(packets[:5] + packets[8:])
        got = []
        for pos in range(0, len(data), 3):
            got += rx.feed(data[pos:pos+3])
        self.assertEqual(got, [Sample(i, (i, 0, 0, 0, 0, 0), 5 <= i <= 7) for i in range(9)])

    def test_every_drop_pattern_across_key(self):
        tx = Encoder()
        packets = [tx.encode(ramp(i)) for i in range(40)]
        # Exhaustively test all internal loss masks with at most three consecutive losses.
        for pattern in itertools.product((0, 1), repeat=10):
            if "1111" in "".join(map(str, pattern)):
                continue
            rx = Decoder()
            got = rx.feed(b"".join(packets[:28]))
            for i, drop in enumerate(pattern + (0,), 28):
                if not drop:
                    got.extend(rx.feed(packets[i]))
            self.assertEqual([x.values for x in got], [ramp(i) for i in range(39)])

    def test_every_interpolation_direction(self):
        for start in (-32768, -1, 0, 32767):
            for delta in (-32768, -32767, -7, -3, -1, 0, 1, 3, 7, 32767):
                for d in (2, 3, 4):
                    tx, rx = Encoder(1), Decoder(1)
                    a, b = (start,), (signed(start + delta),)
                    values = [interpolate(a, b, i, d) for i in range(d+1)]
                    for _ in range(4):
                        rx.feed(tx.encode(a))
                    first, *middle, last = [tx.encode(v) for v in values]
                    self.assertEqual([x.values for x in rx.feed(first + last)], values)

    def test_unobserved_spike_never_smoothed(self):
        tx, rx = Encoder(), Decoder()
        packets = [tx.encode(ramp(i) if i != 6 else (30000,)*6) for i in range(9)]
        rx.feed(b"".join(packets[:5]))
        self.assertEqual(rx.feed(packets[8]), [Sample(8, ramp(8))])
        self.assertEqual(rx.feed(packets[8]), [])
        self.assertEqual(rx.duplicates, 1)

    def test_reboot_during_startup(self):
        tx, rx = Encoder(), Decoder()
        rx.feed(tx.encode(ramp(800)))
        tx.reset()
        restart = [tx.encode(ramp(i)) for i in range(4)]
        self.assertEqual(rx.feed(restart[3]), [Sample(3, ramp(3))])

    def test_long_gap_rejoin_and_reset(self):
        tx, rx = Encoder(), Decoder()
        packets = [tx.encode(ramp(i)) for i in range(65)]
        self.assertEqual(rx.feed(packets[15]), [])
        rx.feed(packets[0])
        self.assertEqual(rx.feed(b"".join(packets[5:33])), [Sample(32, ramp(32))])
        self.assertEqual(rx.need_key, 28)
        self.assertEqual(rx.feed(packets[33]), [Sample(33, ramp(33))])
        tx.reset()
        new = [tx.encode(ramp(-i)) for i in range(5)]
        self.assertEqual(rx.feed(new[3] + new[4]), [Sample(i, ramp(-i)) for i in (3, 4)])

    def test_corruption_and_resync(self):
        tx = Encoder()
        packets = [tx.encode(ramp(i)) for i in range(10)]
        for which in (0, 5):
            raw = _unstuff(packets[which][:-1])
            for bit in range(len(raw)*8):
                rx = Decoder()
                rx.feed(b"".join(packets[:which]))
                damaged = bytearray(raw)
                damaged[bit//8] ^= 1 << (bit % 8)
                self.assertEqual(rx.feed(_stuff(bytes(damaged))), [])
                self.assertEqual(rx.feed(packets[which+1])[-1].values, ramp(which+1))
        rx = Decoder()
        self.assertFalse(rx.feed(b"\xff" * 10000 + b"\0\x08\x01\0\0"))
        self.assertEqual(rx.invalid, 2)
        rx.feed(b"".join(packets[:5]))
        self.assertEqual(rx.feed(packets[5][:-1] + packets[6]), [])
        self.assertEqual(rx.feed(packets[7])[-1].seq, 7)

    def test_reference_crc(self):
        tx, other, rx = Encoder(), Encoder(), Decoder()
        for i in range(4):
            tx.encode(ramp(i))
            rx.feed(other.encode(tuple(x + 2048 for x in ramp(i))))
        self.assertFalse(rx.feed(tx.encode(ramp(4))))
        self.assertEqual(rx.invalid, 1)

    def test_bounds(self):
        for invalid in (0, -1, 17):
            with self.assertRaises(ValueError):
                Encoder(invalid)
            with self.assertRaises(ValueError):
                Decoder(invalid)
        for bad in ((32768,), (-32769,), (), (1.2,)):
            with self.assertRaises(ValueError):
                Encoder(1).encode(bad)

    def test_rollover(self):
        tx, rx = Encoder(1), Decoder(1)
        for t in range(65540):
            wire = tx.encode([signed(t)])
            if 65534 <= t <= 65536:
                continue
            got = rx.feed(wire)
            self.assertEqual(got[-1], Sample(t % 65536, (signed(t),)))
            if t == 65537:
                self.assertEqual([x.seq for x in got], [65534, 65535, 0, 1])

    def test_all_channel_counts_under_loss(self):
        for n in range(1, 17):
            tx, rx = Encoder(n), Decoder(n)
            values = list(workloads(n, 800))
            for t, v in enumerate(values):
                packet = tx.encode(v)
                self.assertLessEqual(len(packet), 7 + n*2)
                if t % 10 in (1, 2, 3, 5, 6, 8):
                    continue
                got = rx.feed(packet)
                self.assertEqual(got[-1], Sample(t, v))
                for item in got:
                    self.assertEqual(item.values, values[item.seq])


@unittest.skipUnless(NATIVE, "native tests disabled")
class Interop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.binary = Path(cls.directory.name) / "native.exe"
        subprocess.run(["g++", "-std=c++11", "-O3", "-Wall", "-Wextra", "-Werror",
                        "-Isrc", "tests/native.cpp", "-o", str(cls.binary)], cwd=HERE, check=True)

    def test_two_independent_codecs(self):
        for n in (1, 3, 6, 8, 9, 16):
            tx, rx = Encoder(n), Decoder(n)
            rng = random.Random(1034)
            commands, expected = [], []

            def decode(data):
                commands.append("d " + data.hex())
                expected.append("".join(f"{s.seq}{'R' if s.recovered else 'L'},"
                                        + ",".join(map(str, s.values)) + "|" for s in rx.feed(data)))

            for t, v in enumerate(workloads(n, 2500, 19)):
                packet = tx.encode(v)
                commands.append("e " + " ".join(map(str, v)))
                expected.append(packet.hex())
                if t % 67 == 40:
                    decode(bytes([255])*70 + b"\0")
                if t % 81 == 13:
                    damaged = bytearray(packet)
                    damaged[-2] ^= 1
                    decode(damaged)
                if t and rng.random() < 0.22:
                    continue
                decode(packet)
            for t in range(200):
                decode(bytes(rng.getrandbits(8) for _ in range(t % 45)) + b"\0")
            proc = subprocess.run([str(self.binary), str(n)], text=True, check=True,
                                  input="\n".join(commands) + "\n", capture_output=True)
            lines = proc.stdout.splitlines()
            self.assertEqual(len(lines), len(expected))
            for i, (a, b) in enumerate(zip(lines, expected)):
                self.assertEqual(a, b, f"{n} channels at {i}, {commands[i]}")

    def test_native_loop(self):
        subprocess.run([str(self.binary)], check=True)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
