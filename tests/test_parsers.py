import json
from pathlib import Path
import tempfile
import unittest

from swiftbuildbench.parsers import parse_bazel_bep, parse_xcode_log


class ParserTests(unittest.TestCase):
    def test_bazel_build_metrics(self) -> None:
        event = {
            "buildMetrics": {
                "actionSummary": {
                    "actionsExecuted": "14",
                    "actionData": [
                        {"mnemonic": "SwiftCompile", "actionsExecuted": "10"},
                        {"mnemonic": "SwiftLink", "actionsExecuted": "1"},
                    ],
                    "runnerCount": [{"name": "remote cache hit", "count": 3}],
                },
                "timingMetrics": {"wallTimeInMs": "1250", "cpuTimeInMs": "4400"},
            }
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bep.jsonl"
            path.write_text(json.dumps(event) + "\n")
            parsed = parse_bazel_bep(path)
            self.assertEqual(14, parsed["work_units_executed"])
            self.assertEqual(10, parsed["compile_tasks_executed"])
            self.assertEqual(1, parsed["link_tasks_executed"])
            self.assertEqual(3, parsed["native_remote_cache_hits"])
            self.assertEqual(1.25, parsed["build_tool_wall_time_seconds"])

    def test_xcode_task_log(self) -> None:
        log = """SwiftCompile normal arm64 Compiling A.swift
SwiftEmitModule normal arm64 Emitting module A
Libtool /tmp/libA.a normal
Ld /tmp/BenchmarkApp normal
note: unrelated
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "xcode.log"
            path.write_text(log)
            parsed = parse_xcode_log(path)
            self.assertEqual(2, parsed["compile_tasks_executed"])
            self.assertEqual(1, parsed["archive_tasks_executed"])
            self.assertEqual(1, parsed["link_tasks_executed"])
            self.assertEqual(4, parsed["work_units_executed"])

    def test_xcode_timing_summary_avoids_duplicate_driver_lines(self) -> None:
        log = """SwiftCompile normal arm64 /tmp/A.swift
SwiftCompile normal arm64 Compiling A.swift
SwiftEmitModule normal arm64 Emitting module A
SwiftCompile (30 tasks) | 1.0 seconds
SwiftEmitModule (2 tasks) | 0.2 seconds
Libtool (3 tasks) | 0.1 seconds
Ld (1 task) | 0.1 seconds
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "xcode.log"
            path.write_text(log)
            parsed = parse_xcode_log(path)
            self.assertEqual(32, parsed["compile_tasks_executed"])
            self.assertEqual(3, parsed["archive_tasks_executed"])
            self.assertEqual(1, parsed["link_tasks_executed"])
            self.assertEqual(36, parsed["work_units_executed"])


if __name__ == "__main__":
    unittest.main()
