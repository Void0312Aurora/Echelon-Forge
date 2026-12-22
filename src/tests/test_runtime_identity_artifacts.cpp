#include "runtime/contracts/identity_artifacts/runtime_identity_artifact.h"

#include <echelon_forge/kernel/hash.h>
#include <doctest/doctest.h>

#include <array>
#include <limits>
#include <ostream>
#include <string>
#include <string_view>
#include <utility>

using namespace echelon_forge::runtime_contracts;
namespace artifact = identity_artifacts;

TEST_CASE(
    "passive identity artifact native projection agrees with all eight Python golden digests") {
    const v1::RuntimeIdentity128 word{std::numeric_limits<std::uint64_t>::max(),
                                      9007199254740993ULL};
    const v1::RuntimeHostIdentity host{word, {11, 12}};
    const v1::RuntimeIncarnationRef incarnation{host, 21};
    const v1::RuntimeWorldRef world{incarnation, 0, 31};
    const v1::RuntimeEntityRef entity{world, 41, 42};
    const v1::RuntimeEpisodeRef episode{world, {51, 52}, 53};
    const v1::RuntimeRequestRef request{episode, 61};
    const v1::RuntimeResultRef result{request};

    struct Golden {
        artifact::PassiveIdentityValue value;
        std::string_view kind;
        std::string_view digest;
    };
    const std::array<Golden, 8> golden{{
        {word, "runtime_identity_128",
         "1eb2192c3ded1cc36b2a4bc237e30896bc9f85d162f463ba9cf824ae6447a956"},
        {host, "runtime_host_identity",
         "e93a0da94ebb63b592550262cf98682a826360f4789f3f9f7883b880a93c7f99"},
        {incarnation, "runtime_incarnation_ref",
         "a0ab85f16b6a3b5ab590318ac169b13736fca6c13a90ef67f9edb9d2d5707aaf"},
        {world, "runtime_world_ref",
         "7639b7538f6081c6d46c7322b89e2c7047cdbebd915850557cc92d0176a90814"},
        {entity, "runtime_entity_ref",
         "76daa1433f8dc809877893a1a17d14c48f10e0e7cf6a1db225cfad2faa967e8b"},
        {episode, "runtime_episode_ref",
         "5608bebefd0754c53dcf1a9acac483411ec7f71d08fcd262f4ebdba8296c671c"},
        {request, "runtime_request_ref",
         "dfa7478e5586139bb358bca0e3a61b49cffcf7e5698d953887b84e0545e6bd08"},
        {result, "runtime_result_ref",
         "47882606bbc37d33cd63b8a831f236ce144ef8517a359d4334ccb68f5123a6ee"},
    }};
    for (const auto &row : golden) {
        CAPTURE(row.kind);
        auto projected = artifact::project_runtime_identity_artifact(row.value);
        REQUIRE(projected.ok());
        CHECK(projected.value().sha256 == row.digest);
        CHECK(echelon_forge::kernel::sha256_hex(projected.value().canonical_bytes) == row.digest);
        auto decoded = artifact::read_runtime_identity_artifact(projected.value().canonical_bytes,
                                                                row.kind, row.digest);
        REQUIRE(decoded.ok());
        CHECK(decoded.value() == row.value);
        const artifact::IdentityArtifactSelection selection{
            std::string(row.kind),
            std::string(artifact::kSchemaVersion),
            {std::string(artifact::kDigestProfile), std::string(row.digest)}};
        std::string original = projected.value().canonical_bytes;
        auto verified = artifact::read_verified_runtime_identity_artifact(original, selection);
        REQUIRE(verified.ok());
        original.clear(); // the returned bytes do not borrow caller storage
        CHECK(verified.value().canonical_bytes() == projected.value().canonical_bytes);
        CHECK(verified.value().value() == row.value);
        CHECK(verified.value().selection().pin == selection.pin);
        CHECK(verified.value().selection().schema_version == selection.schema_version);
        CHECK(verified.value().selection().kind == selection.kind);
    }
}

TEST_CASE("native reader refuses noncanonical, unexpected or out-of-range passive values") {
    using echelon_forge::kernel::sha256_hex;
    const std::string kind = "runtime_identity_128";
    const auto valid = artifact::project_runtime_identity_artifact(v1::RuntimeIdentity128{1, 2});
    REQUIRE(valid.ok());
    const auto &bytes = valid.value().canonical_bytes;
    const auto &digest = valid.value().sha256;
    CHECK_FALSE(artifact::read_runtime_identity_artifact(bytes, "runtime_world_ref", digest).ok());
    CHECK_FALSE(artifact::read_runtime_identity_artifact(bytes, kind, std::string(64, '0')).ok());
    const auto altered_value = [&](std::string_view high) {
        return std::string("{\"kind\":\"runtime_identity_128\",\"schema_version\":"
                           "\"ef.runtime-identity-projection.v1\",\"value\":{\"high\":") +
               std::string(high) + ",\"low\":\"2\"}}";
    };
    for (const auto bad : {"1", "true", "\"01\"", "\"+1\"", "\"-1\"", "\"18446744073709551616\"",
                           "\"999999999999999999999\"", "\"\""}) {
        auto payload = altered_value(bad);
        CAPTURE(bad);
        CHECK_FALSE(
            artifact::read_runtime_identity_artifact(payload, kind, sha256_hex(payload)).ok());
    }
    const auto duplicate = std::string("{\"kind\":\"runtime_identity_128\",\"schema_version\":\"ef."
                                       "runtime-identity-projection.v1\","
                                       "\"value\":{\"high\":\"1\",\"high\":\"1\",\"low\":\"2\"}}");
    const auto extra = std::string("{\"kind\":\"runtime_identity_128\",\"schema_version\":\"ef."
                                   "runtime-identity-projection.v1\","
                                   "\"value\":{\"extra\":\"0\",\"high\":\"1\",\"low\":\"2\"}}");
    const auto escaped = std::string("{\"kind\":\"runtime_identity_128\",\"schema_version\":\"ef."
                                     "runtime-identity-projection.v1\","
                                     "\"value\":{\"h\\u0069gh\":\"1\",\"low\":\"2\"}}");
    for (const auto &invalid : {bytes + "\n", duplicate, extra, escaped,
                                std::string(artifact::kMaxArtifactBytes + 1, ' ')}) {
        CHECK_FALSE(
            artifact::read_runtime_identity_artifact(invalid, kind, sha256_hex(invalid)).ok());
    }
    // Same-build structural well_formed() and live validity are not projection
    // conditions; an invalid-shaped diagnostic value remains representable.
    const artifact::PassiveIdentityValue zero = v1::RuntimeResultRef{};
    auto passive_zero = artifact::project_runtime_identity_artifact(zero);
    REQUIRE(passive_zero.ok());
    auto decoded = artifact::read_runtime_identity_artifact(
        passive_zero.value().canonical_bytes, "runtime_result_ref", passive_zero.value().sha256);
    REQUIRE(decoded.ok());
    CHECK(decoded.value() == zero);
    CHECK_FALSE(std::get<v1::RuntimeResultRef>(decoded.value()).well_formed());
}

