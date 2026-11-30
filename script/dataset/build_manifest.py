#!/usr/bin/env python3
"""Fonctions communes aux manifestes de comparaison et d'entraînement.

Les scripts build_benchmark.py et build_training.py choisissent le jeu à créer.
Ils appellent ensuite download_fits.py pour récupérer les courbes.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import re
import urllib.parse
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Collection, Iterable

from script import config
from script.dataset.common import (
    QUARTER_FILE_IDS,
    USABLE_QUARTERS,
    DatasetProfile,
    complete_system,
    local_curve,
    open_url,
    write_csv,
)


# TAP est l'interface de la NASA qui exécute une requête sur une table de catalogue.
ARCHIVE_TAP_URL = "https://exoplanetarchive.ipac.caltech.edu/TAP/sync"
MISSING_CURVES_URL = "https://archive.stsci.edu/kepler/missing_lc.html"
# La graine fixe le tirage ; ce nombre n'a pas de signification astronomique.
SEED = 727


@dataclass(frozen=True)
class Transit:
    """Transit confirmé : étoile, période en jours, date Kepler et durée en heures."""

    kepid: int
    period_days: float
    # BKJD : date en jours à partir de l'origine choisie par la mission Kepler.
    epoch_bkjd: float
    duration_hours: float
    name: str


@dataclass(frozen=True)
class System:
    """Une étoile et son label : confirmed_events contient tous ses transits connus,
    events seulement ceux dont la période est dans la plage étudiée.
    """

    kepid: int
    label: str
    events: tuple[Transit, ...] = ()
    confirmed_events: tuple[Transit, ...] = ()


def fetch_csv(query: str) -> list[dict[str, str]]:
    """Exécute une requête de catalogue NASA et lit sa réponse CSV en mémoire."""
    # L'encodage permet d'envoyer les espaces et les guillemets de la requête dans l'URL.
    url = ARCHIVE_TAP_URL + "?" + urllib.parse.urlencode(
        {"query": query, "format": "csv"}
    )
    with open_url(url) as response:
        content = response.read()
    if len(content) < 20:
        raise ValueError("Réponse NASA anormalement courte")
    # utf-8-sig retire l'éventuelle marque d'encodage devant le nom de la première colonne.
    text = content.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def parse_confirmed(rows: Iterable[dict[str, str]]) -> list[Transit]:
    """Convertit les lignes NASA en transits, avec période, date et durée numériques."""
    events: list[Transit] = []
    # La ligne 1 contient les noms des colonnes, pas une planète.
    for line_number, row in enumerate(rows, start=2):
        try:
            period = float(row["koi_period"])
            if not math.isfinite(period):
                continue
            events.append(
                Transit(
                    int(row["kepid"]),
                    period,
                    float(row["koi_time0bk"]),
                    float(row["koi_duration"]),
                    # Si la planète n'a pas de nom, on garde l'identifiant du signal.
                    (row.get("kepler_name") or row["kepoi_name"]).strip(),
                )
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Valeur DR25 invalide à la ligne {line_number}") from error
    return events


def parse_kepids(rows: Iterable[dict[str, str]]) -> set[int]:
    """Récupère les identifiants uniques : une étoile peut avoir plusieurs signaux."""
    try:
        # Un ensemble élimine les doublons et permet ensuite de soustraire les étoiles signalées.
        return {
            int(row["kepid"])
            for row in rows
            if row.get("kepid") and row["kepid"].strip()
        }
    except (KeyError, ValueError) as error:
        raise ValueError("Colonne kepid NASA invalide") from error


def download_star_ids(table: str) -> set[int]:
    """Ne télécharge que la colonne des identifiants d'une table NASA."""
    return parse_kepids(fetch_csv(f"select kepid from {table}"))


def consecutive_block(available: set[int], local: Collection[int] = ()) -> tuple[int, int, int] | None:
    """Prend le bloc admissible qui réutilise le plus de FITS déjà sur disque."""
    blocks = (
        (q, q + 1, q + 2) for q in USABLE_QUARTERS[:-2]
        if {q, q + 1, q + 2} <= available
    )
    return max(blocks, key=lambda block: sum(q in local for q in block), default=None)


