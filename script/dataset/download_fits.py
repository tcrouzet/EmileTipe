#!/usr/bin/env python3
"""Télécharge les fichiers FITS Kepler indiqués dans le manifeste."""

from __future__ import annotations

import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError

from tqdm import tqdm

from script.dataset.build_manifest import catalog_candidates, ranked_systems, system_manifest_row
from script.dataset.common import (
    DATASET_PROFILES,
    complete_system,
    light_curve_filenames,
    local_curve,
    open_url,
    other_dataset_ids,
    parse_quarters,
    read_csv,
    valid_fits,
    write_csv,
)


# Copie publique des mêmes fichiers Kepler, publiée par MAST sur AWS.
MAST_ROOT = "https://stpubdata.s3.amazonaws.com/kepler/public/lightcurves"


def download_quarter(directory: Path, kepid: int, quarter: int) -> None:
    """Récupère un quarter, en essayant son autre nom si le premier renvoie 404."""
    if local_curve(directory, kepid, quarter) is not None:
        return
    names = light_curve_filenames(kepid, quarter)
    padded = directory.name
    for name in names:
        destination = directory / name
        destination.unlink(missing_ok=True)  # Aucun des fichiers de ce quarter n'est valide.
        temporary = destination.with_suffix(".fits.part")
        url = f"{MAST_ROOT}/{padded[:4]}/{padded}/{name}"
        try:
            # Un téléchargement interrompu ne doit pas laisser un faux fichier complet.
            with open_url(url) as response, temporary.open("wb") as stream:
                length = getattr(response, "headers", {}).get("Content-Length")
                while block := response.read(1024 * 1024):
                    stream.write(block)
                if length is not None and stream.tell() != int(length):
                    raise ValueError("Transfert FITS incomplet")
            if not valid_fits(temporary):
                raise ValueError("Fichier FITS invalide ou incomplet")
            temporary.replace(destination)
            return
        except HTTPError as error:
            error.close()
            if error.code != 404 or name == names[-1]:
                raise
        finally:
            temporary.unlink(missing_ok=True)


def fetch_system(dataset_dir: Path, row: dict) -> tuple[int, bool, list[str]]:
    """Récupère les FITS manquants et distingue fichier absent et incident réseau."""
    kepid = int(row["kepid"])
    quarters = parse_quarters(row["quarters"])
    directory = dataset_dir / "fits" / f"{kepid:09d}"
    directory.mkdir(parents=True, exist_ok=True)
    errors = []
    unavailable = False
    for quarter in quarters:
        try:
            download_quarter(directory, kepid, quarter)
        except (HTTPException, OSError, ValueError) as error:
            errors.append(f"Q{quarter}: {error}")
            unavailable |= isinstance(error, HTTPError) and error.code == 404
    return kepid, unavailable, errors


def reserves_for(dataset_dir: Path, excluded: set[int]):
    """Prépare la réserve dans l'ordre du tirage, hors des étoiles de l'autre jeu."""
    candidates, blocks = catalog_candidates(excluded | other_dataset_ids(dataset_dir), dataset_dir / "fits")
    return {label: iter(ranked_systems(systems, blocks)) for label, systems in candidates.items()}, blocks


def download_fits(dataset_dir: Path) -> None:
    """Remplit le jeu de FITS en gardant ses classes et partitions."""
    workers = int(os.environ.get("DATA_WORKERS", "4"))
    manifest_path = dataset_dir / "manifest.csv"
    manifest = {int(row["kepid"]): row for row in read_csv(manifest_path)}
    directory = dataset_dir.resolve()
    profile = next(item for item in DATASET_PROFILES.values() if item.directory.resolve() == directory)
    expected = {(label, part): count for label, parts in profile.class_splits.items() for part, count in parts.items() if count}
    if Counter((row["label"], row["split"]) for row in manifest.values()) != expected:
        raise ValueError("Le manifeste ne correspond plus aux effectifs du profil. Relancer le script download correspondant.")

    fits_root = dataset_dir / "fits"
    fits_root.mkdir(parents=True, exist_ok=True)
    # Un arrêt brutal peut laisser des fichiers temporaires ; ils ne sont jamais réutilisables.
    for partial in fits_root.glob("*/*.fits.part"):
        partial.unlink()
    total = len(manifest)
    pending = [row for kepid, row in manifest.items()
               if not complete_system(fits_root, kepid, parse_quarters(row["quarters"]))]
    counts = Counter()
    last_error = ""
    reserves = None
    with tqdm(total=total, initial=total - len(pending), desc="Téléchargement FITS", unit="système") as progress, ThreadPoolExecutor(max_workers=workers) as executor:
        while pending:
            unavailable = []
            futures = [executor.submit(fetch_system, dataset_dir, row) for row in pending]
            for future in as_completed(futures):
                kepid, missing, errors = future.result()
                if not errors:
                    progress.update()
                elif missing:
                    unavailable.append(kepid)
                    counts["introuvables"] += 1
                else:
                    last_error = f"KIC {kepid} : {errors[0]}"
                    counts["incidents"] += 1
                progress.set_postfix(counts)

            if not unavailable:
                break
            if reserves is None:
                reserves, reserve_blocks = reserves_for(dataset_dir, set(manifest))

            pending = []
            for kepid in sorted(unavailable):
                row = manifest[kepid]
                system = next(reserves[row["label"]], None)
                if system is None:
                    last_error = f"Réserve épuisée pour la classe {row['label']}."
                    continue
                replacement = system_manifest_row(system, row["split"], reserve_blocks[system.kepid])
                del manifest[kepid]
                manifest[system.kepid] = replacement
                pending.append(replacement)
            if pending:
                # Sauver le nouveau choix avant de demander ses fichiers, pour pouvoir reprendre.
                write_csv(manifest_path, sorted(
                    manifest.values(), key=lambda row: (row["split"], row["label"], int(row["kepid"]))
                ))
        incomplete = total - progress.n
    if incomplete:
        raise ValueError(
            f"{incomplete} étoile(s) sans les trois FITS du manifeste. "
            f"{last_error} Les FITS valides sont conservés pour la reprise."
        )
