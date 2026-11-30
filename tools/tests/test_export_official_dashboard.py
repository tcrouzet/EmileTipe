import json
import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from script.dataset.common import manifest_digest
from script.export_official_dashboard import compare_decisions, dashboard_data, json_safe


class ExportOfficialDashboardTest(unittest.TestCase):
    def test_calibrates_on_validation_and_rejects_stale_scores(self):
        """Les scores du test ne règlent pas le seuil ; un ancien export est rejeté."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "manifest.csv").write_text(
                "kepid,label,split\n1,CONFIRMED,validation\n2,CONTROL,validation\n"
                "3,CONFIRMED,test\n4,CONTROL,test\n", encoding="utf-8",
            )
            selection = manifest_digest(root)

            def write_scores(method, split, first_id, scores):
                """Écrit de petites partitions où changer le seuil sur le test fausserait le résultat."""
                path = root / f"{method}-{split}.json"
                path.write_text(json.dumps({
                    "metadata": {"manifest_sha256": selection, "split": split, "generated_at": "2026-11-30T10:00:00+00:00"},
                    "results": [{"kepid": first_id + offset, "label": 2 - offset, "score": score,
                                 "period": 2, "duration": .1, "period_days": 2, "duration_days": .1}
                                for offset, score in enumerate(scores)],
                }), encoding="utf-8")
                return path

            official = [write_scores("official", "validation", 1, (30, 6)),
                        write_scores("official", "test", 3, (25, 40))]
            project = [write_scores("mybls", "validation", 1, (.3, .06)),
                       write_scores("mybls", "test", 3, (.5, .1))]
            result = dashboard_data(root, official, project)
            comparison = result["metadata"]["bls_comparison"]
            self.assertEqual((comparison["official_threshold"], comparison["project_threshold"]), (30, .3))
            self.assertEqual([row["kepid"] for row in result["results"]], [3, 4])
            self.assertEqual([row["detected"] for row in result["results"]], [False, True])
            self.assertEqual([row["project_detected"] for row in comparison["decisions"]], [True, False])

            (root / "manifest.csv").write_text((root / "manifest.csv").read_text() + "5,CONTROL,train\n")
            with self.assertRaisesRegex(ValueError, "manifeste actuel"):
                dashboard_data(root, official, project)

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
