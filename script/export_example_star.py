#!/usr/bin/env python3
"""Publie une courbe Kepler réelle sous forme de CSV lisible."""

from __future__ import annotations

import csv
import math
from pathlib import Path

from script import config
from script.dataset.read_curves import read_kepler_fits_system


KEPID = 11_348_997
EXAMPLE_QUARTERS = (4, 5, 6)
OUTPUT = config.PROJECT_ROOT / "web" / "kepler-1089-b.csv"
EPOCH_BKJD = 132.15985
PERIOD_DAYS = 5.132486123
TRANSIT_NUMBER = 51
WINDOW_DAYS = 0.15


def source_flux_by_time(dataset_dir: Path, kepid: int) -> dict[float, float]:
    from astropy.io import fits

    source = {}
    for path in sorted((dataset_dir / "fits" / f"{kepid:09d}").glob("*_llc.fits")):
        with fits.open(path, memmap=True) as hdus:
            table = hdus[1].data
            source.update({
                float(time): float(flux)
                for time, flux, quality in zip(
                    table["TIME"], table["PDCSAP_FLUX"], table["SAP_QUALITY"]
                )
                if int(quality) == 0
                and math.isfinite(float(time))
                and math.isfinite(float(flux))
            })
    return source


def transit_rows(
    times: list[float], source_flux: list[float], relative_flux: list[float]
) -> list[tuple[float, float, float]]:
    center = EPOCH_BKJD + TRANSIT_NUMBER * PERIOD_DAYS
    return [
        (time_bkjd, measured_flux, normalized_flux)
        for time_bkjd, measured_flux, normalized_flux in zip(
            times, source_flux, relative_flux
        )
        if abs(time_bkjd - center) <= WINDOW_DAYS
    ]


def write_csv(rows: list[tuple], output: Path) -> None:
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("time_bkjd", "pdcsap_flux_e_per_s", "relative_flux"))
        writer.writerows(rows)


def main() -> int:
    dataset_dir = config.DATA_DIR / "kepler_3000"
    times, relative_flux = read_kepler_fits_system(dataset_dir, KEPID, quarters=EXAMPLE_QUARTERS)
    source_flux = source_flux_by_time(dataset_dir, KEPID)
    rows = transit_rows(
        times,
        [source_flux[time] for time in times],
        relative_flux,
    )
    write_csv(rows, OUTPUT)
    print(f"{len(rows)} mesures écrites dans {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
