from pathlib import Path
import subprocess
import tempfile
import unittest

from swiftbuildbench.experiment import _mutation, _process_failure_message


class ExperimentTests(unittest.TestCase):
    def test_signal_failure_preserves_command_and_process_output(self) -> None:
        completed = subprocess.CompletedProcess(
            args=["xcodegen", "generate"],
            returncode=-5,
            stdout="Generating project...\n",
            stderr="fatal diagnostic\n",
        )
        message = _process_failure_message(
            "XcodeGen", ["xcodegen", "generate"], completed
        )
        self.assertIn("SIGTRAP (5)", message)
        self.assertIn('Command: ["xcodegen", "generate"]', message)
        self.assertIn("Generating project...", message)
        self.assertIn("fatal diagnostic", message)

    def test_public_api_mutation_changes_consumed_inlinable_signature_and_restores_it(self) -> None:
        source = """public enum Module0001 {
    @inlinable
    public static func publicStamp() -> Int { // SBB_API_MUTATION_POINT
        return 2
    }
}
"""
        manifest = {"graph": {"leaf_module": 0, "shared_module": 1}}
        with tempfile.TemporaryDirectory() as directory:
            workload = Path(directory)
            path = workload / "Sources/Module0001/Public.swift"
            path.parent.mkdir(parents=True)
            path.write_text(source)
            with _mutation(workload, manifest, "shared_public_api", 7):
                self.assertIn("publicStamp(_ apiToken: Int = 7)", path.read_text())
                self.assertIn("return 2 &+ apiToken", path.read_text())
            self.assertEqual(source, path.read_text())


if __name__ == "__main__":
    unittest.main()
