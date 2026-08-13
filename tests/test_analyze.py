import json
from pathlib import Path
import tempfile
import unittest

from swiftbuildbench.analyze import analyze_experiment, experiment_status, summarize


class AnalysisTests(unittest.TestCase):
    def test_summary_statistics(self) -> None:
        result = summarize([1.0, 2.0, 3.0, 4.0])
        self.assertEqual(4, result["n"])
        self.assertEqual(2.5, result["median"])
        self.assertEqual(2.5, result["mean"])
        self.assertAlmostEqual(1.6666666667, result["variance"])
        self.assertEqual(3.85, result["p95"])

    def test_single_value_has_zero_sample_variance(self) -> None:
        result = summarize([7.0])
        self.assertEqual(0.0, result["variance"])
        self.assertEqual(7.0, result["p95"])

    def test_failed_trials_make_experiment_invalid_and_are_reported(self) -> None:
        config = {
            "experiment_name": "fixture",
            "systems": ["bazel", "xcode"],
            "scenarios": ["clean"],
            "trials": 1,
        }
        records = [
            {
                "system": "bazel",
                "scenario": "clean",
                "trial": 1,
                "success": False,
                "returncode": 1,
            },
            {
                "system": "xcode",
                "scenario": "clean",
                "trial": 1,
                "success": True,
                "returncode": 0,
                "metrics": {"wall_time_seconds": 1.0, "work_units_executed": 2},
                "product_validation": {"returncode": 0, "stdout": "42\n"},
            },
        ]
        with tempfile.TemporaryDirectory() as directory:
            experiment = Path(directory)
            (experiment / "config.json").write_text(json.dumps(config))
            (experiment / "trials.jsonl").write_text(
                "".join(json.dumps(record) + "\n" for record in records)
            )
            status = experiment_status(experiment)
            self.assertFalse(status["valid"])
            self.assertEqual(1, status["failed_trials"])
            self.assertEqual(1, status["failure_stages"]["build"])
            _, report_path = analyze_experiment(experiment)
            report = report_path.read_text()
            self.assertIn("Overall status: **INVALID**", report)
            self.assertIn("| bazel | clean | 0 | 1 | 0 | 1 | 0 |", report)


if __name__ == "__main__":
    unittest.main()
