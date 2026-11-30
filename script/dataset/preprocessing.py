"""Prépare le flux des courbes de lumière avant la détection de transits."""

from __future__ import annotations

import csv
import math
import statistics
from collections.abc import Iterable, Sequence
from pathlib import Path

from tqdm import tqdm

from script import config
from script.dataset import read_curves
from script.dataset.common import local_curve, parse_quarters, read_csv


# Refaire les courbes si les réglages, la lecture des FITS ou le nettoyage changent.
PREPARATION_MTIME = max(
    Path(source).stat().st_mtime_ns for source in (__file__, config.__file__, read_curves.__file__)
)


def robust_location_scale(values: Sequence[float]) -> tuple[float, float]:
    """Retourne la mediane et une estimation robuste de l'ecart-type."""
    location = statistics.median(values)
    # La médiane des écarts résiste mieux à quelques mesures aberrantes qu'un écart-type.
    mad = statistics.median(abs(value - location) for value in values)
    # Pour un bruit gaussien, ce facteur ramène la médiane des écarts à l'échelle de l'écart-type.
    scale = 1.4826 * mad
    if scale <= 0:
        scale = statistics.pstdev(values)
    # Une courbe constante doit rester utilisable sans division par zéro.
    return location, scale if scale > 0 else 1e-12


def running_median(values: Sequence[float], window: int) -> list[float]:
    """Estime le niveau autour de chaque mesure par la médiane de ses voisines."""
    if window < 3:
        return [statistics.median(values)] * len(values)
    # Un nombre impair laisse autant de points de chaque côté de la mesure centrale.
    if window % 2 == 0:
        window += 1
    half = window // 2
    return [
        statistics.median(values[max(0, index - half) : index + half + 1])
        for index in range(len(values))
    ]


def preprocess_flux(
    flux: Iterable[float],
    *,
    cadence_days: float = config.CADENCE_DAYS,
    detrend_window_days: float = config.DETREND_WINDOW_DAYS,
    sigma_clip: float = config.SIGMA_CLIP,
) -> tuple[list[float], float]:
    """Retire la tendance lente et renvoie le flux centré, borné, et un bruit de référence de 1."""
    values: list[float] = []
    for raw_value in flux:
        value = float(raw_value)
        if math.isfinite(value):
            values.append(value)
    if len(values) < 10:
        raise ValueError("Une courbe doit contenir au moins 10 valeurs finies")

    # Convertir les jours en nombre de mesures, puis retirer la variation lente de l'étoile.
    window = max(3, round(detrend_window_days / cadence_days))
    trend = running_median(values, window)
    residuals = [value - local_trend for value, local_trend in zip(values, trend)]
    location, noise = robust_location_scale(residuals)
    # Dans cette unité, le bruit vaut 1 ; on borne les valeurs extrêmes sans supprimer de point.
    normalized = [(value - location) / noise for value in residuals]
    return [max(-sigma_clip, min(sigma_clip, value)) for value in normalized], 1.0


def prepared_is_current(dataset_dir: Path, kepid: int, quarters: tuple[int, int, int]) -> bool:
    """Vérifie si la courbe est plus récente que ses fichiers sources."""
    output = read_curves.prepared_path(dataset_dir, kepid, quarters)
    if not output.is_file():
        return False
    mtime = output.stat().st_mtime_ns
    return mtime >= PREPARATION_MTIME and all(
        (source := local_curve(output.parent, kepid, quarter)) is not None
        and source.stat().st_mtime_ns <= mtime
        for quarter in quarters
    )


def write_prepared_curve(output: Path, times: Sequence[float], flux: Sequence[float]) -> None:
    """Écrit une date et une valeur de flux préparé par ligne, sans arrondir."""
    temporary = output.with_suffix(".csv.part")
    try:
        # Ne rendre visible le CSV qu'une fois toutes les lignes écrites.
        with temporary.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(read_curves.PREPARED_COLUMNS)
            writer.writerows(zip(times, flux, strict=True))
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)


def prepare_curve(dataset_dir: Path, kepid: int, quarters: tuple[int, int, int]) -> None:
    """Reconstruit la courbe à partir des trois FITS et enregistre le flux normalisé."""
    if prepared_is_current(dataset_dir, kepid, quarters):
        return
    times, flux = read_curves.read_kepler_fits_system(dataset_dir, kepid, quarters=quarters)
    prepared, _ = preprocess_flux(flux)
    write_prepared_curve(read_curves.prepared_path(dataset_dir, kepid, quarters), times, prepared)


def preprocess_dataset(dataset_dir: Path) -> None:
    """Prépare les courbes du manifeste à partir des seuls fichiers locaux."""
    for partial in (dataset_dir / "fits").glob("*/prepared-*.csv.part"):
        partial.unlink()
    errors = []
    rows = read_csv(dataset_dir / "manifest.csv")
    for row in tqdm(rows, desc="Prétraitement", unit="système"):
        kepid = int(row["kepid"])
        try:
            prepare_curve(dataset_dir, kepid, parse_quarters(row["quarters"]))
        except (OSError, ValueError, KeyError, IndexError) as error:
            errors.append(f"KIC {kepid} : {error}")
    if errors:
        raise ValueError(f"{len(errors)} courbe(s) non préparée(s). {errors[0]}")
