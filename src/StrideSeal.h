#ifndef STRIDESEAL_H
#define STRIDESEAL_H

// StrideSeal wire version 1. Ordered, point-to-point telemetry.
// This header is C++11, including on targets with 16-bit int.
#include <stdint.h>
#include <string.h>

namespace strideseal {
namespace detail {

inline int16_t signed16(uint16_t x) {
    return x <= 32767u ? int16_t(x) : int16_t(int32_t(x) - 65536L);
}

inline int16_t distance16(int16_t to, int16_t from) {
    return signed16(uint16_t(uint16_t(to) - uint16_t(from)));
}

// Interpolate on the 16-bit ring. Round ties towards the higher unwrapped
// value. Only used after a gap, never in the normal receive path.
inline int16_t between(int16_t a, int16_t b, uint8_t i, uint8_t d) {
    int32_t t = int32_t(distance16(b, a)) * i + d / 2;
    int32_t q = t >= 0 ? t / d : -((-t + d - 1) / d);
    return signed16(uint16_t(int32_t(a) + q));
}

inline uint16_t read16(const uint8_t *p) {
    return uint16_t(p[0] | (uint16_t(p[1]) << 8));
}

inline void write16(uint8_t *p, uint16_t x) {
    p[0] = uint8_t(x);
    p[1] = uint8_t(x >> 8);
}

// CRC-16/IBM-3740 (CCITT-FALSE), unrolled one byte at a time.
inline uint16_t update(uint16_t crc, uint8_t b) {
    uint8_t x = uint8_t((crc >> 8) ^ b);
    x ^= x >> 4;
    return uint16_t((crc << 8) ^ (uint16_t(x) << 12) ^ (uint16_t(x) << 5) ^ x);
}

template<uint8_t N>
uint16_t check(const uint8_t *header, uint8_t size, const int16_t *v) {
    // Bind the channel count and the *reconstructed* values, including
    // the high bits not carried in compressed packets.
    uint16_t crc = update(update(0xffff, 0x51), N);
    for (uint8_t j = 0; j < size; ++j) crc = update(crc, header[j]);
    for (uint8_t j = 0; j < N; ++j) {
        crc = update(crc, uint8_t(v[j]));
        crc = update(crc, uint8_t(uint16_t(v[j]) >> 8));
    }
    return crc;
}

// Short COBS only. Every raw frame here is shorter than 254 bytes.
inline uint8_t stuff(const uint8_t *in, uint8_t n, uint8_t *out) {
    uint8_t mark = 0, pos = 1;
    for (uint8_t i = 0; i < n; ++i) {
        if (in[i]) out[pos++] = in[i];
        else {
            out[mark] = uint8_t(pos - mark);
            mark = pos++;
        }
    }
    out[mark] = uint8_t(pos - mark);
    out[pos++] = 0;
    return pos;
}

inline bool unstuff(uint8_t *p, uint8_t n) {
    uint8_t r = 0, w = 0;
    while (r < n) {
        uint8_t count = p[r++];
        if (!count || count - 1 > n - r) return false;
        while (--count) p[w++] = p[r++];
        if (r < n) p[w++] = 0;
    }
    return w + 1 == n;
}

inline uint8_t bitsNeeded(int16_t x) {
    if (!x) return 0;
    uint16_t u = x < 0 ? uint16_t(~uint16_t(x)) : uint16_t(x);
    uint8_t n = 1;
    while (u) { ++n; u >>= 1; }
    return n;
}

inline uint16_t maskBits(uint8_t width) {
    return uint16_t((uint32_t(1) << width) - 1);
}

inline uint8_t octets(uint16_t bits) { return uint8_t((bits + 7) / 8); }

} // namespace detail

template<uint8_t N>
class Encoder {
    static_assert(N >= 1 && N <= 16, "Use 1 to 16 channels");
    int16_t history_[4][N];
    uint16_t seq_;
    uint8_t used_;

    const int16_t *back(uint8_t age) const {
        return history_[uint16_t(seq_ - age) & 3];
    }

