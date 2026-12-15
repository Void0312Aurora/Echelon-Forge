#pragma once

#include <string>
#include <string_view>

namespace echelon_forge::kernel {

// Exact byte hashing only. Callers retain field projection, canonical encoding,
// digest framing and admission; embedded NUL and arbitrary bytes are supported.
[[nodiscard]] std::string sha256_hex(std::string_view input);

} // namespace echelon_forge::kernel
