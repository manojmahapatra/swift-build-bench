import json
from pathlib import Path
import unittest

from scripts.sanitize_results import _clean


class PublicationArtifactTests(unittest.TestCase):
    def test_amended_matrix_is_150_cells_and_size_configs_match(self) -> None:
        root = Path(__file__).resolve().parents[1]
        matrix = json.loads((root / "configs/publication-matrix.json").read_text())
        expected = len(matrix["module_counts"]) * len(matrix["graph_shapes"])
        expected *= len(matrix["systems"]) * len(matrix["scenarios"]) * matrix["trials"]
        self.assertEqual(150, expected)
        for count in matrix["module_counts"]:
            config = json.loads((root / f"configs/publication-{count}.json").read_text())
            self.assertEqual(count, config["workload"]["module_count"])
            self.assertEqual(matrix["graph_shapes"], [config["workload"]["graph_shape"]])
            self.assertEqual(matrix["systems"], config["systems"])
            self.assertEqual(matrix["scenarios"], config["scenarios"])
            self.assertEqual(matrix["trials"], config["trials"])
            self.assertTrue(config["require_ac_power"])

    def test_sanitizer_removes_local_paths_and_identity(self) -> None:
        value = {
            "command": "/Users/alice/Code/project/results/x",
            "environment": "USER=alice SSH_AUTH_SOCK=/private/tmp/socket",
        }
        cleaned = _clean(value)
        self.assertNotIn("/Users/", str(cleaned))
        self.assertNotIn("/private/", str(cleaned))
        self.assertNotIn("alice", str(cleaned))


if __name__ == "__main__":
    unittest.main()
