import json
import math
import tempfile
import unittest
from pathlib import Path

from script.export_official_dashboard import compare_decisions, json_safe, version_javascript


class ExportOfficialDashboardTest(unittest.TestCase):
    def test_versions_javascript_with_build_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            index = Path(directory) / "index.html"
            index.write_text('<script src="app.js?v=old"></script>', encoding="utf-8")
            version_javascript(index, 123456)
            self.assertEqual(
                index.read_text(encoding="utf-8"),
                '<script src="app.js?v=123456"></script>',
            )

    def test_replaces_non_finite_numbers_with_json_null(self):
        payload = {"rows": [{"finite": 2.5, "infinite": math.inf, "missing": math.nan}]}
        encoded = json.dumps(json_safe(payload), allow_nan=False)
        self.assertEqual(
            json.loads(encoded),
            {"rows": [{"finite": 2.5, "infinite": None, "missing": None}]},
        )

    def test_compares_binary_decisions_on_common_systems(self):
        project = [
            {"kepid": 1, "label": 2, "score": 5.0, "period": 2.0, "duration": 0.1, "detected": True},
            {"kepid": 2, "label": 1, "score": 4.0, "period": 3.0, "duration": 0.2, "detected": True},
            {"kepid": 3, "label": 1, "score": 1.0, "period": 4.0, "duration": 0.3, "detected": False},
        ]
        official = [
            {"kepid": 1, "label": 2, "score": 50.0, "period_days": 2.1, "duration_days": 0.11, "detected": True},
            {"kepid": 2, "label": 1, "score": 40.0, "period_days": 3.1, "duration_days": 0.21, "detected": False},
            {"kepid": 4, "label": 1, "score": 10.0, "period_days": 4.1, "duration_days": 0.31, "detected": False},
        ]
        self.assertEqual(
            compare_decisions(project, official, positive_label=2),
            {
                "systems": 2,
                "both_positive": 1,
                "both_negative": 0,
                "project_only": 1,
                "official_only": 0,
                "project_correct": 1,
                "official_correct": 2,
                "decisions": [
                    {
                        "kepid": "1",
                        "real_positive": True,
                        "project_score": 5.0,
                        "project_period": 2.0,
                        "project_duration": 0.1,
                        "project_detected": True,
                        "official_score": 50.0,
                        "official_period": 2.1,
                        "official_duration": 0.11,
                        "official_detected": True,
                        "project_correct": True,
                        "official_correct": True,
                    },
                    {
                        "kepid": "2",
                        "real_positive": False,
                        "project_score": 4.0,
                        "project_period": 3.0,
                        "project_duration": 0.2,
                        "project_detected": True,
                        "official_score": 40.0,
                        "official_period": 3.1,
                        "official_duration": 0.21,
                        "official_detected": False,
                        "project_correct": False,
                        "official_correct": True,
                    },
                ],
            },
        )


if __name__ == "__main__":
    unittest.main()
