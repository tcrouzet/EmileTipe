"""Construit le jeu d'entraînement : manifeste, FITS et courbes préparées."""

from script.dataset.build_manifest import build_manifest
from script.dataset.common import DATASET_PROFILES, other_dataset_ids
from script.dataset.download_fits import download_fits
from script.dataset.preprocessing import preprocess_dataset


def build_training():
    """Sélectionne les étoiles, récupère les FITS et prépare les courbes."""
    comparison = DATASET_PROFILES["benchmark"].directory / "manifest.csv"
    # Vérifier le manifeste avant tout appel à la NASA.
    if not comparison.is_file():
        raise ValueError(
            f"Manifeste de comparaison introuvable : {comparison}. "
            "Lancer d'abord ./download_3000.sh."
        )
    profile = DATASET_PROFILES["training"]
    build_manifest(profile, other_dataset_ids(profile.directory))
    download_fits(profile.directory)
    preprocess_dataset(profile.directory)


if __name__ == "__main__":
    try:
        build_training()
    except (OSError, ValueError) as error:
        raise SystemExit(f"erreur : {error}") from error