TEST_CASE("native source projection is independently pinned and strictly typed") {
    using echelon_forge::kernel::sha256_hex;
    const std::string kind = "runtime_identity_128";
    const std::string source = R"({"low":9007199254740993, "high":18446744073709551615})";
    auto projected = artifact::project_runtime_identity_source(source, kind, sha256_hex(source));
    REQUIRE(projected.ok());
    const auto expected = artifact::project_runtime_identity_artifact(
        v1::RuntimeIdentity128{std::numeric_limits<std::uint64_t>::max(), 9007199254740993ULL});
    REQUIRE(expected.ok());
    CHECK(projected.value().canonical_bytes == expected.value().canonical_bytes);
    CHECK(projected.value().sha256 == expected.value().sha256);
    CHECK_FALSE(artifact::project_runtime_identity_source(source, kind, std::string(64, '0')).ok());
    CHECK_FALSE(
        artifact::project_runtime_identity_source(source, "unsupported", sha256_hex(source)).ok());
    for (const auto *bad :
         {R"({"high":1,"low":-1})", R"({"high":1,"low":18446744073709551616})",
          R"({"high":1,"low":1.0})", R"({"high":1,"low":1e0})", R"({"high":1,"low":"2"})",
          R"({"high":1,"low":true})", R"({"high":1,"high":2,"low":3})", R"({"low":1})",
          R"({"high":1,"low":2,"extra":3})"}) {
        CAPTURE(bad);
        CHECK_FALSE(artifact::project_runtime_identity_source(bad, kind, sha256_hex(bad)).ok());
    }
    const std::string bom_source = "\xEF\xBB\xBF" + source;
    CHECK_FALSE(
        artifact::project_runtime_identity_source(bom_source, kind, sha256_hex(bom_source)).ok());
    const std::string oversized(artifact::kMaxArtifactBytes + 1, ' ');
    CHECK_FALSE(
        artifact::project_runtime_identity_source(oversized, kind, sha256_hex(oversized)).ok());
}

TEST_CASE("explicit passive artifact selection refuses unsupported profile version pin and kind") {
    using echelon_forge::kernel::sha256_hex;
    const auto projected =
        artifact::project_runtime_identity_artifact(v1::RuntimeIdentity128{1, 2});
    REQUIRE(projected.ok());
    const artifact::IdentityArtifactSelection selected{
        "runtime_identity_128",
        std::string(artifact::kSchemaVersion),
        {std::string(artifact::kDigestProfile), projected.value().sha256}};
    const auto &bytes = projected.value().canonical_bytes;
    REQUIRE(artifact::read_verified_runtime_identity_artifact(bytes, selected).ok());
    for (const auto &bad : std::array<artifact::IdentityArtifactSelection, 4>{{
             {"runtime_identity_128", "ef.runtime-identity-projection.v2", selected.pin},
             {"runtime_identity_128",
              selected.schema_version,
              {"other-profile", selected.pin.digest}},
             {"runtime_identity_128",
              selected.schema_version,
              {selected.pin.profile, std::string(64, '0')}},
             {"runtime_world_ref", selected.schema_version, selected.pin},
         }}) {
        CHECK_FALSE(artifact::read_verified_runtime_identity_artifact(bytes, bad).ok());
    }
    const auto source = std::string(R"({"high":1,"low":2})");
    const echelon_forge::kernel::ContentPin source_pin{std::string(artifact::kDigestProfile),
                                                       sha256_hex(source)};
    const auto from_source = artifact::project_runtime_identity_source(
        source, selected.kind, selected.schema_version, source_pin);
    REQUIRE(from_source.ok());
    CHECK(from_source.value().canonical_bytes == bytes);
    CHECK_FALSE(artifact::project_runtime_identity_source(
                    source, selected.kind, "ef.runtime-identity-projection.v2", source_pin)
                    .ok());
    CHECK_FALSE(artifact::project_runtime_identity_source(source, selected.kind,
                                                          selected.schema_version,
                                                          {"other-profile", source_pin.digest})
                    .ok());
}
