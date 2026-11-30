import random
import unittest
from unittest.mock import patch

from script.bls.mybls.search import box_least_squares, constant_error, period_grid
from script.dataset.preprocessing import preprocess_flux


class BLSTest(unittest.TestCase):
    def test_period_grid_boundaries(self):
        periods = period_grid(0.5, 10.0, 21)
        self.assertAlmostEqual(periods[0], 0.5)
        self.assertAlmostEqual(periods[-1], 10.0)
        self.assertTrue(all(a < b for a, b in zip(periods, periods[1:])))

    def test_recovers_synthetic_transit(self):
        random.seed(42)
        cadence = 0.02
        period = 2.0
        duration = 0.16
        times = [index * cadence for index in range(2_000)]
        flux = [1.0 - (0.015 if t % period < duration else 0.0) + random.gauss(0, 0.002) for t in times]

        result = box_least_squares(
            times, flux, periods=period_grid(1.5, 2.5, 301), durations=(duration,),
        )
        self.assertLess(abs(result.period - period), 0.02)
        self.assertGreater(result.depth, 0.01)
        self.assertGreater(result.power / constant_error(flux), 0.5)

    def test_accepts_irregular_observation_times(self):
        cadence = 0.02
        period = 2.0
        times = [index * cadence for index in range(1_000)]
        times = [time for time in times if not 7.0 < time < 9.0]
        flux = [1.0 - (0.02 if time % period < 0.16 else 0.0) for time in times]

        prepared, _ = preprocess_flux(flux, cadence_days=cadence)
        with patch("script.dataset.preprocessing.preprocess_flux", side_effect=AssertionError("Flux déjà préparé")):
            result = box_least_squares(times, prepared, periods=period_grid(1.5, 2.5, 301), durations=(0.16,))
        self.assertLess(abs(result.period - period), 0.02)


if __name__ == "__main__":
    unittest.main()
