from __future__ import annotations

import textwrap

from tests.architecture.helpers import compile_cpp_snippet


def _compile_and_run(source: str):
  return compile_cpp_snippet(source, binary_prefix="causal_stage_node_manifest")


def test_registry_seed_enumerates_required_maintained_node_ids() -> None:
  source = textwrap.dedent(
    r"""
    #include <iostream>
    #include <vector>
    #include "runtime/contracts/stage_node_manifest_registry.h"

    int main() {
      using namespace runtime::scheduler;
      const auto manifests = enumerate_maintained_stage_node_manifests();
      std::vector<std::string> ids;
      for (const auto* manifest : manifests) {
        ids.push_back(manifest->node_id);
      }

      for (const auto& expected : {
           std::string("fire_control_launch.v1"),
           std::string("effects_damage.v1"),
           std::string("observation_export.v1"),
         }) {
        if (std::find(ids.begin(), ids.end(), expected) == ids.end()) {
          std::cerr << "missing maintained node: " << expected << "\n";
          return 1;
        }
      }

      if (manifests.size() != 3) {
        std::cerr << "unexpected maintained node count: " << manifests.size() << "\n";
        return 1;
      }

      for (const auto* manifest : manifests) {
        if (manifest == nullptr || manifest->node_id.empty() ||
            manifest->semantic_stage.empty() || manifest->owner_module.empty() ||
            manifest->input_packets.empty() || manifest->output_packets.empty() ||
            manifest->read_state_shards.empty() || manifest->write_state_shards.empty() ||
            manifest->read_snapshot_policy.empty() || manifest->write_commit_policy.empty() ||
            manifest->clock_domain.empty() || manifest->latency_policy.empty() ||
            manifest->sync_policy.empty() || manifest->required_barriers.empty() ||
            manifest->event_families_emitted.empty() ||
            manifest->diagnostic_trace_obligations.empty() ||
            manifest->facade_visibility.empty()) {
          std::cerr << "maintained node has an incomplete runtime manifest\n";
          return 1;
        }
      }

      return 0;
    }
    """
  )
  result = _compile_and_run(source)
  assert result.returncode == 0, result.stderr + result.stdout


def test_registry_seed_validates_cleanly_and_keeps_clock_domain_advisory() -> None:
  source = textwrap.dedent(
    r"""
    #include <iostream>
    #include "runtime/contracts/stage_node_manifest_registry.h"

    int main() {
      using namespace runtime::scheduler;
      if (!kClockDomainAdvisoryOnly) {
        std::cerr << "clock domain flag drifted\n";
        return 1;
      }

      const auto result = validate_stage_node_manifest_registry_seed();
      if (result.has_value()) {
        std::cerr << "registry should validate cleanly\n";
        for (const auto& error : result->errors) {
          std::cerr << error << "\n";
        }
        return 1;
      }
      return 0;
    }
    """
  )
  result = _compile_and_run(source)
  assert result.returncode == 0, result.stderr + result.stdout


def test_missing_required_fields_fail_closed() -> None:
  source = textwrap.dedent(
    r"""
    #include <iostream>
    #include "runtime/contracts/stage_node_manifest_registry.h"

    int main() {
      using namespace runtime::scheduler;
      StageNodeManifest manifest{};
      manifest.node_id = "broken.node";
      manifest.semantic_stage = {"P7 FireControlLaunch"};

      const auto result = validate_stage_node_manifest(manifest);
      if (result.valid) {
        std::cerr << "manifest unexpectedly passed validation\n";
        return 1;
      }

      bool saw_owner = false;
      bool saw_inputs = false;
      bool saw_facade = false;
      for (const auto& error : result.errors) {
        saw_owner = saw_owner || error.find("owner_module") != std::string::npos;
        saw_inputs = saw_inputs || error.find("input_packets") != std::string::npos;
        saw_facade = saw_facade || error.find("facade_visibility") != std::string::npos;
      }

      if (!saw_owner || !saw_inputs || !saw_facade) {
        std::cerr << "missing expected fail-closed errors\n";
        return 1;
      }
      return 0;
    }
    """
  )
  result = _compile_and_run(source)
  assert result.returncode == 0, result.stderr + result.stdout


