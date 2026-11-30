import csv
import tempfile
import unittest
from pathlib import Path

from script.export_example_star import (
    EPOCH_BKJD,
    PERIOD_DAYS,
    TRANSIT_NUMBER,
    transit_rows,
    write_csv,
)


class ExportExampleStarTest(unittest.TestCase):
    def test_writes_time_and_flux_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "star.csv"
            center = EPOCH_BKJD + TRANSIT_NUMBER * PERIOD_DAYS
            rows = transit_rows(
                [center - 0.1, center, center + 0.1],
                [1000.0, 980.0, 1000.0],
                [1.0, 0.98, 1.0],
            )
            write_csv(rows, output)
            with output.open(newline="", encoding="utf-8") as stream:
                content = list(csv.reader(stream))
            self.assertEqual(
                content[0],
                ["time_bkjd", "pdcsap_flux_e_per_s", "relative_flux"],
            )
            self.assertEqual(
                content[1:],
                [[str(center - 0.1), "1000.0", "1.0"], [str(center), "980.0", "0.98"], [str(center + 0.1), "1000.0", "1.0"]],
            )


if __name__ == "__main__":
    unittest.main()
