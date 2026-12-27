#include <echelon_forge/kernel/declarations.h>
#include <echelon_forge/kernel/graph.h>
#include <echelon_forge/kernel/hash.h>
#include <echelon_forge/kernel/lifecycle.h>
#if defined(EF_KERNEL_CONSUMER_WITH_JSON)
#include <echelon_forge/kernel/json.h>
#endif

#include <array>
#include <exception>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace kernel = echelon_forge::kernel;

namespace {

// Runtime checks remain active in Release/NDEBUG builds.
void require(bool condition, std::string_view detail) {
    if (!condition) {
        throw std::runtime_error(std::string(detail));
    }
}

void check_declarations_and_graph() {
    const kernel::DeclarationKey resource{"consumer", "resource", "1"};
    const kernel::DeclarationKey application{"consumer", "application", std::nullopt};
    const kernel::ContentPin pin{"consumer.raw", "opaque-content-identity"};
    kernel::DeclarationIndex index;
    const kernel::DeclarationRecord resource_record{resource, "resource", "consumer", pin, 7};
    require(index.register_raw(resource_record).ok(), "resource registration failed");
    require(!index.register_raw(resource_record).ok(), "duplicate declaration was accepted");
    require(index.records().size() == 1, "failed registration mutated the index");
    require(index.register_raw({application, "application", "consumer", std::nullopt, 11}).ok(),
            "application registration failed");
    auto frozen = index.freeze();
    require(frozen.ok(), "declaration freeze failed");

    std::array references{
        kernel::ExplicitReference{application, "input", resource, "resource", pin}};
    const std::array required{kernel::RequiredSlots{application, {"input"}}};
    auto binding = kernel::bind_explicit(frozen.value(), references, std::span(required));
    require(binding.valid(), "explicit reference failed to bind");
    const auto *bound = binding.bindings->find(application, "input");
    require(bound && bound->target.payload_index == 7, "binding lost owner payload identity");

    references[0].target.exact_version = "2";
    auto wrong_version = kernel::bind_explicit(frozen.value(), references);
    require(!wrong_version.valid() && !wrong_version.bindings && !wrong_version.issues.empty(),
            "binding silently substituted an exact version");
    require(wrong_version.issues.front().diagnostic.code == "kernel.binding.version_mismatch",
            "exact-version failure lost its category");
    references[0].target = resource;
    references[0].expected_kind = "other-kind";
    auto wrong_kind = kernel::bind_explicit(frozen.value(), references);
    require(!wrong_kind.valid() && !wrong_kind.bindings, "binding ignored the expected kind");
    references[0].expected_kind = "resource";
    references[0].expected_content_pin = kernel::ContentPin{"other.profile", pin.digest};
    auto wrong_pin = kernel::bind_explicit(frozen.value(), references);
    require(!wrong_pin.valid() && !wrong_pin.bindings, "binding ignored the content-pin profile");
    references[0].target.local_id = "missing";
    auto missing = kernel::bind_explicit(frozen.value(), references);
    require(!missing.valid() && !missing.bindings, "missing reference was accepted");

    const std::array<std::string, 2> nodes{"application", "resource"};
    const std::array edges{kernel::DependencyEdge{"resource", "application"}};
    const auto ordered = kernel::order_dependencies(nodes, edges);
    require(ordered.valid() && ordered.order == std::vector<std::string>{"resource", "application"},
            "compiled dependency ordering failed");
    const std::array bad_edges{kernel::DependencyEdge{"missing", "application"}};
    require(!kernel::order_dependencies(nodes, bad_edges).valid(),
            "unknown graph endpoint was accepted");
    require(kernel::sha256_hex("abc") ==
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            "compiled byte hashing failed");
}

// README example: the usage block in native/kernel/README.md repeats this section.
struct Clock {
    int ticks = 41;
};

// A provider owns its service and hands it out as exactly the declared type.
class ClockInstance final : public kernel::ProviderInstance {
  public:
    void *query_service(std::string_view key, const std::type_info &type) noexcept override {
        return key == "clock" ? kernel::typed_service(clock_, type) : nullptr;
    }

