"""StrideSeal v1. Independent Python codec for ordered serial streams."""

from binascii import crc_hqx
from dataclasses import dataclass
from struct import pack
from typing import Tuple


@dataclass(frozen=True)
class Sample:
    seq: int
    values: Tuple[int, ...]
    recovered: bool = False


def signed(x):
    return (x + 32768) % 65536 - 32768


def interpolate(a, b, i, d):
    return tuple(signed(x + (i * signed(y - x) + d // 2) // d)
                 for x, y in zip(a, b))


def _check(header, values):
    words = pack("<%dh" % len(values), *values)
    checksum = crc_hqx(bytes((0x51, len(values))) + header + words, 0xffff)
    return pack("<H", checksum)


def _stuff(raw):
    return b"".join(bytes((len(run) + 1,)) + run for run in raw.split(b"\0")) + b"\0"


def _unstuff(packet):
    runs = []
    i = 0
    while i < len(packet):
        stop = i + packet[i]
        if stop <= i or stop > len(packet):
            raise ValueError("bad COBS count")
        runs.append(packet[i + 1:stop])
        i = stop
    return b"\0".join(runs)


def _width(delta):
    return 0 if not delta else 1 + (delta if delta > 0 else ~delta).bit_length()


def _choose(needs):
    """Minimize body bytes. Prefer absolute then common then narrowest base."""
    n = len(needs)
    common = max(needs)
    size = (n * common + 7) // 8
    mode = 16 if size == 2 * n else common
    mask = 0
    for b in sorted(set(needs)):
        if b > 13 or b == common:
            break
        wide = sum(1 << i for i, need in enumerate(needs) if need > b)
        bits = sum(16 if w > b else b for w in needs)
        cost = (n + 7) // 8 + (bits + 7) // 8
        if cost < size:
            mode, mask, size = 18 + b, wide, cost
    return mode, mask


class Encoder:
    def __init__(self, channels=6):
        if not 1 <= channels <= 16:
            raise ValueError("use 1 to 16 channels")
        self.n = channels
        self.reset()

    def reset(self):
        self.history = []
        self.seq = 0

    def encode(self, values):
        v = tuple(values)
        if len(v) != self.n or any(not isinstance(x, int) or not -32768 <= x <= 32767 for x in v):
            raise ValueError("expected one signed 16-bit integer per channel")
        flags = 0
        for d in range(2, 5) if len(self.history) == 4 else ():
            if all(self.history[i-d] == interpolate(self.history[-d], v, i, d)
                   for i in range(1, d)):
                flags |= 1 << (3 + d)
        mask = 0
        if len(self.history) < 4:
            mode = 17
        elif self.seq % 32 == 0:
            mode = 16
        else:
            needs = [max(_width(signed(x - ref[j])) for ref in self.history)
                     for j, x in enumerate(v)]
            mode, mask = _choose(needs)
        header = pack("<BH", flags | mode, self.seq)
        if mode >= 18:
            header += mask.to_bytes((self.n + 7) // 8, "little")
        base = mode - 18 if mode >= 18 else min(mode, 16)
        accumulator = bits = 0
        for j, x in enumerate(v):
            width = 16 if mask & (1 << j) else base
            accumulator |= (x % (1 << width)) << bits
            bits += width
        body = accumulator.to_bytes((bits + 7) // 8, "little")
        self.history = self.history[-3:] + [v]
        self.seq = (self.seq + 1) & 0xffff
        return _stuff(header + body + _check(header, v))


class Decoder:
    def __init__(self, channels=6):
        if not 1 <= channels <= 16:
            raise ValueError("use 1 to 16 channels")
        self.n = channels
        self.reset()

    def reset(self):
        self.pending = bytearray()
        self.overflow = False
        self.last = None
        self.invalid = self.need_key = self.duplicates = 0

    def feed(self, data):
        """Consume any chunk of wire bytes. Return validated samples in order."""
        results = []
        for b in data:
            if b:
                if len(self.pending) < 6 + 2 * self.n:
                    self.pending.append(b)
                else:
                    self.overflow = True
                continue
            if self.overflow:
                self.invalid += 1
            elif self.pending:
                try:
                    results.extend(self._accept(_unstuff(bytes(self.pending))))
                except ValueError:
                    self.invalid += 1
            self.pending.clear()
            self.overflow = False
        return results

    def _accept(self, raw):
        if len(raw) < 5:
            raise ValueError("short frame")
        ctrl = raw[0]
        mode = ctrl & 31
        seq = int.from_bytes(raw[1:3], "little")
        start = mode == 17
        if start and (seq > 3 or ctrl != 17):
            raise ValueError("invalid startup")
        same_run = self.last is not None and not start
        gap = (seq - self.last.seq) & 0xffff if same_run else 0
        if not start and self.last is not None and gap == 0:
            self.duplicates += 1
            return []
        if mode not in (16, 17) and not 1 <= gap <= 4:
            self.need_key += 1
            return []
        head = 3
        mask = 0
        if mode >= 18:
            head += (self.n + 7) // 8
            mask = int.from_bytes(raw[3:head], "little")
            if not 0 < mask < (1 << self.n) - 1:
                raise ValueError("invalid wide mask")
        base = mode - 18 if mode >= 18 else min(mode, 16)
        acc = int.from_bytes(raw[head:-2], "little")
        fields = []
        used = 0
        for j in range(self.n):
            width = 16 if mask & (1 << j) else base
            modulus = 1 << width
            low = acc % modulus
            acc >>= width
            used += width
            if width == 16:
                fields.append(signed(low))
            else:
                ref = self.last.values[j]
                half = modulus // 2
                fields.append(signed(ref + (low - ref + half) % modulus - half))
        v = tuple(fields)
        if (len(raw) != head + (used + 7) // 8 + 2 or acc
                or _check(raw[:head], v) != raw[-2:]):
            raise ValueError("bad size, padding or CRC")
        results = []
        if 2 <= gap <= 4 and ctrl & (1 << (3 + gap)):
            for i in range(1, gap):
                results.append(Sample((self.last.seq + i) & 0xffff,
                                      interpolate(self.last.values, v, i, gap), True))
        self.last = Sample(seq, v)
        results.append(self.last)
        return results