    // This is an exact test of the interpolation rule without division.
    // -d <= 2*(i*delta - d*actual) < d iff actual == round(i*delta/d).
    bool matches(const int16_t *now, uint8_t d) const {
        const int16_t *a = back(d);
        for (uint8_t j = 0; j < N; ++j) {
            const int32_t delta = detail::distance16(now[j], a[j]);
            for (uint8_t i = 1; i < d; ++i) {
                int32_t actual = detail::distance16(back(d - i)[j], a[j]);
                int32_t err = 2 * (i * delta - d * actual);
                if (err < -int(d) || err >= d) return false;
            }
        }
        return true;
    }

    // Choose the smallest byte count. For outliers we can send selected
    // channels as full words while the rest share a short width.
    uint8_t choose(const int16_t *v, uint16_t &wide) const {
        if (used_ < 4) return 17;          // startup
        if ((seq_ & 31) == 0) return 16;   // periodic absolute
        uint8_t need[N], common = 0;
        for (uint8_t j = 0; j < N; ++j) {
            uint8_t width = 0;
            for (uint8_t age = 1; age <= 4; ++age) {
                uint8_t b = detail::bitsNeeded(detail::distance16(v[j], back(age)[j]));
                if (b > width) width = b;
            }
            need[j] = width;
            if (width > common) common = width;
        }
        uint8_t best = detail::octets(N * common);
        uint8_t mode = best == 2 * N ? 16 : common;
        const uint8_t overhead = detail::octets(N);
        // Only a width that actually occurs can improve on a smaller one.
        uint16_t tried = 0;
        for (uint8_t j = 0; j < N; ++j) {
            const uint8_t b = need[j];
            if (b >= common || b > 13 || (tried & (uint16_t(1) << b))) continue;
            tried |= uint16_t(1) << b;
            if (overhead + detail::octets(16 + (N-1)*b) > best) continue;
            uint16_t mask = 0, bits = 0;
            for (uint8_t k = 0; k < N; ++k) {
                if (need[k] > b) { mask |= uint16_t(1) << k; bits += 16; }
                else bits += b;
            }
            uint8_t bytes = overhead + detail::octets(bits);
            if (bytes < best || (bytes == best && mode >= 18 && 18 + b < mode)) {
                best = bytes;
                mode = uint8_t(18 + b);
                wide = mask;
            }
        }
        return mode;
    }

public:
    enum { MaxWire = 7 + 2 * N };
    Encoder() : seq_(0), used_(0) {}
    void reset() { seq_ = 0; used_ = 0; }

    uint8_t encode(const int16_t (&v)[N], uint8_t (&wire)[MaxWire]) {
        uint8_t raw[MaxWire - 2];
        uint16_t wide = 0;
        const uint8_t mode = choose(v, wide);
        raw[0] = mode;
        // START is a hard boundary. Never bridge two successive restarts.
        for (uint8_t d = 2; used_ == 4 && d <= 4; ++d)
            if (matches(v, d)) raw[0] |= uint8_t(1u << (d + 3));
        detail::write16(raw + 1, seq_);
        uint8_t head = 3;
        if (mode >= 18) {
            raw[head++] = uint8_t(wide);
            if (N > 8) raw[head++] = uint8_t(wide >> 8);
        }
        uint8_t pos = head;
        if (mode == 16 || mode == 17) {
            for (uint8_t j = 0; j < N; ++j, pos += 2)
                detail::write16(raw + pos, uint16_t(v[j]));
        } else {
            uint8_t base = mode >= 18 ? uint8_t(mode - 18) : mode;
            uint32_t acc = 0;
            uint8_t bits = 0;
            for (uint8_t j = 0; j < N; ++j) {
                uint8_t b = (wide & (uint16_t(1) << j)) ? 16 : base;
                acc |= uint32_t(uint16_t(v[j]) & detail::maskBits(b)) << bits;
                bits += b;
                while (bits >= 8) { raw[pos++] = uint8_t(acc); acc >>= 8; bits -= 8; }
            }
            if (bits) raw[pos++] = uint8_t(acc);
        }
        detail::write16(raw + pos, detail::check<N>(raw, head, v));
        memcpy(history_[seq_ & 3], v, sizeof(v));
        if (used_ < 4) ++used_;
        ++seq_;
        return detail::stuff(raw, uint8_t(pos + 2), wire);
    }
};

enum Result { More, Accepted, Invalid, NeedKey, Duplicate };

template<uint8_t N>
class Decoder {
    static_assert(N >= 1 && N <= 16, "Use 1 to 16 channels");
    uint8_t packet_[Encoder<N>::MaxWire - 1];
    uint8_t fill_;
    bool overflow_, ready_;
    uint16_t seq_;
    int16_t last_[N];

