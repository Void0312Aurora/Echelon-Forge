#include "components/basic/stable_identity.h"
#include "components/basic/tags.h"
#include "content/unit_catalog.h"
#include "core/engine/world_batch_runtime.h"
#include "core/engine/testing/simulation_kernel_composition_test_access.h"
#include "core/engine/native_world_state_codec.h"
#include "echelon_forge/kernel/hash.h"
#include "models/core/default_unit_factory.h"
#include "models/environment/eastern_plain_fixture_data.h"
#include "runtime/facade/runtime_facade.h"
#include "runtime/facade/internal/testing/runtime_facade_test_access.h"
#include "systems/system_contribution_registry.h"

#include <doctest/doctest.h>
#include <nlohmann/json.hpp>

#include <atomic>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <map>
#include <utility>

namespace {
namespace fs = std::filesystem;
using nlohmann::json;
namespace kernel = echelon_forge::kernel;

struct CatalogFixture {
    fs::path root;
    json manifest{{"schema_version", "echelon_forge.unit_catalog.v1"},
                  {"catalog_id", "engineering.selected_catalog"},
                  {"exact_version", "1"},
                  {"members", json::array()}};

    CatalogFixture() {
        static std::atomic<std::uint64_t> sequence{0};
        root = fs::temp_directory_path() /
               ("ef-unit-catalog-" +
                std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()) + "-" +
                std::to_string(++sequence));
        fs::create_directories(root);
    }
    ~CatalogFixture() {
        std::error_code error;
        fs::remove_all(root, error);
    }
    void write(const std::string &path, const std::string &bytes) const {
        std::ofstream output(root / path, std::ios::binary);
        output << bytes;
        REQUIRE(output.good());
    }
    void add(const std::string &path, const json &document,
             const std::string &kind = "unit_definitions") {
        const auto bytes = document.dump();
        write(path, bytes);
        manifest["members"].push_back(
            {{"path", path},
             {"kind", kind},
             {"content_pin",
              {{"profile", "raw-file-sha256.v1"}, {"digest", kernel::sha256_hex(bytes)}}}});
    }
    runtime::content::UnitCatalogRequest request() {
        const auto bytes = manifest.dump();
        write("manifest.json", bytes);
        return {(root / "manifest.json").string(),
                "engineering.selected_catalog",
                "1",
                {"raw-file-sha256.v1", kernel::sha256_hex(bytes)}};
    }
    void simple() {
        add("selected.json",
            {{"name", "SelectedFacility"}, {"type", "Facility"}, {"health", {{"max_hp", 73.0}}}});
    }
};
} // namespace

