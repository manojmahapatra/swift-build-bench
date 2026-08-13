import json
from pathlib import Path
import tempfile
import unittest

from swiftbuildbench.generator import generate_workload, verify_workload
from swiftbuildbench.model import WorkloadSpec


class GeneratorTests(unittest.TestCase):
    def test_generates_both_build_graphs_and_hashes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "workload"
            spec = WorkloadSpec(
                module_count=8,
                sources_per_module=2,
                declarations_per_source=2,
                graph_shape="balanced",
            )
            manifest = generate_workload(spec, output)
            self.assertEqual(8, len(manifest["graph"]["nodes"]))
            self.assertTrue((output / "BUILD.bazel").exists())
            self.assertTrue((output / "MODULE.bazel").exists())
            self.assertTrue((output / "project.json").exists())
            self.assertTrue((output / "Sources/BenchmarkApp/main.swift").exists())
            self.assertTrue((output / "Sources/Module0000/Public.swift").exists())
            self.assertIn(
                "@rules_swift//swift:swift_binary.bzl",
                (output / "BUILD.bazel").read_text(),
            )
            self.assertIn(
                'copts = ["-Onone", "-g", "-swift-version", "6"]',
                (output / "BUILD.bazel").read_text(),
            )
            project = json.loads((output / "project.json").read_text())
            self.assertEqual(9, len(project["targets"]))
            self.assertEqual(
                {"Debug": "debug", "Release": "release"}, project["configs"]
            )
            self.assertNotIn("createIntermediateGroups", project["options"])
            for target_name, target in project["targets"].items():
                for dependency in target.get("dependencies", []):
                    self.assertNotIn(
                        "link",
                        dependency,
                        f"{target_name} must use XcodeGen's target-aware link default",
                    )
            self.assertIn("BUILD.bazel", manifest["files"])
            self.assertEqual("swift-build-bench/0.1.4", manifest["generator"])
            self.assertEqual([], verify_workload(output, manifest))

            (output / "Sources/Module0000/Public.swift").write_text("changed\n")
            self.assertIn(
                "modified: Sources/Module0000/Public.swift",
                verify_workload(output, manifest),
            )

    def test_same_spec_produces_identical_checksums(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            spec = WorkloadSpec(module_count=12, graph_shape="layered", seed=99)
            first = generate_workload(spec, root / "first")
            second = generate_workload(spec, root / "second")
            self.assertEqual(first["files"], second["files"])


if __name__ == "__main__":
    unittest.main()
