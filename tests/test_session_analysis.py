import unittest

from telemetry.analysis_view import SessionAnalysis, lap_time


class SessionAnalysisTests(unittest.TestCase):
    def test_laps_best_and_invalid(self):
        model = SessionAnalysis()
        model.observe_lap(3, 90000, False)
        self.assertEqual(model.laps, {})
        model.observe_lap(4, 83000, False)
        model.observe_lap(4, 83000, True)
        model.observe_lap(4, 83000, False)
        model.observe_lap(5, 81000, False)
        self.assertTrue(model.laps[4].invalid)
        self.assertEqual(model.best.number, 3)
        model.observe_lap(6, 82000, False)
        self.assertEqual(model.best.number, 5)
        self.assertEqual(lap_time(model.best.milliseconds), "1:22.000")

    def test_ignores_missing_time_and_handles_rewind(self):
        model = SessionAnalysis()
        model.observe_lap(1, 0, False)
        model.observe_lap(2, 90000, False)
        model.observe_lap(3, 0, False)
        model.observe_lap(6, 80400, False)
        self.assertEqual(list(model.laps), [1])
        model.observe_lap(1, 0, False)
        self.assertEqual(model.laps, {})

    def test_controls_clamped_and_expired(self):
        model = SessionAnalysis()
        model.add_controls(1, float("nan"), 0, 0)
        model.add_controls(2, 2, -1, -2)
        self.assertEqual(list(model.samples), [(2, 1, 0, -1)])
        model.expire(15)
        self.assertFalse(model.samples)
        model.observe_lap(1, 0, True)
        model.reset()
        self.assertIsNone(model.current_lap)
        self.assertFalse(model.current_invalid)
