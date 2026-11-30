"""Vérifie que le téléchargement et la lecture suivent le bloc du manifeste."""

import io
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

from astropy.io import fits

from script.dataset import preprocessing
from script.dataset.build_manifest import System, ranked_systems, system_manifest_row
from script.dataset.common import (
    DATASET_PROFILES,
    DatasetProfile,
    light_curve_filename,
    light_curve_filenames,
    read_csv,
    write_csv,
)
from script.dataset.download_fits import download_fits, fetch_system
from script.dataset.preprocessing import prepare_curve, preprocess_dataset
from script.dataset.read_curves import prepared_path, read_kepler_fits_system, read_prepared_curve


def fits_bytes(start=0):
    """Construit un petit FITS contenant les trois colonnes utilisées par le projet."""
    table = fits.BinTableHDU.from_columns([
        fits.Column(name="TIME", format="D", array=range(start, start + 12)),
        fits.Column(name="PDCSAP_FLUX", format="D", array=[20.] * 12),
        fits.Column(name="SAP_QUALITY", format="J", array=[0] * 12),
    ])
    stream = io.BytesIO()
    fits.HDUList([fits.PrimaryHDU(), table]).writeto(stream)
    return stream.getvalue()


FITS_CONTENT = fits_bytes()


class DatasetFitsTest(unittest.TestCase):
    """Utilise des fichiers et une archive simulés, sans accès réseau."""

    def test_missing_quarter_is_not_replaced(self):
        """À la reprise, Q4, Q5 et Q7 sur disque ne suffisent pas pour Q3–Q5."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            write_csv(root / "manifest.csv", [system_manifest_row(System(42, "CONTROL"), "validation", (3, 4, 5))])
            local = root / "fits" / "000000042"
            local.mkdir(parents=True)
            for quarter in (4, 5, 7):
                (local / light_curve_filename(42, quarter)).write_bytes(FITS_CONTENT)
            broken = local / light_curve_filename(42, 3)
            broken.write_bytes(b"incomplet")
            interrupted = broken.with_suffix(".fits.part")
            interrupted.write_bytes(b"interrompu")

            def archive(url):
                """Simule une archive à laquelle il manque le fichier Q3."""
                if url.endswith(light_curve_filename(42, 3)):
                    raise OSError("Fichier absent")
                return io.BytesIO(FITS_CONTENT)

            with (
                patch.dict(DATASET_PROFILES, benchmark=DatasetProfile(root.resolve(), {"CONTROL": {"validation": 1}})),
                patch("script.dataset.download_fits.open_url", side_effect=archive) as opened,
                patch("script.dataset.download_fits.catalog_candidates") as candidates,
            ):
                with self.assertRaisesRegex(ValueError, "sans les trois FITS du manifeste"):
                    download_fits(root)
                candidates.assert_not_called()
            self.assertEqual(
                [call.args[0].rsplit("/", 1)[-1] for call in opened.call_args_list],
                [light_curve_filename(42, 3)],
            )
            self.assertFalse(broken.exists())
            self.assertFalse(interrupted.exists())
            self.assertEqual({path.name for path in local.iterdir()},
                             {light_curve_filename(42, quarter) for quarter in (4, 5, 7)})
            self.assertEqual({path.name for path in root.iterdir()}, {"manifest.csv", "fits"})

    def test_alternate_q4_keeps_the_same_block(self):
        """Le fichier court est bien un Q4, pas une autre période."""
        standard, short = light_curve_filenames(42, 4)

        def archive(url):
            """Q4 n'est disponible que sous son autre nom."""
            if url.endswith(standard):
                raise HTTPError(url, 404, "Absent", {}, None)
            return io.BytesIO(FITS_CONTENT)

        with TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("script.dataset.download_fits.open_url", side_effect=archive) as opened:
                result = fetch_system(root, {"kepid": 42, "quarters": "4;5;6"})
            self.assertEqual(result, (42, False, []))
            self.assertFalse(prepared_path(root, 42, (4, 5, 6)).exists())
            self.assertEqual(
                [call.args[0].rsplit("/", 1)[-1] for call in opened.call_args_list],
                [standard, short, light_curve_filename(42, 5), light_curve_filename(42, 6)],
            )

    def test_missing_system_is_replaced_until_the_quota_is_met(self):
        """Deux absences confirmées ne font pas baisser le quota de témoins."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            benchmark, training = root / "benchmark", root / "training"
            block = (4, 5, 6)
            write_csv(benchmark / "manifest.csv", [system_manifest_row(System(42, "CONTROL"), "validation", block)])
            write_csv(training / "manifest.csv", [{"kepid": 43}])
            reserves = [System(kepid, "CONTROL") for kepid in (44, 45)]
            blocks = {system.kepid: block for system in reserves}
            first, last = ranked_systems(reserves, blocks)

            def archive(url):
                """Q5 manque pour le témoin d'origine et le premier remplaçant."""
                if url.endswith(tuple(light_curve_filename(kepid, 5) for kepid in (42, first.kepid))):
                    raise HTTPError(url, 404, "Absent", {}, None)
                return io.BytesIO(FITS_CONTENT)

            with (
                patch.dict(DATASET_PROFILES, benchmark=DatasetProfile(benchmark.resolve(), {"CONTROL": {"validation": 1}}), training=DatasetProfile(training, {})),
                patch("script.dataset.download_fits.open_url", side_effect=archive) as opened,
                patch("script.dataset.download_fits.catalog_candidates", return_value=({"CONTROL": reserves}, blocks)) as candidates,
            ):
                download_fits(benchmark)
                opened.reset_mock()
                download_fits(benchmark)
                opened.assert_not_called()
                candidates.assert_called_once_with({42, 43}, benchmark / "fits")

            row, = read_csv(benchmark / "manifest.csv")
            self.assertEqual((int(row["kepid"]), row["label"], row["split"]), (last.kepid, "CONTROL", "validation"))
            self.assertEqual({path.name for path in benchmark.iterdir()}, {"manifest.csv", "fits"})

    def test_truncated_transfer_is_not_saved(self):
        """Même avec un en-tête plausible, un transfert trop court est jeté."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            response = io.BytesIO(FITS_CONTENT)
            response.headers = {"Content-Length": str(len(FITS_CONTENT) + 2880)}
            with patch("script.dataset.download_fits.open_url", side_effect=[
                response, io.BytesIO(FITS_CONTENT), io.BytesIO(FITS_CONTENT),
            ]):
                _, unavailable, errors = fetch_system(root, {"kepid": 42, "quarters": "4;5;6"})
            self.assertFalse(unavailable)
            self.assertEqual(len(errors), 1)
            self.assertIn("incomplet", errors[0])
            self.assertEqual({path.name for path in (root / "fits" / "000000042").iterdir()},
                             {light_curve_filename(42, 5), light_curve_filename(42, 6)})

    def test_old_manifest_is_rejected_before_download(self):
        """Un quota modifié oblige à reconstruire le manifeste avant la reprise."""
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            write_csv(root / "manifest.csv", [system_manifest_row(System(42, "CONTROL"), "validation", (4, 5, 6))])
            with (
                patch.dict(DATASET_PROFILES, benchmark=DatasetProfile(root, {"CONTROL": {"validation": 2}})),
                patch("script.dataset.download_fits.open_url") as opened,
            ):
                with self.assertRaisesRegex(ValueError, "ne correspond plus aux effectifs"):
                    download_fits(root)
                opened.assert_not_called()

    def test_reader_uses_actual_dates_from_only_the_requested_block(self):
        """Conserve la pause entre quarters et ignore un fichier hors manifeste."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            write_csv(root / "manifest.csv", [{"kepid": 42, "quarters": "3;4;5"}])
            curves = root / "fits" / "000000042"
            curves.mkdir(parents=True)
            for quarter in (3, 4, 5, 6, 7):
                (curves / light_curve_filenames(42, quarter)[-1]).write_bytes(fits_bytes(quarter * 90))
            times, flux = read_kepler_fits_system(root, 42)
            self.assertEqual(len(times), 36)
            self.assertEqual(times[12] - times[11], 79)
            self.assertEqual(times[-1], 461)
            self.assertEqual(flux, [0.] * 36)

            # Une courbe d'exemple peut lire un bloc différent sans changer le manifeste.
            prepare_curve(root, 42, (4, 5, 6))
            output = curves / "prepared-4-5-6.csv"
            self.assertEqual(output.read_text(encoding="utf-8").splitlines()[:2],
                             ["time_bkjd,prepared_flux", "360.0,0.0"])
            example_times, example_flux = read_prepared_curve(root, 42, quarters=(4, 5, 6))
            self.assertEqual((example_times[0], example_times[-1]), (360, 551))
            self.assertEqual(example_flux, [0.] * 36)

    def test_resume_prepares_local_fits_and_only_recomputes_when_a_source_changes(self):
        """Prépare les FITS déjà présents, puis réutilise la courbe tant qu'ils ne changent pas."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            block = (4, 5, 6)
            write_csv(root / "manifest.csv", [system_manifest_row(System(42, "CONTROL"), "validation", block)])
            local = root / "fits" / "000000042"
            local.mkdir(parents=True)
            for quarter in block:
                (local / light_curve_filename(42, quarter)).write_bytes(fits_bytes(quarter * 90))

            with (
                patch.dict(DATASET_PROFILES, benchmark=DatasetProfile(root, {"CONTROL": {"validation": 1}})),
                patch("script.dataset.download_fits.open_url") as download,
                patch.object(preprocessing, "preprocess_flux", wraps=preprocessing.preprocess_flux) as preprocess,
            ):
                download_fits(root)
                preprocess.assert_not_called()
                preprocess_dataset(root)
                self.assertEqual(read_prepared_curve(root, 42)[0][0], 360)
                download_fits(root)
                preprocess_dataset(root)
                self.assertEqual(preprocess.call_count, 1)

                source = local / light_curve_filename(42, 4)
                source.write_bytes(fits_bytes(361))
                mtime = prepared_path(root, 42, block).stat().st_mtime_ns + 1
                os.utime(source, ns=(mtime, mtime))
                download_fits(root)
                preprocess_dataset(root)
                self.assertEqual(read_prepared_curve(root, 42)[0][0], 361)
                self.assertEqual(preprocess.call_count, 2)
                download.assert_not_called()
