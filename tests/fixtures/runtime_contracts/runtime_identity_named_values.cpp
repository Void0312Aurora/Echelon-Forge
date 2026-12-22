// Passive qualification bridge; not a runtime artifact writer.
#include <echelon_forge/runtime_contracts/runtime_identity.h>
#include <iostream>
#include <string>

using namespace echelon_forge::runtime_contracts::v1;

void emit(const std::string &path, std::uint64_t value) {
    std::cout << path << '\t' << value << '\n';
}
void emit(const std::string &p, const RuntimeIdentity128 &v) {
    emit(p + ".high", v.high);
    emit(p + ".low", v.low);
}
void emit(const std::string &p, const RuntimeHostIdentity &v) {
    emit(p + ".host_id", v.host_id);
    emit(p + ".boot_id", v.boot_id);
}
void emit(const std::string &p, const RuntimeIncarnationRef &v) {
    emit(p + ".host", v.host);
    emit(p + ".incarnation_epoch", v.incarnation_epoch);
}
void emit(const std::string &p, const RuntimeWorldRef &v) {
    emit(p + ".incarnation", v.incarnation);
    emit(p + ".world_slot", v.world_slot);
    emit(p + ".world_generation", v.world_generation);
}
void emit(const std::string &p, const RuntimeEntityRef &v) {
    emit(p + ".world", v.world);
    emit(p + ".entity_id", v.entity_id);
    emit(p + ".entity_generation", v.entity_generation);
}
void emit(const std::string &p, const RuntimeEpisodeRef &v) {
    emit(p + ".world", v.world);
    emit(p + ".episode_id", v.episode_id);
    emit(p + ".episode_generation", v.episode_generation);
}
void emit(const std::string &p, const RuntimeRequestRef &v) {
    emit(p + ".episode", v.episode);
    emit(p + ".request_sequence", v.request_sequence);
}
void emit(const std::string &p, const RuntimeResultRef &v) {
    emit(p + ".request", v.request);
}

int main() {
    const RuntimeIdentity128 word{.high = UINT64_MAX, .low = 9007199254740993ULL};
    const RuntimeHostIdentity host{.host_id = word, .boot_id = {.high = 11, .low = 12}};
    const RuntimeIncarnationRef incarnation{.host = host, .incarnation_epoch = 21};
    const RuntimeWorldRef world{
        .incarnation = incarnation, .world_slot = 0, .world_generation = 31};
    const RuntimeEntityRef entity{.world = world, .entity_id = 41, .entity_generation = 42};
    const RuntimeEpisodeRef episode{
        .world = world, .episode_id = {.high = 51, .low = 52}, .episode_generation = 53};
    const RuntimeRequestRef request{.episode = episode, .request_sequence = 61};
    const RuntimeResultRef result{.request = request};
    emit("runtime_identity_128", word);
    emit("runtime_host_identity", host);
    emit("runtime_incarnation_ref", incarnation);
    emit("runtime_world_ref", world);
    emit("runtime_entity_ref", entity);
    emit("runtime_episode_ref", episode);
    emit("runtime_request_ref", request);
    emit("runtime_result_ref", result);
}
