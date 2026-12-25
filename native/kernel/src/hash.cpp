#include "echelon_forge/kernel/hash.h"

#include <algorithm>
#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>

namespace echelon_forge::kernel {

// Shared byte-oriented SHA-256 primitive. Callers own canonicalization,
// domain separation, versioning, and contract field selection; this primitive
// owns only the compression and hexadecimal digest mechanics.
std::string sha256_hex(std::string_view input) {
    constexpr std::array<std::uint32_t, 64> constants = {
        0x428a2f98U, 0x71374491U, 0xb5c0fbcfU, 0xe9b5dba5U, 0x3956c25bU, 0x59f111f1U, 0x923f82a4U,
        0xab1c5ed5U, 0xd807aa98U, 0x12835b01U, 0x243185beU, 0x550c7dc3U, 0x72be5d74U, 0x80deb1feU,
        0x9bdc06a7U, 0xc19bf174U, 0xe49b69c1U, 0xefbe4786U, 0x0fc19dc6U, 0x240ca1ccU, 0x2de92c6fU,
        0x4a7484aaU, 0x5cb0a9dcU, 0x76f988daU, 0x983e5152U, 0xa831c66dU, 0xb00327c8U, 0xbf597fc7U,
        0xc6e00bf3U, 0xd5a79147U, 0x06ca6351U, 0x14292967U, 0x27b70a85U, 0x2e1b2138U, 0x4d2c6dfcU,
        0x53380d13U, 0x650a7354U, 0x766a0abbU, 0x81c2c92eU, 0x92722c85U, 0xa2bfe8a1U, 0xa81a664bU,
        0xc24b8b70U, 0xc76c51a3U, 0xd192e819U, 0xd6990624U, 0xf40e3585U, 0x106aa070U, 0x19a4c116U,
        0x1e376c08U, 0x2748774cU, 0x34b0bcb5U, 0x391c0cb3U, 0x4ed8aa4aU, 0x5b9cca4fU, 0x682e6ff3U,
        0x748f82eeU, 0x78a5636fU, 0x84c87814U, 0x8cc70208U, 0x90befffaU, 0xa4506cebU, 0xbef9a3f7U,
        0xc67178f2U,
    };
    std::array<std::uint32_t, 8> state = {
        0x6a09e667U, 0xbb67ae85U, 0x3c6ef372U, 0xa54ff53aU,
        0x510e527fU, 0x9b05688cU, 0x1f83d9abU, 0x5be0cd19U,
    };

    const auto compress = [&](const char *block) {
        const auto byte = [block](std::size_t index) {
            return static_cast<std::uint32_t>(static_cast<std::uint8_t>(block[index]));
        };
        std::array<std::uint32_t, 64> words{};
        for (std::size_t index = 0; index < 16U; ++index) {
            const std::size_t base = index * 4U;
            words[index] = (byte(base) << 24U) | (byte(base + 1U) << 16U) |
                           (byte(base + 2U) << 8U) | byte(base + 3U);
        }
        for (std::size_t index = 16U; index < words.size(); ++index) {
            const std::uint32_t sigma0 = std::rotr(words[index - 15U], 7) ^
                                         std::rotr(words[index - 15U], 18) ^
                                         (words[index - 15U] >> 3U);
            const std::uint32_t sigma1 = std::rotr(words[index - 2U], 17) ^
                                         std::rotr(words[index - 2U], 19) ^
                                         (words[index - 2U] >> 10U);
            words[index] = words[index - 16U] + sigma0 + words[index - 7U] + sigma1;
        }

        auto [a, b, c, d, e, f, g, h] = state;
        for (std::size_t index = 0; index < words.size(); ++index) {
            const std::uint32_t sum1 = std::rotr(e, 6) ^ std::rotr(e, 11) ^ std::rotr(e, 25);
            const std::uint32_t choose = (e & f) ^ (~e & g);
            const std::uint32_t temp1 = h + sum1 + choose + constants[index] + words[index];
            const std::uint32_t sum0 = std::rotr(a, 2) ^ std::rotr(a, 13) ^ std::rotr(a, 22);
            const std::uint32_t majority = (a & b) ^ (a & c) ^ (b & c);
            const std::uint32_t temp2 = sum0 + majority;
            h = g;
            g = f;
            f = e;
            e = d + temp1;
            d = c;
            c = b;
            b = a;
            a = temp1 + temp2;
        }
        state[0] += a;
        state[1] += b;
        state[2] += c;
        state[3] += d;
        state[4] += e;
        state[5] += f;
        state[6] += g;
        state[7] += h;
    };

    // Full blocks are read in place. Only the tail is copied, beside its padding
    // and length, which need a second block when fewer than nine bytes remain.
    const std::size_t tail_size = input.size() % 64U;
    const std::size_t tail_offset = input.size() - tail_size;
    for (std::size_t offset = 0; offset < tail_offset; offset += 64U) {
        compress(input.data() + offset);
    }
    std::array<char, 128> tail{};
    std::copy_n(input.data() + tail_offset, tail_size, tail.begin());
    tail[tail_size] = '\x80';
    const std::size_t padded_size = tail_size < 56U ? 64U : 128U;
    const std::uint64_t bit_length = static_cast<std::uint64_t>(input.size()) * 8U;
    for (std::size_t index = 0; index < 8U; ++index) {
        tail[padded_size - 1U - index] = static_cast<char>((bit_length >> (index * 8U)) & 0xffU);
    }
    for (std::size_t offset = 0; offset < padded_size; offset += 64U) {
        compress(tail.data() + offset);
    }

    constexpr std::string_view digits = "0123456789abcdef";
    std::string output(64, '0');
    std::size_t position = 0;
    for (const std::uint32_t word : state) {
        for (int shift = 28; shift >= 0; shift -= 4) {
            output[position++] = digits[(word >> shift) & 0xfU];
        }
    }
    return output;
}

} // namespace echelon_forge::kernel
