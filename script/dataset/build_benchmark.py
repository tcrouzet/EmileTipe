"""Construit le jeu de comparaison : manifeste, FITS et courbes préparées."""

from script.dataset.build_manifest import build_manifest
from script.dataset.common import DATASET_PROFILES, other_dataset_ids
from script.dataset.download_fits import download_fits
from script.dataset.preprocessing import preprocess_dataset


def build_benchmark():
    """Sélectionne les étoiles, récupère les FITS et prépare les courbes."""
    profile = DATASET_PROFILES["benchmark"]
    build_manifest(profile, other_dataset_ids(profile.directory))
    download_fits(profile.directory)
    preprocess_dataset(profile.directory)


if __name__ == "__main__":
    try:
        build_benchmark()
    except (OSError, ValueError) as error:
        raise SystemExit(f"erreur : {error}") from error
