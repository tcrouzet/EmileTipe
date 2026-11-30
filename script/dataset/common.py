"""Configuration des jeux Kepler, lecture et écriture CSV, et accès HTTP."""

import csv
import hashlib
import ssl
import urllib.request
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Sequence

from script import config


# Q1 et Q17 ont duré environ un mois et ne sont pas comparables aux autres.
USABLE_QUARTERS = range(2, 17)
# L'archive MAST encode les quarters par ces identifiants dans les noms de fichiers.
QUARTER_FILE_IDS = {
    1: "2009166043257", 2: "2009259160929", 3: "2009350155506",
    4: "2010078095331", 5: "2010174085026", 6: "2010265121752",
    7: "2010355172524", 8: "2011073133259", 9: "2011177032512",
    10: "2011271113734", 11: "2012004120508", 12: "2012088054726",
    13: "2012179063303", 14: "2012277125453", 15: "2013011073258",
    16: "2013098041711", 17: "2013131215648",
}
BENCHMARK_DIR = config.DATA_DIR / "kepler_3000"


@dataclass(frozen=True)
class DatasetProfile:
    """Dossier de sortie et effectifs à tirer par classe et par partition."""

    directory: Path
    class_splits: dict[str, dict[str, int]]


DATASET_PROFILES = {
    "benchmark": DatasetProfile(
        BENCHMARK_DIR,
        {
            # Environ 1 % des étoiles du catalogue Kepler ont une planète confirmée.
            "CONFIRMED": {"train": 22, "validation": 4, "test": 4},
            "CONTROL": {"train": 2_078, "validation": 446, "test": 446},
        },
    ),
    "training": DatasetProfile(
        config.DATA_DIR / "kepler_training",
        {
            "CONFIRMED": {"train": 1_200, "validation": 300},
            "CONTROL": {"train": 1_200, "validation": 300},
        },
    ),
}


def read_csv(path: Path) -> list[dict[str, str]]:
    """Lit un CSV local : chaque ligne devient un dictionnaire de colonnes."""
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def manifest_digest(dataset_dir: Path) -> str:
    """Identifie la sélection des étoiles et de leurs quarters utilisée pour un calcul."""
    return hashlib.sha256((dataset_dir / "manifest.csv").read_bytes()).hexdigest()


def parse_quarters(value: str) -> tuple[int, int, int]:
    """Lit les trois quarters consécutifs inscrits dans le manifeste."""
    first, middle, last = map(int, value.split(";"))
    if (middle, last) != (first + 1, first + 2) or not (
        first in USABLE_QUARTERS and last in USABLE_QUARTERS
    ):
        raise ValueError(f"Trois quarters consécutifs entre Q2 et Q16 sont exigés : {value}")
    return first, middle, last


def light_curve_filename(kepid: int, quarter: int) -> str:
    """Renvoie le nom MAST du fichier de courbe à cadence longue d'un quarter."""
    return f"kplr{kepid:09d}-{QUARTER_FILE_IDS[quarter]}_llc.fits"


def light_curve_filenames(kepid: int, quarter: int) -> tuple[str, ...]:
    """Donne les noms possibles du même quarter, sans changer le bloc choisi."""
    standard = light_curve_filename(kepid, quarter)
    if quarter == 4:
        # Le module en panne a produit un Q4 plus court, avec une autre date de fin.
        return standard, f"kplr{kepid:09d}-2010009091648_llc.fits"
    return (standard,)


def valid_fits(path: Path) -> bool:
    """Vérifie l'en-tête et la taille des blocs d'un fichier de courbe FITS."""
    try:
        size = path.stat().st_size
        # Un fichier FITS est constitué de blocs entiers de 2 880 octets.
        if size < 3 * 2880 or size % 2880:
            return False
        with path.open("rb") as stream:
            return stream.read(6) == b"SIMPLE"
    except (FileNotFoundError, IsADirectoryError):
        return False


def local_curve(directory: Path, kepid: int, quarter: int) -> Path | None:
    """Renvoie le fichier valide de ce quarter, quel que soit son nom dans MAST."""
    for name in light_curve_filenames(kepid, quarter):
        path = directory / name
        if valid_fits(path):
            return path
    return None


def complete_system(fits_root: Path, kepid: int, quarters: tuple[int, int, int]) -> bool:
    """Une étoile compte seulement si ses trois quarters prévus sont présents."""
    directory = fits_root / f"{kepid:09d}"
    return all(local_curve(directory, kepid, quarter) is not None for quarter in quarters)


def other_dataset_ids(directory: Path) -> set[int]:
    """Donne les étoiles réservées par l'autre manifeste, s'il existe."""
    reserved = set()
    for profile in DATASET_PROFILES.values():
        manifest = profile.directory / "manifest.csv"
        if profile.directory.resolve() != directory.resolve() and manifest.is_file():
            reserved.update(int(row["kepid"]) for row in read_csv(manifest))
    return reserved


def write_csv(path: Path, rows: Sequence[dict]) -> None:
    """Écrit les lignes dans un fichier temporaire avant de remplacer le CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    with temporary.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


@cache
def _ssl_context() -> ssl.SSLContext:
    """Réutilise la configuration qui vérifie les certificats des sites interrogés."""
    try:
        import certifi
    except ImportError:
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


def open_url(url: str):
    """Ouvre une réponse HTTP ; le bloc `with` de l'appelant la referme."""
    request = urllib.request.Request(url, headers={"User-Agent": "EmileType-TIPE/1.0"})
    return urllib.request.urlopen(request, timeout=120, context=_ssl_context())
