"""Export des courbes préparées des deux étoiles montrées sur le site."""

from bisect import bisect_left
from pathlib import Path

from matplotlib import pyplot as plt

from script import config
from script.dataset.common import BENCHMARK_DIR, write_csv
from script.dataset.preprocessing import prepare_curve
from script.dataset.read_curves import read_prepared_curve
from script.export_example_star import EPOCH_BKJD, EXAMPLE_QUARTERS, KEPID, PERIOD_DAYS


# Garder les mêmes exemples et les mêmes dates même si le manifeste est recréé.
EXAMPLE_STARS = (KEPID, 892_977)
# Ce transit du Q5 est bien échantillonné et le témoin est observé au même moment.
ZOOM_CENTER = EPOCH_BKJD + 62 * PERIOD_DAYS
ZOOM_HOURS = 2.5
TRANSIT_DURATION_HOURS = 1.4575


def plot_curve(times: list[float], flux: list[float], *, with_planet: bool):
    """Trace l'ensemble sans les pauses, puis un zoom aux heures réellement mesurées."""
    figure, (overview, zoom) = plt.subplots(2, 1, figsize=(6.4, 5.3), layout="constrained")
    for axis in (overview, zoom):
        axis.axhline(0, color="#a8adb5", linewidth=0.75)
        axis.spines[["top", "right"]].set_visible(False)
        axis.set_ylabel("Flux préparé")

    # En abscisse, le rang de la mesure évite les blancs sans inventer de données.
    overview.plot(range(1, len(times) + 1), flux, color="#1a73e8", linewidth=0.65)
    overview.axvline(bisect_left(times, ZOOM_CENTER) + 1, color="#b45309", linewidth=1.3)
    overview.set(
        title="Vue d’ensemble",
        xlim=(1, len(times)), ylim=(-8.5, 8.5), yticks=(-8, -4, 0, 4, 8),
        xlabel="Rang de la mesure (pauses retirées)",
    )

    points = [((time - ZOOM_CENTER) * 24, value) for time, value in zip(times, flux)
              if abs(time - ZOOM_CENTER) * 24 <= ZOOM_HOURS]
    if not points:
        raise ValueError("Aucune mesure dans la fenêtre du zoom.")
    if with_planet:
        half_duration = TRANSIT_DURATION_HOURS / 2
        zoom.axvspan(-half_duration, half_duration, color="#fcd34d", alpha=.4)
    zoom.plot(*zip(*points), "o-", color="#1a73e8", markersize=4.5, linewidth=1.05)
    zoom.set(
        title="Zoom sur le transit" if with_planet else "Zoom au même moment",
        xlim=(-ZOOM_HOURS, ZOOM_HOURS), ylim=(-5.5, 3), yticks=(-4, -2, 0, 2),
        xlabel="Heures par rapport au centre du transit",
    )
    return figure


def export_curves(dataset_dir: Path) -> None:
    """Écrit les mesures et trace les deux étoiles avec les mêmes axes."""
    # Ces exemples fixes ne font pas forcément partie du manifeste courant.
    for kepid in EXAMPLE_STARS:
        prepare_curve(dataset_dir, kepid, EXAMPLE_QUARTERS)
    curves = {kepid: read_prepared_curve(dataset_dir, kepid, quarters=EXAMPLE_QUARTERS) for kepid in EXAMPLE_STARS}
    for kepid, (times, flux) in curves.items():
        output = config.PROJECT_ROOT / "web" / f"prepared-{kepid}"
        write_csv(output.with_suffix(".csv"), [
            {"time_bkjd": time, "prepared_flux": value}
            for time, value in zip(times, flux)
        ])

        figure = plot_curve(times, flux, with_planet=kepid == KEPID)
        figure.savefig(output.with_suffix(".svg"), metadata={"Date": None})
        plt.close(figure)
        print(f"KIC {kepid} : {len(times)} mesures exportées")


if __name__ == "__main__":
    export_curves(BENCHMARK_DIR)