  private:
    Clock clock_;
};

class ClockFactory final : public kernel::ProviderFactory {
  public:
    kernel::FactoryDeclaration declaration() const override {
        return {{"example", "clock-factory", std::nullopt},
                "clock-factory-v1",
                {{"clock", &typeid(Clock)}}};
    }
    kernel::Result<std::unique_ptr<kernel::ProviderInstance>>
    construct(kernel::ConstructionContext &) override {
        return kernel::Result<std::unique_ptr<kernel::ProviderInstance>>::success(
            std::make_unique<ClockInstance>());
    }
};

kernel::Result<int> read_clock_once() {
    using Reading = kernel::Result<int>;

    // 1. Register every factory, then freeze the catalog.
    kernel::FactoryCatalog catalog;
    auto status = catalog.register_factory(std::make_shared<ClockFactory>());
    if (status) {
        status = catalog.freeze();
    }
    if (!status) {
        return Reading::failure(status.error());
    }

    // 2. Describe the composition: one provider, one external consumer, and the
    //    explicit binding between them. Nothing is constructed yet.
    const kernel::ConsumerKey display{"application", "display"};
    kernel::LifecyclePlan plan;
    plan.scopes.ancestor_first = {"session"};
    plan.providers.push_back({"wall-clock",
                              {"example", "clock-factory", std::nullopt},
                              "clock-factory-v1",
                              "session",
                              "",
                              {"clock"},
                              {}});
    plan.external_consumers.push_back({display, {{"clock", &typeid(Clock)}}});
    plan.bindings.push_back({display, "clock", "wall-clock"});
    plan.claimed_construction_order = {"wall-clock"};
    auto prepared = kernel::prepare_lifecycle(std::move(plan), catalog);
    if (!prepared) {
        return Reading::failure(prepared.error());
    }

    // 3. Construct the providers and publish them together, or not at all.
    auto session = kernel::realize(std::move(prepared).value());
    if (!session) {
        return Reading::failure(session.error());
    }

    // 4. Borrow the service. The borrow owns nothing, so check it at each use.
    const auto clock = session.value().service_for<Clock>(display, "clock");
    int reading = 0;
    if (auto *live = clock.try_get()) {
        reading = ++live->ticks;
    }

    // 5. Stop once every user is done. The borrow is invalid from here on.
    session.value().stop();
    return clock.valid() ? Reading::failure({"example.live_borrow", {}, {}, {}})
                         : Reading::success(reading);
}
// End of README example.

struct SampleService {
    int value = 42;
};

struct PublicationState {
    SampleService *published = nullptr;
    int live_instances = 0;
    int destroyed_instances = 0;
    int commits = 0;
    int rollbacks = 0;
    int disposals = 0;
    bool cleanup_preceded_destruction = true;
    bool reject_commit = false;
};

class SampleInstance final : public kernel::ProviderInstance {
  public:
    explicit SampleInstance(PublicationState &state) : state_(state) { ++state_.live_instances; }
    ~SampleInstance() override {
        if (state_.published == &service_) {
            state_.cleanup_preceded_destruction = false;
        }
        --state_.live_instances;
        ++state_.destroyed_instances;
    }

    void *query_service(std::string_view key, const std::type_info &type) noexcept override {
        return key == "sample" ? kernel::typed_service(service_, type) : nullptr;
    }

    SampleService service_;

  private:
    PublicationState &state_;
};

class SamplePublication final : public kernel::LifecycleEffect {
  public:
    SamplePublication(PublicationState &state, SampleService *service)
        : state_(state), service_(service) {}

    kernel::Status commit() override {
        ++state_.commits;
        if (state_.reject_commit) {
            return kernel::Status::failure(
                {"consumer.commit_rejected", "", "sample-provider", "expected consumer fault"});
        }
        state_.published = service_;
        return kernel::Status::success();
    }

    void rollback() noexcept override { finish(true); }
    void dispose() noexcept override { finish(false); }

  private:
    void finish(bool rollback) noexcept {
        if (finished_) {
            return;
        }
        finished_ = true;
        if (state_.live_instances == 0) {
            state_.cleanup_preceded_destruction = false;
        }
        if (state_.published == service_) {
            state_.published = nullptr;
        }
        if (rollback) {
            ++state_.rollbacks;
        } else {
            ++state_.disposals;
        }
    }

    PublicationState &state_;
    SampleService *service_;
    bool finished_ = false;
};

const kernel::DeclarationKey sample_factory_key{"consumer", "sample-factory", "1"};
const kernel::ConsumerKey external_consumer{"application", "consumer"};

class SampleFactory final : public kernel::ProviderFactory {
  public:
    explicit SampleFactory(PublicationState &state) : state_(state) {}

    kernel::FactoryDeclaration declaration() const override {
        return {sample_factory_key, "consumer.sample-v1", {{"sample", &typeid(SampleService)}}};
    }

    kernel::Result<std::unique_ptr<kernel::ProviderInstance>>
    construct(kernel::ConstructionContext &context) override {
        auto instance = std::make_unique<SampleInstance>(state_);
        auto adopted =
            context.adopt_effect(std::make_unique<SamplePublication>(state_, &instance->service_));
        if (!adopted) {
            return kernel::Result<std::unique_ptr<kernel::ProviderInstance>>::failure(
                adopted.error());
        }
        return kernel::Result<std::unique_ptr<kernel::ProviderInstance>>::success(
            std::move(instance));
    }

