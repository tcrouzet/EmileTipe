"""Vérifie le tirage des étoiles et les conditions de construction du manifeste."""

import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from script.dataset.build_benchmark import build_benchmark
from script.dataset.build_manifest import (
    System,
    Transit,
    consecutive_block,
    confirmed_systems,
    manifest_rows,
    parse_confirmed,
    parse_kepids,
    ranked_systems,
)
from script.dataset.build_training import build_training
from script.dataset.common import (
    DATASET_PROFILES, DatasetProfile, light_curve_filename, parse_quarters, read_csv,
)


EXAMPLE_QUARTERS = (4, 5, 6)


class BuildManifestTest(unittest.TestCase):
    """Exerce la sélection Kepler sans téléchargement."""

    def test_nasa_rows_are_parsed_in_memory(self):
        """Vérifie le passage des colonnes NASA aux transits et aux identifiants."""
        rows = [{
            "kepid": "42",
            "kepoi_name": "K00042.01",
            "kepler_name": "Kepler-42 b",
            "koi_period": "1.2",
            "koi_time0bk": "134.5",
            "koi_duration": "2.1",
        }]
        events = parse_confirmed(rows)
        self.assertEqual(events[0].kepid, 42)
        self.assertEqual(events[0].name, "Kepler-42 b")
        self.assertEqual(parse_kepids([{"kepid": "42"}]), {42})

    def test_selection_is_deterministic(self):
        """Inverser les entrées ne doit changer ni le tirage ni sa répartition."""
        events = [Transit(kepid, 2.0, 100.0, 2.0, "b") for kepid in range(1, 5)]
        candidates = {
            "CONFIRMED": confirmed_systems(events),
            "CONTROL": [System(kepid, "CONTROL") for kepid in range(101, 105)],
        }
        blocks = {system.kepid: EXAMPLE_QUARTERS for group in candidates.values() for system in group}
        splits = {"CONFIRMED": {"train": 3}, "CONTROL": {"train": 3}}
        first = manifest_rows(candidates, splits, blocks)
        reversed_candidates = {
            label: list(reversed(systems)) for label, systems in candidates.items()
        }
        second = manifest_rows(reversed_candidates, splits, blocks)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 6)

    def test_training_manifest_is_balanced_without_test_split(self):
        """L'entraînement doit contenir autant de positifs que de témoins."""
        profile = DATASET_PROFILES["training"]
        benchmark = DATASET_PROFILES["benchmark"]
        candidates = {
            "CONFIRMED": [System(kepid, "CONFIRMED") for kepid in range(1, 5)],
            "CONTROL": [System(kepid, "CONTROL") for kepid in range(101, 105)],
        }
        blocks = {system.kepid: EXAMPLE_QUARTERS for group in candidates.values() for system in group}
        rows = manifest_rows(
            candidates,
            blocks=blocks,
            class_splits={
                "CONFIRMED": {"train": 3, "validation": 1},
                "CONTROL": {"train": 3, "validation": 1},
            },
        )
        self.assertEqual(
            {label: sum(splits.values()) for label, splits in profile.class_splits.items()},
            {"CONFIRMED": 1_500, "CONTROL": 1_500},
        )
        self.assertEqual(
            {label: sum(splits.values()) for label, splits in benchmark.class_splits.items()},
            {"CONFIRMED": 30, "CONTROL": 2_970},
        )
        self.assertEqual(sum(row["split"] == "train" for row in rows), 6)
        self.assertEqual(sum(row["split"] == "validation" for row in rows), 2)
        self.assertNotIn("test", {row["split"] for row in rows})

    def test_changed_quota_prefers_already_downloaded_systems(self):
        """Un système complet reste sélectionné même s'il est loin dans l'ordre de tirage."""
        systems = [System(kepid, "CONTROL") for kepid in (101, 102, 103)]
        blocks = {system.kepid: EXAMPLE_QUARTERS for system in systems}
        _, _, already_downloaded = ranked_systems(systems, blocks)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            local = root / f"{already_downloaded.kepid:09d}"
            local.mkdir()
            for quarter in EXAMPLE_QUARTERS:
                (local / light_curve_filename(already_downloaded.kepid, quarter)).write_bytes(
                    b"SIMPLE" + bytes(3 * 2880 - 6)
                )
            rows = manifest_rows({"CONTROL": systems}, {"CONTROL": {"train": 1}}, blocks, root)
            self.assertEqual([row["kepid"] for row in rows], [already_downloaded.kepid])

    def test_builder_uses_another_complete_local_block(self):
        """Un autre bloc complet sur disque remplace le premier bloc du catalogue."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            local = root / "fits" / "000000042"
            local.mkdir(parents=True)
            for quarter in (14, 15, 16):
                (local / light_curve_filename(42, quarter)).write_bytes(b"SIMPLE" + bytes(3 * 2880 - 6))
            profile = DatasetProfile(root, {"CONTROL": {"train": 1}})
            mask = "".join("1" if q in (4, 5, 6, 14, 15, 16) else "0" for q in range(1, 18))
            with (
                patch.dict(DATASET_PROFILES, benchmark=profile, training=DatasetProfile(root / "training", {})),
                patch("script.dataset.build_manifest.fetch_csv", side_effect=[[], [], [{"kepid": "42", "st_quarters": mask}]]),
                patch("script.dataset.build_manifest.open_url", return_value=io.BytesIO(b"KPLR000000099-2010265121752,llc")),
                patch("script.dataset.download_fits.open_url") as download,
                patch("script.dataset.preprocessing.prepare_curve") as prepare,
            ):
                build_benchmark()
                download.assert_not_called()
                prepare.assert_called_once_with(root, 42, (14, 15, 16))
            row, = read_csv(root / "manifest.csv")
            self.assertEqual(row["quarters"], "14;15;16")

    def test_missing_comparison_manifest_stops_before_download(self):
        """Inutile de consulter la NASA si le jeu de comparaison n'existe pas."""
        with TemporaryDirectory() as directory:
            benchmark = DatasetProfile(Path(directory), {})
            with (
                patch.dict(DATASET_PROFILES, benchmark=benchmark),
                patch("script.dataset.build_manifest.fetch_csv") as fetch,
            ):
                with self.assertRaisesRegex(ValueError, "Manifeste de comparaison introuvable"):
                    build_training()
            fetch.assert_not_called()

    def test_failed_download_does_not_start_preprocessing(self):
        """Dans les deux scripts, l'échec du téléchargement arrête la construction."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "manifest.csv").write_text("kepid\n42\n", encoding="utf-8")
            with patch.dict(DATASET_PROFILES, benchmark=DatasetProfile(root, {})):
                for build in (build_benchmark, build_training):
                    with (
                        self.subTest(build=build.__name__),
                        patch(f"{build.__module__}.build_manifest"),
                        patch(f"{build.__module__}.download_fits", side_effect=ValueError("FITS manquant")),
                        patch(f"{build.__module__}.preprocess_dataset") as prepare,
                    ):
                        with self.assertRaisesRegex(ValueError, "FITS manquant"):
                            build()
                        prepare.assert_not_called()

    def test_builders_write_disjoint_manifests(self):
        """Les deux scripts téléchargent et préparent deux jeux sans étoile commune."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            splits = {"CONFIRMED": {"train": 1}, "CONTROL": {"train": 1}}
            benchmark = DatasetProfile(root / "benchmark", splits)
            training = DatasetProfile(root / "training", splits)
            confirmed = [
                dict(kepid=str(kepid), kepoi_name=f"K{kepid}",
                     koi_period="2", koi_time0bk="100", koi_duration="2")
                for kepid in (10, 11)
            ]
            flagged = [{"kepid": "12"}]
            stars = [{"kepid": str(kepid), "st_quarters": "00011100000000000"}
                     for kepid in (10, 11, 12, 14)]
            stars += [
                {"kepid": "13", "st_quarters": "00111100000000000"},  # Q3–Q6 observés.
                {"kepid": "15", "st_quarters": "00011010000000000"},  # Q4, Q5, Q7 : exclue.
            ]
            with (
                patch.dict(DATASET_PROFILES, benchmark=benchmark, training=training),
                patch("script.dataset.build_manifest.fetch_csv",
                      side_effect=[confirmed, flagged, stars] * 2) as fetch,
                patch("script.dataset.build_manifest.open_url",
                      side_effect=lambda _: io.BytesIO(b"KPLR000000013-2010265121752,llc")),
                patch("script.dataset.download_fits.open_url",
                      side_effect=lambda _: io.BytesIO(b"SIMPLE" + bytes(3 * 2880 - 6))) as download,
                patch("script.dataset.preprocessing.prepare_curve") as prepare,
            ):
                build_benchmark()
                build_training()
            self.assertEqual(download.call_count, 12)
            self.assertEqual(prepare.call_count, 4)
            samples = []
            for profile in (benchmark, training):
                rows = read_csv(profile.directory / "manifest.csv")
                self.assertCountEqual([row["label"] for row in rows], ["CONFIRMED", "CONTROL"])
                samples.append({row["kepid"] for row in rows})
                for row in rows:
                    # MAST n'a pas produit Q6 pour l'étoile 13 malgré les pixels observés.
                    expected = "3;4;5" if row["kepid"] == "13" else "4;5;6"
                    self.assertEqual(row["quarters"], expected)
            self.assertTrue(samples[0].isdisjoint(samples[1]))
            self.assertNotIn("12", samples[0] | samples[1])
            self.assertNotIn("15", samples[0] | samples[1])
            self.assertEqual(fetch.call_count, 6)
            for call in fetch.call_args_list:
                query = call.args[0]
                if "q1_q17_dr25_koi" in query:
                    self.assertIn("where koi_disposition='CONFIRMED'", query)

    def test_block_requires_three_consecutive_quarters(self):
        """Ne retient que des blocs consécutifs et privilégie les fichiers locaux."""
        self.assertIsNone(consecutive_block({4, 5, 7}))
        self.assertEqual(consecutive_block({3, 4, 5, 6}), (3, 4, 5))
        self.assertEqual(consecutive_block({3, 4, 5, 6}, {5, 6}), (4, 5, 6))
        self.assertEqual(consecutive_block({4, 5, 7, 8, 9}), (7, 8, 9))

    def test_short_quarters_are_excluded(self):
        """Les fichiers de Q1 et Q17 ne peuvent pas compléter un bloc."""
        self.assertIsNone(consecutive_block({1, 2, 3, 15, 16, 17}, {1, 17}))
        self.assertEqual(consecutive_block({1, 2, 3, 4}), (2, 3, 4))
        self.assertEqual(consecutive_block({14, 15, 16, 17}), (14, 15, 16))
        for value in ("1;2;3", "15;16;17"):
            with self.assertRaisesRegex(ValueError, "entre Q2 et Q16"):
                parse_quarters(value)


if __name__ == "__main__":
    unittest.main()