    template<class Sink>
    Result decode(uint8_t n, Sink &emit) {
        if (n < 6 || !detail::unstuff(packet_, n)) return Invalid;
        const uint8_t end = uint8_t(n - 3); // CRC position after unstuffing
        const uint8_t ctrl = packet_[0], mode = ctrl & 31;
        const uint16_t seq = detail::read16(packet_ + 1);
        const bool start = mode == 17;
        if (start && (seq > 3 || ctrl != 17)) return Invalid;
        const bool sameRun = ready_ && !start;
        const uint16_t gap = sameRun ? uint16_t(seq - seq_) : 0;
        const bool absolute = mode == 16 || start;
        if (!start && ready_ && !gap) return Duplicate;
        if (!absolute && (!sameRun || gap > 4)) return NeedKey;
        uint8_t head = 3;
        uint16_t wide = 0;
        if (mode >= 18) {
            if (end < head + detail::octets(N)) return Invalid;
            wide = packet_[head++];
            if (N > 8) wide |= uint16_t(packet_[head++]) << 8;
            if (!wide || wide >= detail::maskBits(N)) return Invalid;
        }
        const uint8_t base = absolute ? 16 : (mode >= 18 ? uint8_t(mode - 18) : mode);
        uint8_t pos = head, bits = 0;
        uint32_t acc = 0;
        int16_t v[N];
        for (uint8_t j = 0; j < N; ++j) {
            const uint8_t b = (wide & (uint16_t(1) << j)) ? 16 : base;
            while (bits < b) {
                if (pos >= end) return Invalid;
                acc |= uint32_t(packet_[pos++]) << bits;
                bits += 8;
            }
            const uint16_t mask = detail::maskBits(b);
            const uint16_t low = uint16_t(acc) & mask;
            acc >>= b;
            bits -= b;
            if (b == 16) v[j] = detail::signed16(low);
            else if (!b) v[j] = last_[j];
            else {
                const uint16_t half = uint16_t(1) << (b - 1);
                const uint16_t ref = uint16_t(last_[j]);
                const uint16_t offset = uint16_t(low - ref + half) & mask;
                v[j] = detail::signed16(uint16_t(ref + offset - half));
            }
        }
        if (pos != end || acc || detail::read16(packet_ + end) != detail::check<N>(packet_, head, v))
            return Invalid;
        // No callbacks or state changes until all checks have passed.
        if (gap >= 2 && gap <= 4 && (ctrl & (1u << (gap + 3)))) {
            int16_t mid[N];
            for (uint8_t i = 1; i < gap; ++i) {
                for (uint8_t j = 0; j < N; ++j)
                    mid[j] = detail::between(last_[j], v[j], i, uint8_t(gap));
                emit(uint16_t(seq_ + i), mid, true);
            }
        }
        memcpy(last_, v, sizeof(v));
        seq_ = seq;
        ready_ = true;
        emit(seq, static_cast<const int16_t *>(last_), false);
        return Accepted;
    }

public:
    Decoder() { reset(); }
    void reset() {
        fill_ = 0;
        overflow_ = ready_ = false;
        seq_ = 0;
    }

    // Sink signature: void(uint16_t seq, const int16_t *values, bool recovered).
    // Copy values before returning if needed. Do not re-enter this decoder.
    template<class Sink>
    Result feed(uint8_t b, Sink &&emit) {
        if (b) {
            if (fill_ < sizeof(packet_)) packet_[fill_++] = b;
            else overflow_ = true;
            return More;
        }
        const uint8_t n = fill_;
        fill_ = 0;
        if (overflow_) { overflow_ = false; return Invalid; }
        return n ? decode(n, emit) : More;
    }
};
} // namespace strideseal
#endif
