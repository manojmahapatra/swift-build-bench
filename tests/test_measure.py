from pathlib import Path
import tempfile
import unittest

from swiftbuildbench.measure import parse_bsd_time


class MeasurementTests(unittest.TestCase):
    def test_parses_macos_posix_time_output(self) -> None:
        output = """real 4.59
user 8.10
sys 1.25
          123456  maximum resident set size
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "time.txt"
            path.write_text(output)
            self.assertEqual(
                {"real": 4.59, "user": 8.1, "sys": 1.25, "maximum_rss": 123456},
                parse_bsd_time(path),
            )


if __name__ == "__main__":
    unittest.main()