TEST_SUITE("unit_catalog_admission") {
    TEST_CASE("selected closure uses existing mapper and independent retained lifetime") {
        CatalogFixture fixture;
        fixture.add(
            "platform.json",
            {{"name", "SelectedAircraft"},
             {"type", "Aircraft"},
             {"engine_ref", "SelectedEngine"},
             {"sensor_ref", "SelectedSensor"},
             {"ew_suite_ref", "SelectedEW"},
             {"hardpoints", json::array({{{"station_id", 1}, {"capacity_kg", 30.0}}})},
             {"default_loadout", {{"1", json::array({"SelectedStore", "SelectedStore"})}}}});
        fixture.add(
            "modules.json",
            {{"units",
              json::array({{{"name", "SelectedEngine"},
                            {"type", "Engine"},
                            {"engine", {{"mil_thrust_n", 1200.0}}}},
                           {{"name", "SelectedSensor"},
                            {"type", "Sensor"},
                            {"sensor", {{"max_range", 12345.0}}}},
                           {{"name", "SelectedEW"},
                            {"type", "EWSuite"},
                            {"rwr", {{"sensitivity_dbm", -93.0}}},
                            {"countermeasures", {{"chaff_count", 7}}}},
                           {{"name", "SelectedStore"}, {"type", "Missile"}, {"mass_kg", 10.0}}})}});
        const auto request = fixture.request();
        auto snapshot = content::read_unit_catalog(request.manifest_path, request.catalog_id,
                                                   request.exact_version, request.manifest_pin);
        fixture.write("platform.json", "removed source");
        fixture.write("shadow.json", R"({"ignored":true})");
        DefaultUnitFactory factory;
        auto prepared = factory.prepare_unit_catalog(snapshot);
        REQUIRE(factory.get_definition("Aircraft") != nullptr);
        CHECK(factory.get_definition("SelectedAircraft") == nullptr);
        prepared->commit();
        prepared->commit(); // already consumed, no rollback to the old table
        CHECK(factory.get_definition("Aircraft") == nullptr);
        REQUIRE(factory.get_definition("SelectedAircraft") != nullptr);
        CHECK(factory.get_definition("SelectedAircraft")->engine_ref == "SelectedEngine");
        CHECK(factory.get_definition("SelectedEngine")->engine_data.mil_thrust_n == 1200.0);
        flecs::world first_world;
        runtime::systems::register_default_component_contributions(first_world);
        first_world.set<StableIdentityState>({1, 42});
        const SpawnParams params{Side::Blue, 0.0, 0.0, 1000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0};
        const auto entity = factory.spawn(first_world, "SelectedAircraft", params);
        REQUIRE(entity.is_valid());
        REQUIRE(entity.get<Propulsion>() != nullptr);
        CHECK(entity.get<Propulsion>()->mil_thrust_n == 1200.0);
        REQUIRE(entity.get<Sensor>() != nullptr);
        CHECK(entity.get<Sensor>()->max_range == 12345.0);
        REQUIRE(entity.get<RWR>() != nullptr);
        CHECK(entity.get<RWR>()->sensitivity_dbm == -93.0);
        REQUIRE(entity.get<Countermeasures>() != nullptr);
        CHECK(entity.get<Countermeasures>()->chaff_count == 7);
        REQUIRE(entity.get<Mass>() != nullptr);
        CHECK(entity.get<Mass>()->stores_mass_kg == 20.0);
        CHECK(first_world.count<Munition>() == 2);
        DefaultUnitFactory independent;
        independent.prepare_unit_catalog(snapshot)->commit();
        flecs::world second_world;
        runtime::systems::register_default_component_contributions(second_world);
        second_world.set<StableIdentityState>({1, 43});
        entity.get_mut<Countermeasures>()->chaff_count = 0;
        const auto sibling = independent.spawn(second_world, "SelectedAircraft", params);
        REQUIRE(sibling.is_valid());
        REQUIRE(sibling.get<Countermeasures>() != nullptr);
        CHECK(sibling.get<Countermeasures>()->chaff_count == 7);
        CHECK_FALSE(factory.has_only_builtin_definitions());
        std::string error;
        CHECK_FALSE(factory.load_definitions((fixture.root / "shadow.json").string(), &error));
        CHECK(error == "unit_catalog.legacy_mutation_not_admitted");
        CHECK_THROWS_AS(content::read_unit_catalog(request.manifest_path, request.catalog_id,
                                                   request.exact_version, request.manifest_pin),
                        std::invalid_argument);
    }

    TEST_CASE("independently selected manifest identity and member bytes must match") {
        CatalogFixture fixture;
        fixture.simple();
        auto request = fixture.request();
        SUBCASE("wrong manifest pin") {
            request.manifest_pin.digest = std::string(64, '0');
        }
        SUBCASE("wrong profile") {
            request.manifest_pin.profile = "canonical-json.v1";
        }
        SUBCASE("wrong identity") {
            request.catalog_id = "other";
        }
        SUBCASE("wrong version") {
            request.exact_version = "2";
        }
        SUBCASE("selected member replacement") {
            fixture.write("selected.json", "{}");
        }
        CHECK_THROWS_AS(content::read_unit_catalog(request.manifest_path, request.catalog_id,
                                                   request.exact_version, request.manifest_pin),
                        std::invalid_argument);
    }

    TEST_CASE("manifest role shape duplicates and path closure fail before publication") {
        CatalogFixture fixture;
        fixture.simple();
        SUBCASE("duplicate member") {
            fixture.manifest["members"].push_back(fixture.manifest["members"][0]);
        }
        SUBCASE("unsupported role") {
            fixture.manifest["members"][0]["kind"] = "research";
        }
        SUBCASE("parent traversal") {
            fixture.manifest["members"][0]["path"] = "../selected.json";
        }
        SUBCASE("unknown fields") {
            fixture.manifest["also_read_directory"] = true;
        }
        SUBCASE("wrong schema") {
            fixture.manifest["schema_version"] = "other";
        }
        SUBCASE("member wrong pin profile") {
            fixture.manifest["members"][0]["content_pin"]["profile"] = "other";
        }
        const auto request = fixture.request();
        RuntimeFacade facade(2);
        const auto result = facade.admit_unit_catalog(request);
        CHECK_FALSE(result.admitted());
        CHECK_FALSE(result.diagnostic.empty());
        WorldSpawnRequest spawn{};
        spawn.type_name = "Facility";
        CHECK(facade.apply_world_setup_batch({}, {}, {}, {}, {spawn}).front() != 0);
    }

    TEST_CASE(
        "duplicate unit names and wrong or missing dependencies do not use ambient builtins") {
        CatalogFixture fixture;
        fixture.add(
            "platform.json",
            {{"name", "SelectedAircraft"}, {"type", "Aircraft"}, {"engine_ref", "SelectedEngine"}});
        SUBCASE("missing target") {}
        SUBCASE("ambient builtin target") {
            fixture.add(
                "engine.json",
                {{"name", "SelectedEngine"}, {"type", "Aircraft"}, {"sensor_ref", "Aircraft"}});
        }
        SUBCASE("wrong target kind") {
            fixture.add("engine.json", {{"name", "SelectedEngine"}, {"type", "Sensor"}});
        }
        SUBCASE("duplicate declaration") {
            fixture.add("duplicate.json", {{"name", "SelectedAircraft"}, {"type", "Facility"}});
        }
        const auto request = fixture.request();
        RuntimeFacade facade(1);
        CHECK_FALSE(facade.admit_unit_catalog(request).admitted());
        CHECK(facade.native_snapshot_facts().well_formed());
    }

    TEST_CASE("real batch admission ignores unselected files and preserves closure on growth") {
        CatalogFixture fixture;
        fixture.simple();
        fixture.write("unselected.json", "not JSON; not a selected input");
        RuntimeFacade facade(2);
        const auto result = facade.admit_unit_catalog(fixture.request());
        REQUIRE_MESSAGE(result.admitted(), result.diagnostic);
        CHECK(result.definition_count == 1);
        fixture.write("selected.json", "source removed after publication");
        facade.resize(3);
        facade.reset_batch();
        std::vector<WorldSpawnRequest> requests;
        for (std::size_t i = 0; i < 3; ++i) {
            WorldSpawnRequest spawn{};
            spawn.world_index = i;
            spawn.type_name = "SelectedFacility";
            requests.push_back(spawn);
        }
        const auto ids = facade.apply_world_setup_batch({}, {}, {}, {}, requests);
        REQUIRE(ids.size() == 3);
        CHECK(std::all_of(ids.begin(), ids.end(), [](auto id) { return id != 0; }));
        CHECK_FALSE(facade.load_database(fixture.root.string()));
        const auto expected = facade.native_snapshot_expectation();
        CHECK(facade.validate_native_snapshot_expectation(0, expected).current());
        auto fork = facade.fork_native_branch_if_current(0, expected, std::string(64, 'a'), 4);
        REQUIRE(fork.status == RuntimeNativeBranchForkStatus::Forked);
        auto branch = std::move(fork.branch);
        REQUIRE(branch);
        auto &child_kernel =
            runtime::facade::testing::RuntimeFacadeTestAccess::native_branch_kernel(*branch);
        const auto retained =
            runtime::contracts::NativeWorldStateCodec::retained_unit_catalog(child_kernel);
        REQUIRE(retained);
        // The unbound scalar wire codec must not imply it transferred Content.
        CHECK_THROWS(runtime::contracts::serialize_native_scenario_settings(child_kernel));
        CHECK_FALSE(runtime::contracts::NativeWorldStateCodec::serialize_scenario_settings(
                        child_kernel, retained)
                        .empty());
        CatalogFixture other;
        other.simple();
        const auto other_request = other.request();
        const auto independent_snapshot =
            content::read_unit_catalog(other_request.manifest_path, other_request.catalog_id,
                                       other_request.exact_version, other_request.manifest_pin);
        CHECK(independent_snapshot->manifest_sha256() == retained->manifest_sha256());
        CHECK_THROWS(runtime::contracts::NativeWorldStateCodec::serialize_scenario_settings(
            child_kernel, independent_snapshot));
        CHECK(branch->snapshot_facts().state_digest == facade.native_snapshot_facts().state_digest);
        CHECK(branch->step_pilot_actions({}));
        auto saved = branch->checkpoint();
        REQUIRE(saved);
        CHECK(saved->snapshot_facts().state_digest == branch->snapshot_facts().state_digest);
        CHECK(facade.validate_native_snapshot_expectation(0, expected).current());
        RuntimeFacade independent(1);
        WorldSpawnRequest builtin{};
        builtin.type_name = "Facility";
        CHECK(independent.apply_world_setup_batch({}, {}, {}, {}, {builtin}).front() != 0);
    }

    TEST_CASE(
        "held overlay history refuses altered evidence before catalog or World installation") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        using Access = runtime::facade::testing::RuntimeFacadeTestAccess;
        namespace frozen = environment::eastern_plain;
        CatalogFixture fixture;
        fixture.simple();
        RuntimeFacade facade(1);
        REQUIRE(facade.admit_unit_catalog(fixture.request()).admitted());
        WorldSpawnRequest spawn{};
        spawn.type_name = "SelectedFacility";
        spawn.entity_name = "Station";
        BatchWorldSetupRequest setup;
        setup.seeds = {152};
        setup.spawn_requests = {spawn};
        REQUIRE(facade.apply_world_setup(setup).entity_ids.size() == 1);
        auto &source = Access::world_batch_runtime(facade).world_raw_quarantine(0);
        const auto root = fs::path(EF_SOURCE_ROOT) /
                          "tests/scenario/fixtures/environment_substrate/arnis_bundle_v1/"
                          "eastern_plain_infantry_phase1";
        REQUIRE(source.load_eastern_plain_terrain_fixture(root.string()));
        REQUIRE(source.load_eastern_plain_field_overlay(root.string()));
        source.set_wind(14, 47, 2);
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto saved = Codec::capture_transfer(source, 0, ids);
        REQUIRE(saved.catalog);
        REQUIRE(fs::remove(fixture.root / "selected.json"));
        SimulationKernel receiver;
        const auto epoch = Codec::snapshot_incarnation(receiver);
        const auto before = Codec::capture_transfer(receiver, 0, ids);
        CHECK_THROWS((void)Codec::serialize_scenario_settings(source));
        CHECK_THROWS((void)Codec::capture_scenario_transfer(receiver, saved.catalog));
        auto broken = saved;
        auto &terrain = broken.scenario.terrain;
        const auto position = terrain.find("terrain-closure.held-overlay.v1");
        REQUIRE(position != std::string::npos);
        const auto body_digest = [&] {
            return kernel::sha256_hex(std::string_view(terrain).substr(position));
        };
        const auto original = body_digest();
        const auto digest_at = terrain.find(original);
        REQUIRE(digest_at < position);
        // Change only JSON whitespace and update both envelope digests. The
        // complete capture must reject the substitution before catalog preparation.
        const auto start = terrain.size() - frozen::kFieldOverlayJson.byte_length;
        REQUIRE(kernel::sha256_hex(std::string_view(terrain).substr(start)) ==
                frozen::kFieldOverlayJson.sha256);
        const auto newline = terrain.find('\n', start);
        REQUIRE(newline != std::string::npos);
        terrain[newline] = ' ';
        REQUIRE(json::parse(terrain.substr(start)) ==
                json::parse(saved.scenario.terrain.substr(start)));
        terrain.replace(digest_at, original.size(), body_digest());
        auto envelope = json::parse(broken.scenario.settings);
        envelope["terrain_sha256"] = kernel::sha256_hex(terrain);
        broken.scenario.settings = envelope.dump();
        CHECK_THROWS_WITH_AS((void)Codec::restore_transfer(receiver, broken),
                             "native_state_transfer.event_history_mismatch", std::invalid_argument);
        CHECK_FALSE(epoch.expired());
        CHECK_FALSE(Codec::retained_unit_catalog(receiver));
        const auto after = Codec::capture_transfer(receiver, 0, ids);
        CHECK(after.scenario == before.scenario);
        CHECK(after.world == before.world);
        CHECK(after.rng == before.rng);
        CHECK(after.clock == before.clock);
        CHECK(after.events.identity == before.events.identity);
        const auto restored = Codec::restore_transfer(receiver, saved);
        REQUIRE(restored.size() == 1);
        CHECK(Codec::retained_unit_catalog(receiver) == saved.catalog);
        CHECK(Codec::capture_transfer(receiver, 0, ids).scenario == saved.scenario);
        source.step();
        receiver.step();
        const auto actual = Codec::capture_transfer(receiver, 1, ids);
        const auto expected = Codec::capture_transfer(source, 1, ids);
        CHECK(actual.world == expected.world);
        CHECK(actual.rng == expected.rng);
        CHECK(actual.clock == expected.clock);
        CHECK(actual.scenario == expected.scenario);
        CHECK(actual.events.identity == expected.events.identity);
    }

    TEST_CASE("selected catalog and raster continue with repeated station names across roots") {
        using Access = runtime::facade::testing::RuntimeFacadeTestAccess;
        using Codec = runtime::contracts::NativeWorldStateCodec;
        namespace frozen = environment::eastern_plain;
        CatalogFixture fixture;
        fixture.add("platform.json",
                    {{"name", "SelectedAircraft"},
                     {"type", "Aircraft"},
                     {"hardpoints", json::array({{{"station_id", 3}, {"capacity_kg", 50.0}}})},
                     {"default_loadout", {{"3", json::array({"Store", "Store"})}}}});
        fixture.add("store.json", {{"name", "Store"}, {"type", "Missile"}, {"mass_kg", 10.0}});
        RuntimeFacade facade(1);
        const auto admission = facade.admit_unit_catalog(fixture.request());
        REQUIRE_MESSAGE(admission.admitted(), admission.diagnostic);
        fixture.write("platform.json", "removed after admission");
        WorldSpawnRequest first{};
        first.type_name = "SelectedAircraft";
        first.entity_name = "Zulu";
        first.z = 1500;
        first.vy = 170;
        auto second = first;
        second.entity_name = "Alpha";
        second.x = 200;
        BatchWorldSetupRequest setup;
        setup.seeds = {37};
        setup.time_steps = {0.125};
        setup.spawn_requests = {first, second};
        const auto ids = facade.apply_world_setup(setup).entity_ids;
        REQUIRE(ids.size() == 2);
        const auto root = fs::path(EF_SOURCE_ROOT) /
                          "tests/scenario/fixtures/environment_substrate/arnis_bundle_v1/"
                          "eastern_plain_infantry_phase1";
        runtime::environment::TerrainResourceRequest request{
            "eastern_plain.metric_terrain",
            "1",
            {"raw-file-sha256.v1", std::string(frozen::kExpectedBundleJson.sha256)},
            root.string(),
            std::string(frozen::kHorizontalFrame),
            std::string(frozen::kVerticalDatum),
            "metre",
            std::string(frozen::kTileId)};
        REQUIRE(facade.admit_terrain_resource(request, facade.read_terrain_elevation(0, 0, 0)) ==
                runtime::environment::TerrainResourceAdmission::Admitted);
        REQUIRE(facade.set_terrain_raster_layout(
            0, IEnvironmentModel::TerrainRasterLayout::ColumnMajor));
        facade.step_batch();
        const auto a = facade.read_child_of_partition({0, ids[0]});
        const auto b = facade.read_child_of_partition({0, ids[1]});
        REQUIRE(a.nodes().size() == 3);
        REQUIRE(b.nodes().size() == 3);
        auto &source = Access::world_batch_runtime(facade).world_raw_quarantine(0);
        const auto stations = [](SimulationKernel &kernel) {
            // Keep the real factory's unnamed roots. Check every local name
            // against both stable serials rather than guessing a lookup path.
            std::map<std::pair<std::uint64_t, std::string>, std::uint64_t> rows;
            auto lease = kernel.acquire_world_lease();
            auto &world = lease.world();
            world.each([&](flecs::entity entity, const SimObject &, const StableEntitySerial &id) {
                const auto parent = ecs_get_target(world.c_ptr(), entity.id(), EcsChildOf, 0);
                if (!parent) return;
                const auto *root_id = world.entity(parent).get<StableEntitySerial>();
                const auto *name = ecs_get_name(world.c_ptr(), entity.id());
                REQUIRE(root_id);
                REQUIRE(name);
                CHECK(ecs_lookup_child(world.c_ptr(), parent, name) == entity.id());
                CHECK(rows.emplace(std::make_pair(root_id->value, name), id.value).second);
            });
            return rows;
        };
        const auto original = stations(source);
        REQUIRE(original.size() == 4);
        const auto catalog = Codec::retained_unit_catalog(source);
        REQUIRE(catalog);
        const auto scenario = Codec::capture_scenario_transfer(source, catalog);
        REQUIRE_FALSE(scenario.terrain.empty());
        const auto expected = facade.native_snapshot_expectation();
        const auto history = facade.capture_single_world(expected, {ids[1], ids[0]});
        auto [receiver, remapped] = RuntimeFacade::restore_single_world(history);
        REQUIRE(remapped.size() == 2);
        auto &resumed = Access::world_batch_runtime(receiver).world_raw_quarantine(0);
        CHECK(Codec::retained_unit_catalog(resumed) == catalog);
        CHECK(Codec::capture_scenario_transfer(resumed, catalog) == scenario);
        CHECK(stations(resumed) == original);
        CHECK(history.same_state_as(
            receiver.capture_single_world(receiver.native_snapshot_expectation(), remapped)));
        auto result = facade.fork_native_branch_if_current(0, expected, std::string(64, 'a'), 8);
        REQUIRE_MESSAGE(result.status == RuntimeNativeBranchForkStatus::Forked, result.diagnostic);
        REQUIRE(result.branch);
        auto saved = result.branch->checkpoint();
        REQUIRE(saved);
        auto nested = saved->fork_native_branch(std::string(64, 'b'), 5);
        REQUIRE(nested);
        CHECK(facade.validate_native_snapshot_expectation(0, expected).current());
        CHECK(facade.child_of_partition_is_current(a));
        CHECK(facade.child_of_partition_is_current(b));
        for (auto *branch : {result.branch.get(), saved.get(), nested.get()}) {
            auto &restored = Access::native_branch_kernel(*branch);
            CHECK(Codec::retained_unit_catalog(restored) == catalog);
            CHECK(Codec::capture_scenario_transfer(restored, catalog) == scenario);
            CHECK(restored.get_ground_terrain_observation(0, 0) ==
                  source.get_ground_terrain_observation(0, 0));
            CHECK(stations(restored) == original);
        }
        const auto held = saved->snapshot_expectation();
        for (int i = 0; i < 4; ++i) {
            facade.step_batch();
            receiver.step_batch();
            CHECK(receiver.native_snapshot_facts() == facade.native_snapshot_facts());
            REQUIRE(result.branch->step_pilot_actions({}));
            REQUIRE(nested->step_pilot_actions({}));
            CHECK(result.branch->snapshot_facts() == facade.native_snapshot_facts());
            CHECK(nested->snapshot_facts() == facade.native_snapshot_facts());
            CHECK(Codec::serialize_clock(Access::native_branch_kernel(*nested), i + 2, i + 3) ==
                  Codec::serialize_clock(source, i + 2, i + 3));
        }
        facade.reset_batch();
        CHECK_FALSE(facade.child_of_partition_is_current(a));
        CHECK(saved->validate_snapshot_expectation(held).current());
        REQUIRE(nested->step_pilot_actions({}));
        CHECK_FALSE(nested->step_pilot_actions({}));
        CHECK(Codec::capture_scenario_transfer(Access::native_branch_kernel(*saved), catalog) ==
              scenario);
        receiver.resize(2);
        CHECK(receiver.resolve_default_loadout_station(1, "SelectedAircraft", "Store") == 3);
    }

    TEST_CASE("only owner-issued retained catalog closure is shared by fresh factories") {
        CatalogFixture fixture;
        fixture.simple();
        const auto request = fixture.request();
        const auto snapshot = content::read_unit_catalog(
            request.manifest_path, request.catalog_id, request.exact_version, request.manifest_pin);
        DefaultUnitFactory source;
        CHECK_FALSE(source.retained_unit_catalog());
        auto prepared = source.prepare_unit_catalog(snapshot);
        prepared->commit();
        CHECK(source.retained_unit_catalog() == snapshot);
        DefaultUnitFactory receiver;
        auto admitted = receiver.prepare_unit_catalog(source.retained_unit_catalog());
        admitted->commit();
        CHECK(receiver.retained_unit_catalog() == snapshot);
        CHECK(receiver.get_definition("SelectedFacility") !=
              source.get_definition("SelectedFacility"));
        CHECK_THROWS_AS(receiver.prepare_unit_catalog(snapshot), std::invalid_argument);
        CHECK_THROWS_AS(receiver.prepare_unit_catalog({}), std::invalid_argument);
        CHECK(source.get_definition("SelectedFacility") != nullptr);
    }

    TEST_CASE("dirty sibling rejects entire batch without changing pristine sibling") {
        CatalogFixture fixture;
        fixture.simple();
        WorldBatchRuntime batch(2);
        SUBCASE("owner mutation") {
            batch.world_raw_quarantine(1).set_time_step(0.03);
        }
        SUBCASE("row authored through a lease") {
            auto lease = batch.world_raw_quarantine(1).acquire_world_lease();
            lease.world().entity("existing").add<SimObject>();
        }
        const auto result = batch.admit_unit_catalog(fixture.request());
        CHECK_FALSE(result.admitted());
        CHECK(result.diagnostic == "unit_catalog.pristine_world_required");
        const auto plan = batch.resolve_factory_platform_spawn_plan(0, "SelectedFacility");
        CHECK_FALSE(plan.admitted);
        CHECK(batch.resolve_factory_platform_spawn_plan(0, "Facility").admitted);
    }

    TEST_CASE("later factory rejection discards already prepared sibling without publication") {
        CatalogFixture fixture;
        fixture.simple();
        WorldBatchRuntime batch(2);
        // Exercise the factory boundary independently of the World dirty flag.
        // This internal seam is absent from the production facade/bindings.
        std::string error;
        REQUIRE(SimulationKernelCompositionTestAccess::load_factory_definitions_for_testing(
            batch.world_raw_quarantine(1), (fixture.root / "selected.json").string(), &error));
        const auto result = batch.admit_unit_catalog(fixture.request());
        CHECK_FALSE(result.admitted());
        CHECK(result.diagnostic == "unit_catalog.factory_not_pristine");
        CHECK(batch.resolve_factory_platform_spawn_plan(0, "Facility").admitted);
        CHECK_FALSE(batch.resolve_factory_platform_spawn_plan(0, "SelectedFacility").admitted);
        CHECK(batch.resolve_factory_platform_spawn_plan(1, "SelectedFacility").admitted);
    }

    TEST_CASE("a batch grows from retained definitions without reopening its source") {
        CatalogFixture fixture;
        fixture.simple();
        WorldBatchRuntime batch(2);
        const auto request = fixture.request();
        const auto result = batch.admit_unit_catalog(request);
        REQUIRE_MESSAGE(result.admitted(), result.diagnostic);
        CHECK(result.manifest_sha256 == request.manifest_pin.digest);
        REQUIRE(fs::remove(fixture.root / "selected.json"));
        batch.resize(3);
        for (std::size_t i = 0; i < 3; ++i) {
            CHECK(batch.resolve_factory_platform_spawn_plan(i, "SelectedFacility").admitted);
            CHECK_FALSE(batch.resolve_factory_platform_spawn_plan(i, "Facility").admitted);
        }
        CHECK_FALSE(batch.admit_unit_catalog(request).admitted());
    }

    TEST_CASE("factory loadout rejection retains all original tables and permits retry") {
        CatalogFixture fixture;
        fixture.add("aircraft.json",
                    {{"name", "SelectedAircraft"},
                     {"type", "Aircraft"},
                     {"hardpoints", json::array({{{"station_id", 1}, {"capacity_kg", 5.0}}})},
                     {"default_loadout", {{"1", "SelectedStore"}}}});
        fixture.add("store.json",
                    {{"name", "SelectedStore"}, {"type", "Missile"}, {"mass_kg", 10.0}});
        const auto request = fixture.request();
        auto snapshot = content::read_unit_catalog(request.manifest_path, request.catalog_id,
                                                   request.exact_version, request.manifest_pin);
        DefaultUnitFactory factory;
        CHECK_THROWS_WITH(factory.prepare_unit_catalog(snapshot),
                          "unit_catalog.platform.native_loadout_capacity_exceeded:1");
        CHECK(factory.get_definition("Aircraft") != nullptr);
        CHECK(factory.get_definition("SelectedAircraft") == nullptr);
        WorldBatchRuntime batch(2);
        const auto result = batch.admit_unit_catalog(request);
        CHECK_FALSE(result.admitted());
        CHECK(result.diagnostic == "unit_catalog.platform.native_loadout_capacity_exceeded:1");
        for (std::size_t i = 0; i < 2; ++i) {
            CHECK(batch.resolve_factory_platform_spawn_plan(i, "Aircraft").admitted);
            CHECK_FALSE(batch.resolve_factory_platform_spawn_plan(i, "SelectedAircraft").admitted);
            CHECK_THROWS_WITH(
                (void)batch.resolve_default_loadout_station(i, "Aircraft", "SelectedStore"),
                "unit_loadout.store_not_loaded:SelectedStore");
        }
        CatalogFixture corrected;
        corrected.simple();
        CHECK(batch.admit_unit_catalog(corrected.request()).admitted());
    }

    TEST_CASE("transfer binds the actual selected catalog even for byte-identical selections") {
        using Codec = runtime::contracts::NativeWorldStateCodec;
        CatalogFixture fixture;
        fixture.simple();
        const auto request = fixture.request();
        WorldBatchRuntime first(1), second(1);
        REQUIRE(first.admit_unit_catalog(request).admitted());
        REQUIRE(second.admit_unit_catalog(request).admitted());
        auto &source = first.world_raw_quarantine(0);
        runtime::contracts::NativeLocalEntityIndex ids;
        const auto saved = Codec::capture_transfer(source, 0, ids);
        const auto other = Codec::retained_unit_catalog(second.world_raw_quarantine(0));
        REQUIRE(saved.catalog);
        REQUIRE(other);
        REQUIRE(other != saved.catalog);
        CHECK(other->manifest_sha256() == saved.catalog->manifest_sha256());
        CHECK(Codec::capture_scenario_transfer(source, saved.catalog) == saved.scenario);
        CHECK_THROWS((void)Codec::capture_scenario_transfer(source, other));
        CHECK_THROWS((void)Codec::serialize_scenario_settings(source, other));
        SimulationKernel receiver;
        const auto epoch = Codec::snapshot_incarnation(receiver);
        auto mixed = saved;
        mixed.catalog = other;
        CHECK_THROWS_AS((void)Codec::restore_transfer(receiver, mixed), std::invalid_argument);
        CHECK_FALSE(epoch.expired());
        CHECK_FALSE(Codec::retained_unit_catalog(receiver));
        CHECK_NOTHROW((void)Codec::restore_transfer(receiver, saved));
        CHECK(Codec::retained_unit_catalog(receiver) == saved.catalog);
    }

    TEST_CASE("facade loadout selection reads the retained executing factory without mutation") {
        CatalogFixture fixture;
        fixture.add(
            "platform.json",
            {{"name", "SelectedAircraft"},
             {"type", "Aircraft"},
             {"ammo", {{"missiles_remaining", 0}, {"max_missiles", 3}}},
             {"hardpoints", json::array({{{"station_id", 8}, {"capacity_kg", 50.0}},
                                         {{"station_id", 3}, {"capacity_kg", 50.0}}})},
             {"default_loadout",
              {{"8", "SelectedStore"}, {"3", json::array({"OtherStore", "SelectedStore"})}}}});
        fixture.add(
            "stores.json",
            {{"units",
              json::array({{{"name", "SelectedStore"}, {"type", "Missile"}, {"mass_kg", 10.0}},
                           {{"name", "OtherStore"}, {"type", "Missile"}, {"mass_kg", 10.0}}})}});
        RuntimeFacade facade(2);
        const auto before = facade.runtime_world_ref(0);
        REQUIRE(facade.admit_unit_catalog(fixture.request()).admitted());
        fixture.write("platform.json", "source replaced after native admission");
        for (const std::size_t world : {0, 1}) {
            CHECK(facade.resolve_default_loadout_station(world, "SelectedAircraft",
                                                         "SelectedStore") == 3);
            CHECK(facade.resolve_default_loadout_station(world, "SelectedAircraft", "OtherStore") ==
                  3);
        }
        CHECK(facade.runtime_world_ref_is_current(before));
        CHECK_THROWS_WITH(
            (void)facade.resolve_default_loadout_station(0, "Aircraft", "SelectedStore"),
            "unit_loadout.unknown_platform:Aircraft");
        CHECK_THROWS_WITH(
            (void)facade.resolve_default_loadout_station(0, "SelectedAircraft", "missing"),
            "unit_loadout.store_not_loaded:missing");
        CHECK_THROWS_AS(
            (void)facade.resolve_default_loadout_station(2, "SelectedAircraft", "SelectedStore"),
            std::out_of_range);
        CHECK_THROWS_AS((void)facade.resolve_default_loadout_station(0, "", "SelectedStore"),
                        std::invalid_argument);
        CHECK_THROWS_AS((void)facade.resolve_default_loadout_station(0, "SelectedAircraft", ""),
                        std::invalid_argument);
        WorldSpawnRequest spawn{};
        spawn.type_name = "SelectedAircraft";
        spawn.z = 1000;
        const auto ids = facade.apply_world_setup_batch({}, {}, {}, {}, {spawn});
        REQUIRE(ids.size() == 1);
        const auto instruments = facade.get_instrument_states_batch({{0, ids.front()}});
        REQUIRE(instruments.size() == 1);
        CHECK(instruments.front().missiles_remaining == 0);
        // Authored station selection is not live ammunition availability.
        CHECK(facade.resolve_default_loadout_station(0, "SelectedAircraft", "SelectedStore") == 3);
        facade.reset_batch();
        facade.resize(3);
        CHECK(facade.resolve_default_loadout_station(2, "SelectedAircraft", "SelectedStore") == 3);
        RuntimeFacade independent(1);
        CHECK_THROWS_AS((void)independent.resolve_default_loadout_station(0, "SelectedAircraft",
                                                                          "SelectedStore"),
                        std::invalid_argument);
        // Invalid reads also leave pristine content admission possible.
        CatalogFixture facility;
        facility.simple();
        REQUIRE(independent.admit_unit_catalog(facility.request()).admitted());
    }

    TEST_CASE("loadout configuration reads respect stopped native world ownership") {
        WorldBatchRuntime batch(1);
        batch.world_raw_quarantine(0).shutdown();
        CHECK_THROWS_AS((void)batch.resolve_default_loadout_station(0, "Aircraft", "missing"),
                        std::logic_error);
    }
}