def observing_blocks(fits_root: Path) -> dict[int, tuple[int, int, int]]:
    """Choisit un bloc par étoile à partir du catalogue et des fichiers locaux."""
    # Un quarter observé peut avoir des pixels archivés sans fichier de courbe de lumière.
    with open_url(MISSING_CURVES_URL) as response:
        missing = {
            (int(kepid), code.decode())
            for kepid, code in re.findall(rb"KPLR(\d{9})-(\d{13}),llc", response.read(), re.I)
        }
    if not missing:
        raise ValueError("Impossible de lire la liste MAST des courbes manquantes")

    blocks = {}
    local_ids = {entry.name for entry in fits_root.iterdir()} if fits_root.is_dir() else set()
    for row in fetch_csv("select kepid,st_quarters from q1_q17_dr25_ks"):
        kepid = int(row["kepid"])
        # st_quarters contient un caractère par quarter, du 1 au 17.
        mask = row["st_quarters"]
        if mask and not re.fullmatch(r"[01]{17}", mask):
            raise ValueError(f"Couverture Kepler invalide pour l'étoile {kepid}: {mask!r}")
        available = {
            q for q in USABLE_QUARTERS
            if mask and mask[q - 1] == "1" and (kepid, QUARTER_FILE_IDS[q]) not in missing
        }
        system_dir = f"{kepid:09d}"
        local = set()
        if system_dir in local_ids:
            local = {q for q in USABLE_QUARTERS if local_curve(fits_root / system_dir, kepid, q) is not None}
        block = consecutive_block(available | local, local)
        if block is not None:
            blocks[kepid] = block
    return blocks


def confirmed_systems(events: Iterable[Transit]) -> list[System]:
    """Regroupe les transits par étoile et retient celles dont une période respecte la limite."""
    by_system: dict[int, list[Transit]] = defaultdict(list)
    # L'unité du jeu de données est l'étoile, même si elle abrite plusieurs planètes.
    for event in events:
        by_system[event.kepid].append(event)
    systems: list[System] = []
    for kepid, all_events in by_system.items():
        ordered = tuple(sorted(all_events, key=lambda event: event.period_days))
        eligible = tuple(
            event for event in ordered if event.period_days <= config.MAX_PERIOD_DAYS
        )
        if eligible:
            # Les transits longs restent connus, même s'ils ne comptent pas dans la recherche.
            systems.append(System(kepid, "CONFIRMED", eligible, ordered))
    return systems


def control_systems(kepids: Iterable[int], excluded: set[int]) -> list[System]:
    """Construit les témoins à partir des étoiles du catalogue qui ne sont pas exclues."""
    return [
        System(kepid, "CONTROL")
        for kepid in set(kepids) - excluded
        if 0 < kepid < 100_000_000
    ]


def selection_key(system: System) -> str:
    """Mélange les étoiles par le tri : même étoile et même graine, même clé."""
    # Une empreinte SHA-256 donne un ordre reproductible, même si la NASA renvoie les lignes autrement.
    value = f"{SEED}:{system.label}:{system.kepid}".encode()
    return hashlib.sha256(value).hexdigest()


def ranked_systems(systems: Iterable[System], blocks: dict[int, tuple[int, int, int]]) -> list[System]:
    """Classe uniquement les étoiles qui ont un bloc d'observation admissible."""
    return sorted((system for system in systems if system.kepid in blocks), key=selection_key)


def system_manifest_row(
    system: System, split: str, quarters: tuple[int, int, int]
) -> dict[str, str | int]:
    """Prépare la ligne CSV d'une étoile ; les transits multiples sont séparés par des points-virgules."""
    searchable_count = len(system.events)
    return {
        "kepid": system.kepid,
        "label": system.label,
        "has_confirmed_planet": int(system.label == "CONFIRMED"),
        "confirmed_planet_count": len(system.confirmed_events),
        "detectable_planet_count": searchable_count,
        "confirmed_planet_names": ";".join(
            event.name for event in system.confirmed_events
        ),
        "split": split,
        "signal_count": searchable_count,
        # Les trois listes gardent le même ordre : leurs éléments de même rang forment un transit.
        "periods_days": ";".join(f"{event.period_days:.12g}" for event in system.events),
        "epochs_bkjd": ";".join(f"{event.epoch_bkjd:.12g}" for event in system.events),
        "durations_hours": ";".join(
            f"{event.duration_hours:.12g}" for event in system.events
        ),
        "quarters": ";".join(map(str, quarters)),
    }


