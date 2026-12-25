#pragma once

#include "echelon_forge/kernel/result.h"

#include <string>

namespace echelon_forge::kernel {

class JsonCursor;

// Value encoding for authority_integer_admission.v1: Unicode scalars, no NFC,
// UTF-16 object-key order, ordered arrays and integers in +/-9007199254740991.
// These are canonical_json.v2 bytes on the integer-only admitted domain, not a
// fractional/binary64 encoder or the distinct sorted_utf8_json.v1 profile.
//
// Structural ingress belongs to parse_json. Floating cursor kinds fail, while
// owners still reject document BOM and lexical -0 before parsing: a cursor
// deliberately retains number kinds, not every original token (-0 is zero).
// Traversal is recursive. A failure identifies the original cursor path and
// exposes no partial bytes; allocation or standard-library failures can throw.
// This optional compiled API belongs to EchelonForge::kernel_json, not the core.
[[nodiscard]] Result<std::string> canonical_json_integer_utf16(const JsonCursor &value);

} // namespace echelon_forge::kernel
