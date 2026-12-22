import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.runners.ci_configured_impact_evidence import summarize


class ConfiguredImpactEvidenceTest(unittest.TestCase):
    def write(self, directory, name, value):
        (directory / name).write_text(json.dumps(value), encoding="utf-8")

    def test_read_existing_build_graph_and_report_unknown_owners(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp) / "source"
            build = Path(tmp) / "build"
            repo.mkdir()
            reply = build / ".cmake/api/v1/reply"
            reply.mkdir(parents=True)
            self.write(reply, "index-fixture.json", {"reply": {"codemodel-v2": {"jsonFile": "model.json"}}})
            core = {"id": "lib", "name": "library", "jsonFile": "library.json"}
            test = {"id": "probe", "name": "test_program", "jsonFile": "probe.json"}
            model = {"kind": "codemodel", "version": {"major": 2},
                     "paths": {"source": str(repo), "build": str(build)},
                     "configurations": [{"name": "Debug", "targets": []},
                                        {"name": "Release", "targets": [core, test]}]}
            self.write(reply, "model.json", model)
            self.write(reply, "library.json", {
                "id": "lib", "name": "library", "type": "STATIC_LIBRARY",
                "sources": [{"path": "library.cpp"}, {"path": str(build / "generated.cpp"), "isGenerated": True},
                            {"path": "untracked.cpp"}, {"path": str(Path(tmp) / "external.cpp")}],
            })
            self.write(reply, "probe.json", {
                "id": "probe", "name": "test_program", "type": "EXECUTABLE",
                "sources": [{"path": "test.cpp"}], "dependencies": [{"id": "lib"}, {"id": "unresolved"}],
                "artifacts": [{"path": "test_program"}],
            })
            ctest = {"kind": "ctestInfo", "version": {"major": 1}, "tests": [
                {"name": "core_test", "command": [str(build / "test_program"), "private-arg"],
                 "properties": [{"name": "LABELS", "value": ["fast"]}]},
                {"name": "other_test", "command": ["other-runner"]},
                {"name": "not_built"},
            ]}
            result = summarize(repo, build, {"library.cpp", "test.cpp"}, ctest)
            self.assertEqual(result["targets"]["lib"]["tracked_declared_sources"], ["library.cpp"])
            self.assertEqual(result["targets"]["lib"]["generated_external_or_untracked_source_count"], 3)
            self.assertEqual(result["targets"]["probe"]["build_dependencies"], ["lib", "unresolved"])
            self.assertEqual(result["unresolved_build_dependency_ids"], ["unresolved"])
            self.assertEqual(result["ctest"][0], {"name": "core_test", "labels": ["fast"],
                                                  "direct_executable_target_ids": ["probe"]})
            self.assertEqual(result["ctest"][1]["direct_executable_target_ids"], [])
            self.assertEqual(result["ctest"][2]["direct_executable_target_ids"], [])
            serialized = json.dumps(result)
            self.assertNotIn(str(tmp), serialized)
            self.assertNotIn("private-arg", serialized)
            self.assertIn("cannot authorize reduced validation", serialized)
            # Stale or wrong-configuration evidence is not accepted.
            model["paths"]["source"] = str(Path(tmp) / "other")
            self.write(reply, "model.json", model)
            with self.assertRaisesRegex(ValueError, "not for this source/build checkout"):
                summarize(repo, build, {"library.cpp", "test.cpp"}, ctest)


if __name__ == "__main__":
    unittest.main()