def manifest_rows(
    candidates: dict[str, list[System]],
    class_splits: dict[str, dict[str, int]],
    blocks: dict[int, tuple[int, int, int]],
    fits_root: Path | None = None,
) -> list[dict[str, str | int]]:
    """Sélectionne les étoiles par classe et les répartit selon les effectifs du profil."""
    rows: list[dict[str, str | int]] = []
    local_ids = {entry.name for entry in fits_root.iterdir()} if fits_root is not None and fits_root.is_dir() else set()
    for label, splits in class_splits.items():
        # Vérifier la couverture de chaque étoile avant le tirage, y compris pour les positives.
        ranked = ranked_systems(candidates[label], blocks)
        if local_ids:
            # Agrandir ou réduire le jeu en réutilisant d'abord les étoiles déjà complètes.
            ranked.sort(key=lambda system: not (
                f"{system.kepid:09d}" in local_ids and complete_system(fits_root, system.kepid, blocks[system.kepid])
            ))
        requested = sum(splits.values())
        # Refuser un jeu incomplet plutôt que réduire en silence les effectifs de l'expérience.
        if len(ranked) < requested:
            raise ValueError(
                f"Classe {label}: {len(ranked)} systèmes éligibles, "
                f"{requested} demandés"
            )
        # Chaque partition prend une tranche différente du même classement.
        start = 0
        for split, count in splits.items():
            end = start + count
            rows.extend(
                system_manifest_row(system, split, blocks[system.kepid])
                for system in ranked[start:end]
            )
            start = end
    # Le premier tri choisit les étoiles ; celui-ci rend le CSV facile à parcourir.
    return sorted(
        rows,
        key=lambda row: (str(row["split"]), str(row["label"]), int(row["kepid"])),
    )


def catalog_candidates(
    reserved: set[int], fits_root: Path,
) -> tuple[dict[str, list[System]], dict[int, tuple[int, int, int]]]:
    """Lit les catalogues et sépare les candidats positifs et témoins, hors étoiles réservées."""
    # Cette requête ne télécharge que les planètes confirmées, pas la liste complète des KOI.
    confirmed = parse_confirmed(fetch_csv(
        "select kepid,kepoi_name,kepler_name,koi_period,koi_time0bk,koi_duration "
        "from q1_q17_dr25_koi where koi_disposition='CONFIRMED'"
    ))
    # Un TCE est un signal détecté automatiquement. Les étoiles signalées ne sont pas des témoins.
    flagged_stars = download_star_ids("q1_q17_dr25_tce")
    blocks = observing_blocks(fits_root)

    # Un hôte confirmé est exclu des témoins, même si sa période dépasse la limite étudiée.
    confirmed_hosts = {event.kepid for event in confirmed}
    # Écarter le jeu de comparaison des deux classes, pas seulement des témoins.
    candidates = {
        "CONFIRMED": confirmed_systems(
            (event for event in confirmed if event.kepid not in reserved),
        ),
        "CONTROL": control_systems(blocks, flagged_stars | confirmed_hosts | reserved),
    }
    return candidates, blocks


def build_manifest(profile: DatasetProfile, reserved: set[int]) -> None:
    """Crée le manifeste du profil en excluant les étoiles réservées à un autre jeu."""
    fits_root = profile.directory / "fits"
    candidates, blocks = catalog_candidates(reserved, fits_root)
    # Le fichier final contient seulement les étoiles tirées et leur partition.
    rows = manifest_rows(candidates, profile.class_splits, blocks, fits_root)
    manifest = profile.directory / "manifest.csv"
    write_csv(manifest, rows)

    print(f"{len(rows)} systèmes écrits dans {manifest}")