def test_same_window_publish_claim_requires_allowed_same_window_edges() -> None:
  source = textwrap.dedent(
    r"""
    #include <iostream>
    #include "runtime/contracts/stage_node_manifest_registry.h"

    int main() {
      using namespace runtime::scheduler;
      StageNodeManifest manifest{
        .node_id = "same.window.publisher",
        .semantic_stage = {"P7 FireControlLaunch"},
        .owner_module = "tests",
        .input_packets = {"LaunchRequest"},
        .output_packets = {"LaunchEvent"},
        .read_state_shards = {"engagement"},
        .write_state_shards = {"engagement"},
        .read_snapshot_policy = std::string(kReadSnapshotPolicyPostInjection),
        .write_commit_policy = std::string(kWriteCommitPolicyStagePublish),
        .clock_domain = "event_driven",
        .latency_policy = "same_window_after_request_barrier",
        .sync_policy = "host_owned",
        .allowed_same_window_edges = {},
        .required_barriers = {"input_injection", "stage_publish"},
        .event_families_emitted = {"fire_control_and_launch"},
        .diagnostic_trace_obligations = {"launch_event_id"},
        .facade_visibility = std::string(kFacadeVisibilityInternal),
        .adapter_projection_allowed = false,
      };

      const auto result = validate_stage_node_manifest(manifest);
      if (result.valid) {
        std::cerr << "same-window publish unexpectedly passed\n";
        return 1;
      }

      for (const auto& error : result.errors) {
        if (error.find("allowed_same_window_edges") != std::string::npos) {
          return 0;
        }
      }

      std::cerr << "missing allowed_same_window_edges error\n";
      return 1;
    }
    """
  )
  result = _compile_and_run(source)
  assert result.returncode == 0, result.stderr + result.stdout


def test_adapter_projection_and_diagnostics_nodes_are_not_maintained_scheduler_truth() -> None:
  source = textwrap.dedent(
    r"""
    #include <iostream>
    #include <vector>
    #include "runtime/contracts/stage_node_manifest_registry.h"

    int main() {
      using namespace runtime::scheduler;
      const auto* adapter_projection =
        find_stage_node_manifest("launch_request_adapter_projection.v1");
      const auto* diagnostics =
        find_stage_node_manifest("observation_trace_diagnostics.v1");

      if (adapter_projection == nullptr || diagnostics == nullptr) {
        std::cerr << "missing non-maintained registry entries\n";
        return 1;
      }
      if (is_maintained_scheduler_truth(*adapter_projection)) {
        std::cerr << "adapter projection node drifted into maintained truth\n";
        return 1;
      }
      if (is_maintained_scheduler_truth(*diagnostics)) {
        std::cerr << "diagnostics node drifted into maintained truth\n";
        return 1;
      }

      const auto manifests = enumerate_maintained_stage_node_manifests();
      for (const auto* manifest : manifests) {
        if (manifest->node_id == adapter_projection->node_id ||
          manifest->node_id == diagnostics->node_id) {
          std::cerr << "non-maintained node leaked into maintained list\n";
          return 1;
        }
      }
      return 0;
    }
    """
  )
  result = _compile_and_run(source)
  assert result.returncode == 0, result.stderr + result.stdout


def test_selected_slice_strict_helper_does_not_change_maintained_count() -> None:
  source = textwrap.dedent(
    r"""
    #include <iostream>
    #include <vector>
    #include "runtime/contracts/stage_node_manifest_registry.h"

    int main() {
      using namespace runtime::scheduler;
      const auto maintained = enumerate_maintained_stage_node_manifests();
      const auto selected = enumerate_selected_slice_strict_clock_domain_manifests();

      if (maintained.size() != 3) {
        std::cerr << "wp10 maintained count drifted\n";
        return 1;
      }
      if (selected.size() != 3) {
        std::cerr << "wp17 selected-slice strict helper should expose exactly three nodes\n";
        return 1;
      }
      for (const auto* manifest : selected) {
        if (manifest == nullptr) {
          std::cerr << "null selected-slice manifest\n";
          return 1;
        }
        if (!is_selected_slice_strict_clock_domain_node(*manifest)) {
          std::cerr << "helper returned a non-selected node\n";
          return 1;
        }
      }
      return 0;
    }
    """
  )
  result = _compile_and_run(source)
  assert result.returncode == 0, result.stderr + result.stdout