  private:
    PublicationState &state_;
};

kernel::LifecyclePlan sample_plan() {
    kernel::LifecyclePlan plan;
    plan.scopes.ancestor_first = {"session"};
    plan.providers.push_back({"sample-provider",
                              sample_factory_key,
                              "consumer.sample-v1",
                              "session",
                              "opaque-configuration",
                              {"sample"},
                              {}});
    plan.external_consumers.push_back({external_consumer, {{"sample", &typeid(SampleService)}}});
    plan.bindings.push_back({external_consumer, "sample", "sample-provider"});
    plan.claimed_construction_order = {"sample-provider"};
    return plan;
}

void check_lifecycle() {
    PublicationState state;
    kernel::FactoryCatalog catalog;
    require(catalog.register_factory(std::make_shared<SampleFactory>(state)).ok(),
            "factory registration failed");
    require(catalog.freeze().ok(), "factory freeze failed");
    auto unbound_plan = sample_plan();
    unbound_plan.bindings.clear();
    require(!kernel::prepare_lifecycle(std::move(unbound_plan), catalog).ok(),
            "lifecycle admitted an unbound required service");

    auto prepared = kernel::prepare_lifecycle(sample_plan(), catalog);
    require(prepared.ok(), "lifecycle preparation failed");
    auto realized = kernel::realize(std::move(prepared).value());
    require(realized.ok(), "lifecycle realization failed");
    auto session = std::move(realized).value();
    auto borrow = session.service_for<SampleService>(external_consumer, "sample");
    require(borrow.valid() && borrow.try_get()->value == 42, "typed service borrow failed");
    require(borrow.provider_id() == "sample-provider" && borrow.scope_key() == "session" &&
                borrow.generation() == 1,
            "borrow lost provider/scope/generation identity");
    require(session.root_service<SampleService>("sample-provider", "sample").try_get() ==
                borrow.try_get(),
            "root lookup did not use the actual provider instance");
    require(!session.root_service<int>("sample-provider", "sample").valid(),
            "wrong native type was borrowed");
    require(state.published == borrow.try_get() && state.commits == 1,
            "publication did not commit");
    session.stop();
    session.stop();
    require(!borrow.valid() && !borrow.try_get(), "borrow stayed live after stop");
    require(session.stopped() && state.published == nullptr && state.live_instances == 0 &&
                state.destroyed_instances == 1 && state.disposals == 1 && state.rollbacks == 0 &&
                state.cleanup_preceded_destruction,
            "stop did not dispose effects before destroying the provider exactly once");

    state.reject_commit = true;
    prepared = kernel::prepare_lifecycle(sample_plan(), catalog);
    require(prepared.ok(), "fault lifecycle preparation failed");
    auto failed = kernel::realize(std::move(prepared).value());
    require(!failed.ok(), "failing effect commit published a session");
    require(state.published == nullptr && state.live_instances == 0 &&
                state.destroyed_instances == 2 && state.commits == 2 && state.rollbacks == 1 &&
                state.disposals == 1 && state.cleanup_preceded_destruction,
            "failed realization did not roll back effects before provider destruction");
}

#if defined(EF_KERNEL_CONSUMER_WITH_JSON)
void check_json() {
    auto parsed = kernel::parse_json(R"({"name":"consumer","count":7})");
    require(parsed.ok(), "structural JSON parsing failed");
    const auto root = parsed.value().root();
    require(kernel::exact_object(root, {"name", "count"}).empty(),
            "exact-object validation failed");
    auto name = root.member("name");
    auto count = root.member("count");
    require(name.ok() && count.ok(), "JSON member lookup failed");
    auto name_value = kernel::read_string(name.value());
    auto count_value = kernel::read_int64(count.value());
    require(name_value.ok() && name_value.value() == "consumer" && count_value.ok() &&
                count_value.value() == 7,
            "JSON typed reads failed");
    require(!kernel::parse_json(R"({"name":"one","\u006eame":"two"})").ok(),
            "decoded duplicate JSON name was accepted");
    auto floating = kernel::parse_json("1.0");
    require(floating.ok() && !kernel::read_int64(floating.value().root()).ok(),
            "JSON typed read coerced a lexical floating value into an integer");
}
#endif

} // namespace

int main() {
    try {
        check_declarations_and_graph();
        const auto reading = read_clock_once();
        require(reading.ok() && reading.value() == 42, "README example failed");
        check_lifecycle();
#if defined(EF_KERNEL_CONSUMER_WITH_JSON)
        check_json();
#endif
        std::cout << "Kernel consumer checks passed\n";
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "Kernel consumer failure: " << error.what() << '\n';
        return 1;
    }
}
