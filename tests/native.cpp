// Host interop runner and a timed, allocation-free encode/decode loop.
#include "StrideSeal.h"
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>

using namespace strideseal;

template<uint8_t N>
int exchange() {
    Encoder<N> tx;
    Decoder<N> rx;
    uint8_t wire[Encoder<N>::MaxWire];
    std::string op;
    while (std::cin >> op) {
        if (op == "e") {
            int16_t values[N];
            for (auto &v : values) if (!(std::cin >> v)) return 2;
            uint8_t n = tx.encode(values, wire);
            for (uint8_t i = 0; i < n; ++i) std::printf("%02x", unsigned(wire[i]));
        } else if (op == "d") {
            std::string hex;
            if (!(std::cin >> hex) || hex.size() % 2) return 2;
            for (size_t j = 0; j < hex.size(); j += 2) {
                const auto byte = uint8_t(std::stoul(hex.substr(j, 2), nullptr, 16));
                rx.feed(byte, [](uint16_t seq, const int16_t *v, bool repaired) {
                    std::printf("%u%c", unsigned(seq), repaired ? 'R' : 'L');
                    for (uint8_t k = 0; k < N; ++k) std::printf(",%d", int(v[k]));
                    std::printf("|");
                });
            }
        } else return 2;
        std::printf("\n");
    }
    return 0;
}

int benchmark() {
    Encoder<6> tx;
    Decoder<6> rx;
    uint8_t wire[Encoder<6>::MaxWire];
    const uint32_t count = 250000;
    uint32_t verified = 0, bytes = 0;
    int16_t v[6];
    const auto start = std::chrono::steady_clock::now();
    for (uint32_t i = 0; i < count; ++i) {
        const int t = int(i % 2000);
        for (int j = 0; j < 6; ++j) v[j] = int16_t((t < 1000 ? t : 2000 - t) * (j - 2));
        const uint8_t n = tx.encode(v, wire);
        bytes += n;
        for (uint8_t j = 0; j < n; ++j) {
            rx.feed(wire[j], [&](uint16_t seq, const int16_t *read, bool repaired) {
                if (seq != uint16_t(i) || repaired || std::memcmp(v, read, sizeof(v))) std::abort();
                ++verified;
            });
        }
    }
    const double elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
    std::printf("Host CPU: %u verified, %.3f us/sample incl. generation, encode, decode and compare. "
                "%.3f bytes/sample. Encoder %zu B, decoder %zu B (host objects only).\n",
                unsigned(verified), elapsed * 1e6 / count, double(bytes)/count, sizeof(tx), sizeof(rx));
    return verified != count;
}

int main(int argc, char **argv) {
    if (argc == 1) return benchmark();
    switch (std::atoi(argv[1])) {
        case 1: return exchange<1>();
        case 3: return exchange<3>();
        case 6: return exchange<6>();
        case 8: return exchange<8>();
        case 9: return exchange<9>();
        case 16: return exchange<16>();
        default: return 2;
    }
}
