"""Lecture commune des courbes Kepler utilisées par les deux BLS."""

from __future__ import annotations

import csv
import math
import statistics
from pathlib import Path
from typing import Iterator


def read_kepler_csv(path: Path) -> Iterator[tuple[int, list[float]]]:
    """Lit un CSV Kaggle et produit les paires ``(label, flux)`` valides."""
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.reader(stream)
        try:
            header = next(reader)
        except StopIteration as error:
            raise ValueError(f"Fichier vide : {path}") from error
        if not header or header[0].strip().upper() != "LABEL":
            raise ValueError("La premiere colonne du CSV doit etre LABEL")
        if len(header) < 11:
            raise ValueError(
                f"{path} ne contient que {len(header) - 1} mesures de flux ; "
                "il en faut au moins 10"
            )
        for line_number, row in enumerate(reader, start=2):
            if not row or not row[0].strip():
                continue
            try:
                label = int(float(row[0]))
                values = [float(value) for value in row[1:] if value.strip()]
            except ValueError as error:
                raise ValueError(f"Valeur invalide a la ligne {line_number}") from error
            if len(values) >= 10:
                yield label, values


def read_kepler_fits_system(
    dataset_dir: Path, kepid: int
) -> tuple[list[float], list[float]]:
    """Lit, normalise par trimestre et concatene les FITS d'un systeme."""
    try:
        from astropy.io import fits
    except ImportError as error:
        raise ValueError(
            "La lecture FITS exige les dependances de requirements.txt"
        ) from error

    system_dir = dataset_dir / "fits" / f"{kepid:09d}"
    paths = sorted(system_dir.glob("*_llc.fits"))
    if not paths:
        raise ValueError(f"Aucun FITS trouve pour KIC {kepid}")

    samples: list[tuple[float, float]] = []
    for path in paths:
        with fits.open(path, memmap=True) as hdus:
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
            continue
        quarter_median = statistics.median(value for _, value in valid)
        if quarter_median == 0:
            continue
        samples.extend(
            (sample_time, value / quarter_median - 1.0)
            for sample_time, value in valid
        )

    if len(samples) < 10:
        raise ValueError(f"Pas assez de mesures valides pour KIC {kepid}")
    samples.sort()
    return [time for time, _ in samples], [value for _, value in samples]
