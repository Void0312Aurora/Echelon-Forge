#include "runtime/contracts/identity_artifacts/runtime_identity_artifact.h"

#include <echelon_forge/kernel/hash.h>
#include <echelon_forge/kernel/identity.h>
#include <echelon_forge/kernel/json.h>

#include <nlohmann/json.hpp>

#include <array>
#include <charconv>
#include <cstdint>
#include <optional>
#include <system_error>
#include <type_traits>
#include <utility>
#include <vector>

namespace echelon_forge::runtime_contracts::identity_artifacts {
namespace {

using Json = nlohmann::json;
using Cursor = kernel::JsonCursor;
using ArtifactResult = kernel::Result<IdentityArtifact>;
using ValueResult = kernel::Result<PassiveIdentityValue>;

template <typename T> struct Shape;

// Each visitor follows the existing generated DTO field list, not native
// memory/layout. Any field change must be reviewed against the frozen Python
// v1 mapping and cross-language qualification. Only uint64 and existing
// nested DTOs can be projected.
template <> struct Shape<v1::RuntimeIdentity128> {
    static constexpr std::string_view kind = "runtime_identity_128";
    template <typename V, typename F> static void visit(V &v, F &&field) {
#define EF_RUNTIME_IDENTITY_128_FIELD(type, name, default_value) field(#name, v.name);
#include <echelon_forge/runtime_contracts/detail/runtime_identity_128_fields.inc>
    }
};

template <> struct Shape<v1::RuntimeHostIdentity> {
    static constexpr std::string_view kind = "runtime_host_identity";
    template <typename V, typename F> static void visit(V &v, F &&field) {
#define EF_RUNTIME_HOST_IDENTITY_FIELD(type, name, default_value) field(#name, v.name);
#include <echelon_forge/runtime_contracts/detail/runtime_host_identity_fields.inc>
    }
};

template <> struct Shape<v1::RuntimeIncarnationRef> {
    static constexpr std::string_view kind = "runtime_incarnation_ref";
    template <typename V, typename F> static void visit(V &v, F &&field) {
#define EF_RUNTIME_INCARNATION_REF_FIELD(type, name, default_value) field(#name, v.name);
#include <echelon_forge/runtime_contracts/detail/runtime_incarnation_ref_fields.inc>
    }
};

template <> struct Shape<v1::RuntimeWorldRef> {
    static constexpr std::string_view kind = "runtime_world_ref";
    template <typename V, typename F> static void visit(V &v, F &&field) {
#define EF_RUNTIME_WORLD_REF_FIELD(type, name, default_value) field(#name, v.name);
#include <echelon_forge/runtime_contracts/detail/runtime_world_ref_fields.inc>
    }
};

template <> struct Shape<v1::RuntimeEntityRef> {
    static constexpr std::string_view kind = "runtime_entity_ref";
    template <typename V, typename F> static void visit(V &v, F &&field) {
#define EF_RUNTIME_ENTITY_REF_FIELD(type, name, default_value) field(#name, v.name);
#include <echelon_forge/runtime_contracts/detail/runtime_entity_ref_fields.inc>
    }
};

template <> struct Shape<v1::RuntimeEpisodeRef> {
    static constexpr std::string_view kind = "runtime_episode_ref";
    template <typename V, typename F> static void visit(V &v, F &&field) {
#define EF_RUNTIME_EPISODE_REF_FIELD(type, name, default_value) field(#name, v.name);
#include <echelon_forge/runtime_contracts/detail/runtime_episode_ref_fields.inc>
    }
};

template <> struct Shape<v1::RuntimeRequestRef> {
    static constexpr std::string_view kind = "runtime_request_ref";
    template <typename V, typename F> static void visit(V &v, F &&field) {
#define EF_RUNTIME_REQUEST_REF_FIELD(type, name, default_value) field(#name, v.name);
#include <echelon_forge/runtime_contracts/detail/runtime_request_ref_fields.inc>
    }
};

template <> struct Shape<v1::RuntimeResultRef> {
    static constexpr std::string_view kind = "runtime_result_ref";
    template <typename V, typename F> static void visit(V &v, F &&field) {
#define EF_RUNTIME_RESULT_REF_FIELD(type, name, default_value) field(#name, v.name);
#include <echelon_forge/runtime_contracts/detail/runtime_result_ref_fields.inc>
    }
};

kernel::Diagnostic issue(std::string code, std::string_view path, std::string detail) {
    return {std::move(code), std::string(path), {}, std::move(detail)};
}

template <typename T> Json encode_value(const T &value) {
    if constexpr (std::is_same_v<T, std::uint64_t>) {
        // 20 bytes hold the entire uint64 decimal range without locale or
        // signed conversion. Preserve even zero as passive value metadata.
        std::array<char, 20> text{};
        const auto converted = std::to_chars(text.data(), text.data() + text.size(), value);
        return std::string(text.data(), converted.ptr);
    } else {
        Json object = Json::object();
        Shape<T>::visit(value, [&](std::string_view name, const auto &field) {
            object[std::string(name)] = encode_value(field);
        });
        return object;
    }
}

enum class WordEncoding { decimal_text, integer_token };

template <typename T>
kernel::Status decode_value(const Cursor &cursor, T &value, WordEncoding encoding) {
    if constexpr (std::is_same_v<T, std::uint64_t>) {
        if (encoding == WordEncoding::integer_token) {
            auto number = kernel::read_uint64(cursor);
            if (!number) {
                return kernel::Status::failure(number.error());
            }
            value = number.value();
            return kernel::Status::success();
        }
        auto text_result = kernel::read_string(cursor);
        if (!text_result) {
            return kernel::Status::failure(text_result.error());
        }
        const auto &text = text_result.value();
        const auto invalid = [&] {
            return kernel::Status::failure(issue("identity_artifact.invalid_uint64", cursor.path(),
                                                 "expected canonical uint64 decimal text"));
        };
        if (text.empty() || text.size() > 20 || (text.size() > 1 && text.front() == '0')) {
            return invalid();
        }
        for (const char c : text) {
            if (c < '0' || c > '9') {
                return invalid();
            }
        }
        std::uint64_t word = 0;
        const auto converted = std::from_chars(text.data(), text.data() + text.size(), word);
        if (converted.ec != std::errc{} || converted.ptr != text.data() + text.size()) {
            return invalid();
        }
        value = word;
    } else {
        std::vector<std::string_view> names;
        Shape<T>::visit(value, [&](std::string_view name, auto &) { names.push_back(name); });
        const auto issues = kernel::exact_object(cursor, names);
        if (!issues.empty()) {
            return kernel::Status::failure(issues.front());
        }
        std::optional<kernel::Diagnostic> error;
        Shape<T>::visit(value, [&](std::string_view name, auto &field) {
            if (error) {
                return;
            }
            auto child = cursor.member(name);
            if (!child) {
                error = child.error();
                return;
            }
            auto decoded = decode_value(child.value(), field, encoding);
            if (!decoded) {
                error = decoded.error();
            }
        });
        if (error) {
            return kernel::Status::failure(std::move(*error));
        }
    }
    return kernel::Status::success();
}

template <typename T> ValueResult decode_identity(const Cursor &cursor, WordEncoding encoding) {
    T value{};
    auto decoded = decode_value(cursor, value, encoding);
    if (!decoded) {
        return ValueResult::failure(decoded.error());
    }
    return ValueResult::success(PassiveIdentityValue{value});
}

template <typename... Types>
ValueResult select_value(const Cursor &cursor, std::string_view kind,
                         WordEncoding encoding, const std::variant<Types...> *) {
    std::optional<ValueResult> result;
    // Every variant kind has exactly one owner and one generated field list.
    ((kind == Shape<Types>::kind ? (result.emplace(decode_identity<Types>(cursor, encoding)), void())
                                : void()),
     ...);
    if (!result) {
        return ValueResult::failure(issue("identity_artifact.unsupported_kind", "$.kind",
                                          "unsupported runtime identity kind"));
    }
    return std::move(*result);
}

} // namespace

kernel::Result<IdentityArtifact> project_runtime_identity_artifact(const PassiveIdentityValue &value) {
    const auto object = std::visit([](const auto &v) {
        using T = std::remove_cvref_t<decltype(v)>;
        return Json{{"schema_version", kSchemaVersion},
                    {"kind", Shape<T>::kind},
                    {"value", encode_value(v)}};
    }, value);
    // The ordinary JSON object is only a construction aid. The existing
    // Kernel parser and canonical writer own the actual bytes and UTF-16
    // ordering; the private backend dump is never the artifact identity.
    auto parsed = kernel::parse_json(object.dump());
    if (!parsed) {
        return ArtifactResult::failure(parsed.error());
    }
    auto encoded = kernel::canonical_json_integer_utf16(parsed.value().root());
    if (!encoded) {
        return ArtifactResult::failure(encoded.error());
    }
    auto digest = kernel::sha256_hex(encoded.value());
    return ArtifactResult::success({std::move(encoded).value(), std::move(digest)});
}

kernel::Result<IdentityArtifact>
project_runtime_identity_source(std::string_view bytes, std::string_view expected_kind,
                                std::string_view expected_source_sha256) {
    return project_runtime_identity_source(bytes, expected_kind, kSchemaVersion,
                                           {std::string(kDigestProfile), std::string(expected_source_sha256)});
}

kernel::Result<IdentityArtifact>
project_runtime_identity_source(std::string_view bytes, std::string_view expected_kind,
                                std::string_view expected_schema_version,
                                const kernel::ContentPin &expected_source_pin) {
    if (expected_schema_version != kSchemaVersion || expected_source_pin.profile != kDigestProfile) {
        return ArtifactResult::failure(issue("identity_source.profile_mismatch", "$",
                                             "unsupported artifact version or source digest profile"));
    }
    if (bytes.size() > kMaxArtifactBytes || kernel::sha256_hex(bytes) != expected_source_pin.digest) {
        return ArtifactResult::failure(issue("identity_source.bytes_mismatch", "$",
                                             "source does not match expected exact bytes"));
    }
    // The maintained Python source reader accepts UTF-8 JSON text without
    // a BOM. Kernel's broader structural parser remains unchanged.
    if (bytes.starts_with("\xEF\xBB\xBF")) {
        return ArtifactResult::failure(issue("identity_source.invalid_json", "$",
                                             "identity source must not contain a UTF-8 BOM"));
    }
    kernel::ParseOptions options;
    options.max_bytes = kMaxArtifactBytes;
    options.max_depth = 16;
    auto parsed = kernel::parse_json(bytes, options);
    if (!parsed) {
        return ArtifactResult::failure(parsed.error());
    }
    auto decoded = select_value(parsed.value().root(), expected_kind, WordEncoding::integer_token,
                                static_cast<const PassiveIdentityValue *>(nullptr));
    if (!decoded) {
        return ArtifactResult::failure(decoded.error());
    }
    return project_runtime_identity_artifact(decoded.value());
}

kernel::Result<PassiveIdentityValue>
read_runtime_identity_artifact(std::string_view bytes, std::string_view expected_kind,
                               std::string_view expected_sha256) {
    if (bytes.size() > kMaxArtifactBytes || kernel::sha256_hex(bytes) != expected_sha256) {
        return ValueResult::failure(issue("identity_artifact.bytes_mismatch", "$",
                                          "artifact does not match expected exact bytes"));
    }
    kernel::ParseOptions options;
    options.max_bytes = kMaxArtifactBytes;
    options.max_depth = 16;
    auto parsed = kernel::parse_json(bytes, options);
    if (!parsed) {
        return ValueResult::failure(parsed.error());
    }
    const auto root = parsed.value().root();
    auto issues = kernel::exact_object(root, {"schema_version", "kind", "value"});
    if (!issues.empty()) {
        return ValueResult::failure(std::move(issues.front()));
    }
    auto version = kernel::read_string(root.member("schema_version").value());
    auto kind = kernel::read_string(root.member("kind").value());
    if (!version || !kind || version.value() != kSchemaVersion || kind.value() != expected_kind) {
        return ValueResult::failure(issue("identity_artifact.profile_mismatch", "$",
                                          "artifact version or kind mismatch"));
    }
    auto decoded = select_value(root.member("value").value(), expected_kind, WordEncoding::decimal_text,
                                static_cast<const PassiveIdentityValue *>(nullptr));
    if (!decoded) {
        return decoded;
    }
    auto canonical = kernel::canonical_json_integer_utf16(root);
    if (!canonical || canonical.value() != bytes) {
        return ValueResult::failure(issue("identity_artifact.noncanonical", "$",
                                          "artifact bytes are not canonical"));
    }
    return decoded;
}

kernel::Result<VerifiedIdentityArtifact>
read_verified_runtime_identity_artifact(std::string_view bytes,
                                        const IdentityArtifactSelection &selection) {
    using VerifiedResult = kernel::Result<VerifiedIdentityArtifact>;
    if (selection.schema_version != kSchemaVersion || selection.pin.profile != kDigestProfile) {
        return VerifiedResult::failure(issue("identity_artifact.profile_mismatch", "$",
                                             "unsupported artifact version or digest profile"));
    }
    auto decoded = read_runtime_identity_artifact(bytes, selection.kind, selection.pin.digest);
    if (!decoded) {
        return VerifiedResult::failure(decoded.error());
    }
    return VerifiedResult::success(
        VerifiedIdentityArtifact(selection, std::string(bytes), std::move(decoded).value()));
}

} // namespace echelon_forge::runtime_contracts::identity_artifacts
