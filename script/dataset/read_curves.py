"""Lit les FITS Kepler et les courbes préparées pour les analyses."""

from __future__ import annotations

import csv
import math
import statistics
from functools import cache
from pathlib import Path

from script.dataset.common import local_curve, parse_quarters, read_csv


PREPARED_COLUMNS = ("time_bkjd", "prepared_flux")


@cache
def manifest_quarters(dataset_dir: Path) -> dict[int, str]:
    """Charge une fois par exécution les périodes prévues pour chaque étoile."""
    return {int(row["kepid"]): row["quarters"] for row in read_csv(dataset_dir / "manifest.csv")}


def manifest_block(dataset_dir: Path, kepid: int) -> tuple[int, int, int]:
    """Retrouve les trois quarters retenus pour cette étoile."""
    planned = manifest_quarters(dataset_dir).get(kepid)
    if planned is None:
        raise ValueError(f"Étoile {kepid} absente du manifeste")
    return parse_quarters(planned)


def read_kepler_fits_system(
    dataset_dir: Path, kepid: int, *, quarters: tuple[int, int, int] | None = None
) -> tuple[list[float], list[float]]:
    """Lit et normalise le bloc du manifeste ou un bloc indiqué pour un exemple."""
    try:
        from astropy.io import fits
    except ImportError as error:
        raise ValueError(
            "La lecture FITS exige les dependances de requirements.txt"
        ) from error

    system_dir = dataset_dir / "fits" / f"{kepid:09d}"
    if quarters is None:
        quarters = manifest_block(dataset_dir, kepid)
    # Ignorer les anciens FITS restés sur disque mais absents du bloc choisi.
    paths = []
    for quarter in quarters:
        path = local_curve(system_dir, kepid, quarter)
        if path is None:
            raise ValueError(f"Bloc FITS incomplet pour KIC {kepid} : Q{quarter}")
        paths.append(path)

    samples: list[tuple[float, float]] = []
    for path in paths:
        with fits.open(path, memmap=True) as hdus:
            # Le premier bloc contient les métadonnées, le second les mesures de la courbe.
            table = hdus[1].data
            valid = [
                (float(time_value), float(flux_value))
                for time_value, flux_value, quality in zip(
                    table["TIME"], table["PDCSAP_FLUX"], table["SAP_QUALITY"]
                )
                if int(quality) == 0
                and math.isfinite(float(time_value))
                and math.isfinite(float(flux_value))
            ]
        if len(valid) < 10:
            raise ValueError(f"Pas assez de mesures valides dans {path.name}")
        # Comparer les variations autour du niveau habituel de chaque période d'observation.
        quarter_median = statistics.median(value for _, value in valid)
        if quarter_median == 0:
            raise ValueError(f"Flux médian nul dans {path.name}")
        samples.extend(
            (sample_time, value / quarter_median - 1.0)
            for sample_time, value in valid
        )

    # Utiliser les dates observées : aucun point n'est inventé dans les interruptions.
    samples.sort()
    return [time for time, _ in samples], [value for _, value in samples]


def prepared_path(dataset_dir: Path, kepid: int, quarters: tuple[int, int, int]) -> Path:
    """Nomme le fichier préparé d'après les quarters qu'il contient."""
    block = "-".join(map(str, quarters))
    return dataset_dir / "fits" / f"{kepid:09d}" / f"prepared-{block}.csv"


def read_prepared_curve(
    dataset_dir: Path, kepid: int, *, quarters: tuple[int, int, int] | None = None
) -> tuple[list[float], list[float]]:
    """Charge les dates et le flux déjà préparés, sans retraiter les FITS."""
    if quarters is None:
        quarters = manifest_block(dataset_dir, kepid)
    output = prepared_path(dataset_dir, kepid, quarters)
    if not output.is_file():
        raise ValueError(f"Courbe préparée absente : {output}. Relancer la construction du jeu.")
    times, flux = [], []
    with output.open(newline="", encoding="utf-8") as stream:
        rows = csv.reader(stream)
        if next(rows, None) != list(PREPARED_COLUMNS):
            raise ValueError(f"Colonnes inattendues dans {output}")
        for time, value in rows:
            times.append(float(time))
            flux.append(float(value))
    return times, flux