def test_event_emitting_nodes_declare_event_family_and_diagnostics_obligations() -> None:
  source = textwrap.dedent(
    r"""
    #include <iostream>
    #include "runtime/contracts/stage_node_manifest_registry.h"

    int main() {
      using namespace runtime::scheduler;
      for (const auto* manifest : enumerate_maintained_stage_node_manifests()) {
        if (!declares_event_like_outputs(*manifest)) {
          continue;
        }
        if (manifest->event_families_emitted.empty()) {
          std::cerr << manifest->node_id << " missing event family\n";
          return 1;
        }
        if (manifest->diagnostic_trace_obligations.empty()) {
          std::cerr << manifest->node_id << " missing diagnostics obligations\n";
          return 1;
        }
      }
      return 0;
    }
    """
  )
  result = _compile_and_run(source)
  assert result.returncode == 0, result.stderr + result.stdout


def test_reference_profile_extends_the_same_catalog_without_changing_default_seed() -> None:
  source = textwrap.dedent(
    r"""
    #include <set>
    #include <stdexcept>
    #include "runtime/contracts/stage_node_manifest_registry.h"

    int main() {
      using namespace runtime::scheduler;
      using Profile = runtime::composition_contracts::BuiltinExecutionProfile;
      const auto& baseline = stage_node_manifest_registry_seed();
      const auto& reference = stage_node_manifest_registry_for_profile(Profile::MechanismReferenceV1);
      if (baseline.size() != 5 || reference.size() != 11 ||
          &stage_node_manifest_registry_for_profile(Profile::DefaultCompatibility) != &baseline ||
          enumerate_maintained_stage_node_manifests().size() != 3 ||
          enumerate_maintained_stage_node_manifests(Profile::DefaultCompatibility).size() != 3 ||
          enumerate_maintained_stage_node_manifests(Profile::MechanismReferenceV1).size() != 9 ||
          enumerate_selected_slice_strict_clock_domain_manifests().size() != 3 ||
          !kClockDomainAdvisoryOnly || !validate_stage_node_manifest_registry(reference).valid) return 1;
      std::set<std::string> writers;
      for (const auto& manifest : reference) {
        if (!manifest.node_id.starts_with("reference.")) continue;
        if (find_stage_node_manifest(manifest.node_id) != nullptr ||
            find_stage_node_manifest(manifest.node_id, Profile::MechanismReferenceV1) != &manifest)
          return 2;
        if (manifest.node_id != "reference.publish.v1" && !manifest.write_state_shards.empty()) return 3;
        for (const auto& shard : manifest.write_state_shards) {
          if (!writers.insert(shard).second) return 4;
        }
      }
      if (writers != std::set<std::string>{"reference.thermal.state", "reference.motion.state",
                                          "transform", "velocity"}) return 5;
      const auto* sample = find_stage_node_manifest("reference.sample_environment.v1",
                                                   Profile::MechanismReferenceV1);
      if (!sample || !contains_value(sample->required_barriers, "reference_step_reset")) return 6;
      try {
        (void)stage_node_manifest_registry_for_profile(static_cast<Profile>(99));
        return 7;
      } catch (const std::invalid_argument&) {}
      return 0;
    }
    """
  )
  result = _compile_and_run(source)
  assert result.returncode == 0, result.stderr + result.stdout


def test_selected_window_writer_requires_one_exact_publisher_in_the_selected_profile() -> None:
  source = textwrap.dedent(
    r"""
    #include <algorithm>
    #include "runtime/contracts/stage_node_manifest_registry.h"

    int main() {
      using namespace runtime::scheduler;
      using Profile = runtime::composition_contracts::BuiltinExecutionProfile;
      constexpr auto id = "observation_export.v1";
      for (auto profile : {Profile::DefaultCompatibility, Profile::MechanismReferenceV1}) {
        auto catalog = stage_node_manifest_registry_for_profile(profile);
        auto writer = std::find_if(catalog.begin(), catalog.end(),
                                   [id](const auto& node) { return node.node_id == id; });
        if (writer == catalog.end() || selected_window_writer(catalog, id) != &*writer) return 1;
        const auto original = *writer;
        writer->required_barriers.clear();
        if (selected_window_writer(catalog, id)) return 2;
        catalog.erase(writer);
        if (selected_window_writer(catalog, id)) return 3;
        catalog.push_back(original);
        catalog.push_back(original);
        if (selected_window_writer(catalog, id)) return 4;
        catalog.back().node_id = "other_observation_writer.v1";
        if (selected_window_writer(catalog, id)) return 5;
      }
      return 0;
    }
    """
  )
  result = _compile_and_run(source)
  assert result.returncode == 0, result.stderr + result.stdout
