import random
import unittest

from script.bls.mybls.box import fit_box, fit_prepared_box, prepare_folded_curve
from script.bls.mybls.phase import fold_times
from script.bls.mybls.search import box_least_squares, period_grid


class MyBLSTest(unittest.TestCase):
    def test_prepared_box_matches_simple_box(self):
        phases = [0.05, 0.15, 0.25, 0.75, 0.95]
        flux = [1.0, 0.8, 0.8, 1.0, 1.0]
        simple = fit_box(phases, flux, 0.1, 0.2)
        prepared = fit_prepared_box(prepare_folded_curve(phases, flux), 0.1, 0.2)
        self.assertEqual(prepared.points_inside, simple.points_inside)
        self.assertAlmostEqual(prepared.inside_level, simple.inside_level)
        self.assertAlmostEqual(prepared.outside_level, simple.outside_level)
        self.assertAlmostEqual(prepared.depth, simple.depth)
        self.assertAlmostEqual(prepared.squared_error, simple.squared_error)

    def test_folds_times_between_zero_and_one(self):
        self.assertEqual(fold_times([0.0, 0.5, 2.0, 2.5], 2.0), [0.0, 0.25, 0.0, 0.25])

    def test_fits_a_known_box(self):
        phases = [0.02, 0.08, 0.20, 0.40, 0.60, 0.80]
        flux = [0.98, 0.98, 1.0, 1.0, 1.0, 1.0]
        result = fit_box(phases, flux, start_phase=0.0, duration_fraction=0.1)
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result.depth, 0.02)
        self.assertEqual(result.points_inside, 2)

    def test_recovers_a_synthetic_transit(self):
        random.seed(42)
        times = [index * 0.02 for index in range(600)]
        flux = [
            1.0
            - (0.02 if time % 2.0 < 0.16 else 0.0)
            + random.gauss(0.0, 0.001)
            for time in times
        ]
        result = box_least_squares(
            times,
            flux,
            periods=period_grid(1.5, 2.5, 101),
            durations=[0.16],
            phase_steps=100,
        )
        self.assertAlmostEqual(result.period, 2.0, delta=0.02)
        self.assertAlmostEqual(result.duration, 0.16)
        self.assertGreater(result.depth, 0.015)
        self.assertGreater(result.power, 0.0)


if __name__ == "__main__":
    unittest.main()
